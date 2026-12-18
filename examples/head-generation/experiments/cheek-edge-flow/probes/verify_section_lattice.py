"""Blender offline regression: -- BASE_ASSETS TRIAL_ASSETS OUTPUT_JSON."""

import json
import sys
from collections import Counter
from itertools import pairwise
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.kdtree import KDTree

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from authored_jaw_sections import build_section_lattice
from ribbon_glb import primitive


def cage(directory):
    bpy.ops.wm.open_mainfile(
        filepath=str(directory / "aster_head_editable.blend"),
        load_ui=False,
        use_scripts=False,
    )
    mesh = bpy.data.objects["Face shell editable half"].data
    verts = [tuple(v.co) for v in mesh.vertices]
    faces = [tuple(p.vertices) for p in mesh.polygons]
    edges = Counter(e for p in mesh.polygons for e in p.edge_keys)
    crease = mesh.attributes["crease_edge"].data
    marked = {e.key: crease[e.index].value for e in mesh.edges if crease[e.index].value}
    assert max(edges.values()) == 2
    return verts, faces, edges, marked


def check_cage(old, new):
    a, fa, ea, ca = cage(old)
    b, fb, eb, cb = cage(new)
    report = json.loads((new / "generation_report.json").read_text(encoding="utf-8"))
    receipt = report["experimental_authored_jaw_junction"]
    assert receipt["layout"] == "section_lattice"
    grid = receipt["grid"]
    field = receipt["extent"] == "field"
    anterior = len(grid[-1]) == 1 or field
    assert len(a) == 358 and len(b) == len(a) + (1 if anterior else 3)
    assert all(ca[e] == cb[e] > 0 for e in ((0, 5), (0, 347), (347, 353)))
    boundary = {e for e, n in ea.items() if n == 1}
    assert boundary == {e for e, n in eb.items() if n == 1}
    assert all(a[i] == b[i] for e in boundary for i in e)
    assert all(a[i] == b[i] for i in range(len(a)) if anterior or i != 14)
    assert ea[13, 14] == 2 and not eb[13, 14]
    for row in grid:
        for i, j in pairwise(row):
            assert eb[tuple(sorted((i, j)))] == 2
    if field:
        assert ca == cb and len(fb) == len(fa)
        assert grid == [[7, 12, 22], [8, 13, 23], [9, 358, 24], [14, 26, 25]]
        for i, j in pairwise(grid):
            for k in range(2):
                assert (i[k], j[k], j[k + 1], i[k + 1]) in fb
        assert not eb[13, 24] and not eb[13, 25]
        assert all(sum(i in f for f in fb) == 4 for i in [13, 358])
    else:
        assert len(set(fb) - set(fa)) == (3 if anterior else 10)

    # Rebuild from the pre-existing compact half, without preview triangles.
    rows = [
        list(range(5)),
        [None] * 5,
        list(range(347, 352)),
        [None] * 4 + [352],
        list(range(353, 358)),
    ]

    def replay(points, faces):
        return build_section_lattice(
            points,
            faces[:-12],
            faces[-12:-4],
            faces[-4:],
            rows,
            [4, 9, 14, 27, 34],
            anterior=anterior,
            field=field,
        )

    points = a.copy()
    front, bottom, side, info = replay(points, fa)
    assert info["grid"] == grid
    assert Counter(front + bottom + side) == Counter(fb)
    residual = max(
        (Vector(x) - Vector(y)).length for x, y in zip(points, b, strict=True)
    )
    assert residual < 2e-6
    # A missing flank or a collapsed anterior cell must fail before mutation.
    for damaged in ("missing", "collapsed"):
        points, faces = a.copy(), fa.copy()
        if damaged == "missing":
            faces.remove((8, 9, 14, 13))
        else:
            points[8] = points[9]
        snapshot = points.copy()
        try:
            replay(points, faces)
        except ValueError:
            assert points == snapshot
        else:
            raise AssertionError(f"Accepted {damaged} scaffold")

    def span(p, i, j):
        return (Vector(p[i]) - Vector(p[j])).length * 1000

    return {
        "extent": receipt.get("extent", info["extent"]),
        "vertices": [len(a), len(b)],
        "faces": [len(fa), len(fb)],
        "boundary_edges": len(boundary),
        "replay_residual_mm": residual * 1000,
        "crease_changes": sorted(
            e for e in ca.keys() | cb.keys() if ca.get(e) != cb.get(e)
        ),
        "original_span_mm": span(a, 13, 14),
        "longest_rebuilt_mm": max(
            span(b, i, j) for f in set(fb) - set(fa) for i, j in zip(f, f[1:] + f[:1])
        ),
        "shortest_rebuilt_mm": min(
            span(b, i, j) for f in set(fb) - set(fa) for i, j in zip(f, f[1:] + f[:1])
        ),
    }


def samples(directory):
    xyz, tri, _, poses, _ = primitive(directory / "semantic_face_export.glb")
    bpy.ops.wm.open_mainfile(
        filepath=str(directory / "aster_head_runtime_morph.blend"),
        load_ui=False,
        use_scripts=False,
    )
    m = bpy.data.objects["Face"].data
    regions = np.array([a.value for a in m.attributes["NormalRegion"].data])
    assert np.array_equal(
        xyz[tri],
        np.array([tuple(v.co) for v in m.vertices])[
            np.array([tuple(f.vertices) for f in m.polygons])
        ],
    )
    groups = {}
    for region in set(regions) - {1, 2}:
        ids = np.unique(tri[regions == region])
        # Do not let a nearby but different lash or pinna cover a gap.
        groups[int(region)] = np.stack(
            [xyz[ids], *(xyz[ids] + d[ids] for d, _ in poses.values())]
        )
    return groups


def discrepancy(a, b):
    # Additional positional diagnostic, never replaces exact channel matching.
    def directed(x, y):
        tree = KDTree(len(y))
        for i, v in enumerate(y):
            tree.insert(v, i)
        tree.balance()
        return max(tree.find(v)[2] for v in x)

    assert a.keys() == b.keys()
    ear = {47, 48, 147, 148, 157, 158}
    result = {}
    for name, ids in (("ear", ear & a.keys()), ("detail", a.keys() - ear)):
        for k, pose in enumerate(("neutral", "MouthOpen", "blink.L", "blink.R")):
            result[name + "_" + pose] = max(
                (1000 * directed(x[i][k], y[i][k]), i)
                for i in ids
                for x, y in ((a, b), (b, a))
            )
    return result


if __name__ == "__main__":
    old, new, out = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    result = check_cage(old, new)
    result["max_vertex_gap_mm_region"] = discrepancy(samples(old), samples(new))
    out.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print("SECTION_CAGE", result)
