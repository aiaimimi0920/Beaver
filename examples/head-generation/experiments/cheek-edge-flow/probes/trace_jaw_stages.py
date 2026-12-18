"""Replay actual emitted geometry and compare protected surfaces stage by stage."""

import json
import sys
from collections import Counter, defaultdict
from itertools import pairwise
from pathlib import Path

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from replay_runtime_geometry import main as replay

STATIONS = tuple(x / 1000 for x in range(4, 65, 4))
SKIN = {1, 2}
COLLAR_Z = 1.567
stages = {}


def capture(label, mesh):
    if label in stages:
        label += ".repeat"
    region = mesh.attributes.get("NormalRegion")
    if region is None:
        return
    stages[label] = (
        [tuple(v.co) for v in mesh.vertices],
        [(region.data[f.index].value, tuple(f.vertices)) for f in mesh.polygons],
    )


def patch(directory, runtime, scope):
    def after(needle, code):
        nonlocal runtime
        assert runtime.count(needle) == 1, needle
        runtime = runtime.replace(needle, needle + "\n" + code)

    scope["capture"] = capture
    scope["trace"] = capture
    import ear_silhouette

    for name in (
        "fair_lower_outline",
        "fair_lower_pinna",
        "shape_lower_lobes",
        "retopo_lower_pinna",
        "simplify_pinna_fans",
        "smooth_lobe_turn",
        "rebuild_ear_side_panel",
        "rebuild_crown_rail",
        "fit_posterior_ear_return",
    ):
        original = getattr(ear_silhouette, name)

        def wrapper(data, *args, _fn=original, _name=name, **kwargs):
            result = _fn(data, *args, **kwargs)
            tag = _name + str(
                sorted((k, v) for k, v in kwargs.items() if isinstance(v, bool))
            )
            label = f"{tag}.{sum(key.startswith(tag + '.') for key in stages)}"
            capture(label, data)
            return result

        setattr(ear_silhouette, name, wrapper)
    after(
        "        bpy.context.view_layer.objects.active = o",
        '        capture("editable." + o.name, o.data)',
    )
    after(
        '        if role == "Face":', '            capture("applied." + o.name, o.data)'
    )
    after("    bpy.ops.object.join()", '    capture("join", members[0].data)')
    for fn in ("remove_doubles", "dissolve_degenerate"):
        (line,) = (l for l in runtime.splitlines() if f"bmesh.ops.{fn}(" in l)
        after(line, f'        snapshot_bmesh("{fn}", bm)')
    after(
        "        from ear_silhouette import fit_posterior_ear_return",
        '        capture("first_UV2", data)',
    )
    runtime += '        capture("end_of_geometry", data)\n'

    def snapshot_bmesh(label, bm):
        mesh = bpy.data.meshes.new("validation_snapshot")
        try:
            bm.to_mesh(mesh)
            capture(label, mesh)
        finally:
            bpy.data.meshes.remove(mesh)

    scope["snapshot_bmesh"] = snapshot_bmesh
    return runtime


def rail(coords, faces):
    counts = Counter(
        tuple(sorted((a, ids[(i + 1) % len(ids)])))
        for r, ids in faces
        if r in SKIN
        for i, a in enumerate(ids)
    )
    graph = defaultdict(set)
    for (a, b), n in counts.items():
        if n == 1:
            graph[a].add(b)
            graph[b].add(a)
    out = {}
    if not graph:
        return out
    floor = min(coords[i][2] for i in graph)
    seeds = [
        i for i in graph if abs(coords[i][0]) < 0.00015 and coords[i][2] < floor + 0.031
    ]
    if not seeds:
        return out
    seed = max(seeds, key=lambda i: coords[i][1])
    for side in (-1, 1):
        ids = [seed]
        while side * coords[ids[-1]][0] < STATIONS[-1]:
            prev = set(ids[-2:-1])
            options = graph[ids[-1]] - prev
            if len(ids) == 1:
                options = {i for i in options if side * coords[i][0] > 0.00015}
            if len(options) != 1:
                break
            nxt = next(iter(options))
            if nxt in ids or side * (coords[nxt][0] - coords[ids[-1]][0]) <= 0:
                break
            ids.append(nxt)
        points = [Vector(coords[i]) for i in ids]
        if len(points) < 2 or side * points[-1].x < STATIONS[-1]:
            continue
        sampled = [points[0]]
        for x in STATIONS:
            a, b = next((a, b) for a, b in pairwise(points) if side * b.x >= x)
            sampled.append(a.lerp(b, (side * x - a.x) / (b.x - a.x)))
        turns = [
            (b - a).angle(c - b, 0) * 57.29577951308232
            for a, b, c in zip(sampled, sampled[1:], sampled[2:])
        ]
        out[side] = {"stations": [tuple(v) for v in sampled], "turns": turns}
    return out


def evaluate(old, new):
    a, af = old
    b, bf = new
    regions = defaultdict(list)
    for r, ids in bf:
        regions[r].append(ids)
    trees = {}
    maxima = {}
    missing = set()
    for r, ids in af:
        if r in SKIN and min(a[i][2] for i in ids) < COLLAR_Z:
            continue
        if not regions[r]:
            missing.add(r)
            continue
        if r not in trees:
            trees[r] = BVHTree.FromPolygons(b, regions[r])
        points = [Vector(a[i]) for i in ids]
        # A nonplanar polygon centroid may not lie on Blender's triangulated surface.
        if len(points) == 3:
            points.append(sum(points, Vector((0, 0, 0))) / 3)
        for p in points:
            _, _, _, distance = trees[r].find_nearest(p)
            if distance is not None and distance * 1000 > maxima.get(r, (0,))[0]:
                maxima[r] = (distance * 1000, tuple(p))
    return {
        "size": [len(a), len(af), len(b), len(bf)],
        "collar": sorted(maxima.items(), key=lambda p: -p[1][0])[:4],
        "missing_regions": sorted(missing),
        "rail": [rail(a, af), rail(b, bf)],
    }


def main():
    before, plan_before, after, plan_after, out_path = sys.argv[
        sys.argv.index("--") + 1 :
    ]

    def run(directory, plan):
        global stages
        stages = {}
        sys.argv = ["probe", "--", directory, plan]
        previous = set(sys.modules)
        old_path = sys.path.copy()
        try:
            replay(adapt=patch)
        finally:
            sys.path[:] = old_path
            for name in set(sys.modules) - previous:
                module_path = getattr(sys.modules[name], "__file__", None)
                if module_path and Path(module_path).is_relative_to(Path(directory)):
                    del sys.modules[name]
        # Compare actual runtime asset with the calculated trace.
        bpy.ops.wm.open_mainfile(
            filepath=str(Path(directory) / "aster_head_runtime_morph.blend"),
            load_ui=False,
            use_scripts=False,
        )
        capture("actual_export", bpy.data.objects["Face"].data)
        return stages

    if len({Path(p).resolve() for p in (before, after)}) != 2:
        raise ValueError("Supply two different generated asset directories")
    old, new = run(before, plan_before), run(after, plan_after)
    transfer = 'report["section_transfer"]'
    mouth = 'report["oral_collar"]'
    speech = 'report["speech_support"]'
    crown = 'report["crown_fit"]'
    panel = 'report["ear_panel"]'
    profile = 'report["lip_profile"]'
    roll = 'report["lip_roll"]'
    if roll in new and roll not in old:
        if (
            profile not in old
            or old[profile] != new[profile]
            or new[profile] != new[roll]
        ):
            raise ValueError("Speech roll changed the neutral mesh")
        if list(old) != [k for k in new if k != roll]:
            raise ValueError("Unexpected stage order in roll replay")
        old = {k: old[profile] if k == roll else old[k] for k in new}
    liner = 'report["liner_return"]'
    span = 'report["return_span"]'
    fork = 'report["chin_fork_transfer"]'
    if fork in new and fork not in old:
        if transfer not in old or old[transfer] != new[transfer]:
            raise ValueError("Chin fork changed the incoming cheek assembly")
        if list(old) != [k for k in new if k != fork]:
            raise ValueError("Unexpected stage order in fork replay")
        old = {k: old[transfer] if k == fork else old[k] for k in new}
    if span in new and span not in old:
        if transfer not in old or old[transfer] != new[transfer]:
            raise ValueError("Return span changed the input field")
        if list(old) != [k for k in new if k != span]:
            raise ValueError("Unexpected stage order in span replay")
        old = {k: old[transfer] if k == span else old[k] for k in new}
    if liner in new and liner not in old:
        if transfer not in old or old[transfer] != new[transfer]:
            raise ValueError("Liner changed the fitted face before assembly")
        if list(old) != [k for k in new if k != liner]:
            raise ValueError("Unexpected stage order in liner replay")
        old = {k: old[transfer] if k == liner else old[k] for k in new}
    if profile in new and profile not in old:
        if speech not in old or old[speech] != new[speech]:
            raise ValueError("Lip profile changed the initial speech solve")
        if list(old) != [k for k in new if k != profile]:
            raise ValueError("Unexpected stage order in lip replay")
        old = {k: old[speech] if k == profile else old[k] for k in new}
    if panel in new and panel not in old:
        if transfer not in old or old[transfer] != new[transfer]:
            raise ValueError("Panel altered the guide or the fitted chin")
        if list(old) != [k for k in new if k != panel]:
            raise ValueError("Unexpected stage order in panel replay")
        old = {k: old[transfer] if k == panel else old[k] for k in new}
    if crown in new and crown not in old:
        if transfer not in old or old[transfer] != new[transfer]:
            raise ValueError("Crown fit changed the ear or chin solve")
        if list(old) != [k for k in new if k != crown]:
            raise ValueError("Unexpected stage order in crown replay")
        old = {k: old[transfer] if k == crown else old[k] for k in new}
    if speech in new and speech not in old:
        if mouth not in old or old[mouth] != new[mouth] or new[mouth] != new[speech]:
            raise ValueError("Speech pose must preserve the paired oral rest mesh")
        if list(old) != [k for k in new if k != speech]:
            raise ValueError("Unexpected stage order in speech replay")
        old = {k: old[mouth] if k == speech else old[k] for k in new}
    if mouth in new and mouth not in old:
        if transfer not in old or old[transfer] != new[transfer]:
            raise ValueError(
                "Compare the oral experiment with its own unmodified field"
            )
        if list(old) != [k for k in new if k != mouth]:
            raise ValueError("Unexpected stage order in oral replay")
        old = {k: old[transfer] if k == mouth else old[k] for k in new}
    if transfer in new and transfer not in old:
        # The guide must solve exactly the same geometry before the local
        # replacement. The baseline has no transfer step of its own.
        prior = 'report["face_cheek_reflow"]'
        if old[prior] != new[prior]:
            raise ValueError("Section topology leaked into the ear solve")
        if list(old) != [k for k in new if k != transfer]:
            raise ValueError("Unexpected stage order in section replay")
        old = {k: old[prior] if k == transfer else old[k] for k in new}
    assert list(old) == list(new), (list(old), list(new))
    for label, sequence in (("baseline", old), ("candidate", new)):
        assert sequence["end_of_geometry"] == sequence["actual_export"], (
            label,
            "replay does not reproduce the saved runtime positions and faces",
        )
    evidence = {k: evaluate(v, new[k]) for k, v in old.items()}
    for key, x in evidence.items():
        peaks = [
            {s: round(max(d["turns"]), 2) for s, d in side.items()}
            for side in x["rail"]
        ]
        print(
            key,
            x["size"],
            [(r, round(val[0], 4)) for r, val in x["collar"]],
            peaks,
            flush=True,
        )
    Path(out_path).write_text(json.dumps(evidence, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
