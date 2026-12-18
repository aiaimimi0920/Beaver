"""Blender background audit: OLD_DIR NEW_DIR REFERENCE_GLB LOCAL_JSON."""

import json
import sys
from collections import Counter
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ribbon_glb import primitive, reference, rim, skin_hinges, turns
from verify_locked_cheek_mixed_poses import minimum


def mixed_area(points, moves):
    # Minimize the oriented-area quadratic over each active weight box,
    # including stationary points on edges, faces and the interior.
    a, b, c = np.moveaxis(points, 1, 0)
    u, v = b - a, c - a
    cross = np.cross(u, v)
    scale = np.sum(cross**2, axis=1)
    if np.min(scale) <= 1e-24:
        raise ValueError("Degenerate GLB triangle")
    n = cross / scale[:, None]
    x, y, z = np.moveaxis(moves, 2, 0)
    e, f = y - x, z - x
    g = (n * (np.cross(e, v) + np.cross(u, f))).sum(axis=-1)
    h = (n * np.cross(e[:, None], f[None, :])).sum(axis=-1)
    h = (h + h.transpose(1, 0, 2)) / 2
    floor = np.ones(len(points))
    for j in np.flatnonzero(np.any(g, axis=0) | np.any(h, axis=(0, 1))):
        active = np.nonzero(np.any(e[:, j], axis=1) | np.any(f[:, j], axis=1))[0]
        if len(active) == 1:
            i = active[0]
            slope, quad = g[i, j], h[i, i, j]
            floor[j] = min(1.0, 1 + slope + quad)
            if quad > 0 and -2 * quad < slope < 0:
                floor[j] = min(floor[j], 1 - slope * slope / (4 * quad))
        else:
            floor[j], _ = minimum(
                g[active, j].tolist(), h[:, :, j][np.ix_(active, active)].tolist()
            )
    return floor, np.sqrt(scale) * 5e5


def summary(directory):
    xyz, tri, normals, poses, uv = primitive(directory / "semantic_face_export.glb")
    if list(poses) != ["MouthOpen", "blink.L", "blink.R"]:
        raise ValueError("Missing or reordered morphs")
    bpy.ops.wm.open_mainfile(
        filepath=str(directory / "aster_head_runtime_morph.blend"),
        load_ui=False,
        use_scripts=False,
    )
    m = bpy.data.objects["Face"].data
    v = np.array([tuple(p.co) for p in m.vertices])
    f = np.array([tuple(p.vertices) for p in m.polygons])
    region = np.array([a.value for a in m.attributes["NormalRegion"].data])
    skin = f[np.isin(region, [1, 2])]
    if not np.array_equal(v[f], xyz[tri]):
        raise ValueError("GLB corners differ from runtime BLEND")
    native = np.array([tuple(n.vector) for n in m.corner_normals])
    loops = tri.ravel()
    normal_error = float(np.max(abs(native - normals[loops])))
    uv_errors = {}
    for layer, exported in zip(m.uv_layers, uv, strict=True):
        expected = np.array([tuple(item.uv) for item in layer.data])
        expected[:, 1] = 1 - expected[:, 1]
        uv_errors[layer.name] = float(np.max(abs(expected - exported[loops])))
    moves = []
    delta_error = {}
    for name, (delta, _) in poses.items():
        key = m.shape_keys.key_blocks[name]
        expected = np.array([tuple(p.co) for p in key.data]) - v
        delta_error[name] = float(np.max(abs(expected[f] - delta[tri])))
        moves.append(delta[tri])
    floors, areas = mixed_area(xyz[tri], np.array(moves))
    masks = {"all": np.ones(len(tri), dtype=bool), "skin": np.isin(region, [1, 2])}
    position = xyz[tri]
    normal_delta = np.array([n for _, n in poses.values()])
    sampled = {}
    for weights in [
        (0, 0, 0),
        (1, 0, 0),
        (0, 1, 0),
        (0, 0, 1),
        (0.5, 0.5, 0.5),
        (1, 1, 1),
        (1, 0.35, 0.85),
    ]:
        n = normals + np.tensordot(weights, normal_delta, axes=1)
        p = position + np.tensordot(weights, np.array(moves), axes=1)
        a, b, c = np.moveaxis(p, 1, 0)
        geometric = np.cross(b - a, c - a)
        nlen = np.linalg.norm(n, axis=1)
        dots = (geometric * n[tri].mean(axis=1)).sum(axis=1)
        sampled[str(weights)] = {
            "min_normal_length": float(min(nlen)),
            "opposed_skin": int(np.sum((dots < 0) & masks["skin"])),
        }
    report = json.loads(
        (directory / "generation_report.json").read_text(encoding="utf-8")
    )
    roots = np.array(
        [
            p
            for ear in report["ear_root_fit"]
            for p in ear["root_positions"] + [ear["lower_bridge_root_position"]]
        ]
    )
    ribs = {str(side): rim(v * 1000, skin, side) for side in (-1, 1)}
    edges = Counter(e for poly in m.polygons for e in poly.edge_keys)
    uv_signs = []
    for layer in uv:
        a, b, c = np.moveaxis(layer[tri].astype(float), 1, 0)
        ab, ac = b - a, c - a
        det = ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]
        uv_signs.append(np.where(abs(det) < 1e-12, 0, np.sign(det)))
    identities = [
        min(tuple(map(tuple, np.roll(t, k, axis=0))) for k in range(3))
        for t in position
    ]
    # Compare the actual GLB attributes of the independent eye and oral
    # components, not just the presence of shape-key names or a bounding box.
    detail = np.flatnonzero(~np.isin(region, [1, 2, 47, 48, 147, 148, 157, 158]))
    payload = np.column_stack(
        (xyz, normals, *uv, *(q for pose in poses.values() for q in pose))
    )
    features = Counter()
    for j in detail:
        corners = tuple(payload[i].tobytes() for i in tri[j])
        features[int(region[j]), min(corners[k:] + corners[:k] for k in range(3))] += 1
    crease = m.attributes["crease_edge"]
    fold = []
    marked = set()
    for edge in m.edges:
        i, j = edge.vertices
        weight = crease.data[edge.index].value
        if weight or edge.use_edge_sharp or edge.use_seam:
            marked.add(edge.key)
        if (
            weight
            and max(abs(v[i, 0]), abs(v[j, 0])) < 1e-7
            and max(v[i, 2], v[j, 2]) < 1.56
        ):
            fold.append((sorted((v[i].tolist(), v[j].tolist())), weight))
    result = {
        "triangles": len(f),
        "vertices": len(v),
        "seams": report["ear_shared_seams"],
        "anchors": len(roots),
        "root_residual_mm": float(
            max(min(np.linalg.norm(xyz - p, axis=1)) for p in roots - [0, 0, 0.021])
            * 1000
        ),
        "nonmanifold": sum(n > 2 for n in edges.values()),
        "open_edges": sum(n == 1 for n in edges.values()),
        "jaw": {s: turns(rail) for s, rail in ribs.items()},
        "hinges": skin_hinges(v * 1000, f, region, normals[tri], marked),
        "center": ribs["1"][0].tolist(),
        "uv_error": uv_errors,
        "normal_error": normal_error,
        "delta_error": delta_error,
        "lighting_normals": sampled,
        "fold": sorted(fold),
        "feature_triangles": len(detail),
        "experiment": report.get("experimental_authored_jaw_junction"),
    }
    return (
        result,
        roots,
        identities,
        floors,
        areas,
        uv_signs,
        masks,
        features,
        np.ptp(v[:, 2]) * 1000,
    )


def main():
    old, new, ref, out = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    a, b = summary(old), summary(new)
    for current, other in ((a, b), (b, a)):
        result, _, keys, floors, areas, signs, masks, features, _ = current
        result["unmatched_feature_faces"] = sum((features - other[-2]).values())
        fixed = Counter(other[2])
        changed = np.zeros(len(keys), dtype=bool)
        for j, key in enumerate(keys):
            changed[j] = fixed[key] <= 0
            fixed[key] -= 1
        if not changed.any():
            raise ValueError("No replacement geometry in export")
        masks["changed"] = changed
        for key, mask in masks.items():
            result[key] = {
                "count": int(mask.sum()),
                "min_area_mm2": float(min(areas[mask])),
                "floor": float(min(floors[mask])),
                "nonpositive": int(sum(floors[mask] <= 0)),
                "uv_neg_zero_pos": [
                    [int(sum(t[mask] == v)) for v in (-1, 0, 1)] for t in signs
                ],
            }
    evidence = {
        "base": a[0],
        "candidate": b[0],
        "reference": reference(ref, a[-1]),
        "anchor_shift_mm": float(np.linalg.norm(a[1] - b[1], axis=1).max() * 1000),
    }
    base, trial = a[0], b[0]
    if not trial["experiment"] or trial["experiment"].get("layout") not in (
        "two_lane_return",
        "section_lattice",
    ):
        raise ValueError("Not an authored quad ribbon export")
    reasons = []
    if (
        trial["center"] != base["center"]
        or not trial["fold"]
        or trial["fold"] != base["fold"]
    ):
        reasons.append("center_fold")
    if (
        evidence["anchor_shift_mm"]
        or trial["seams"] != base["seams"]
        or trial["root_residual_mm"] > 0.002
    ):
        reasons.append("ear_anchors")
    if (
        trial["nonmanifold"]
        or trial["all"]["nonpositive"]
        or trial["changed"]["floor"] < base["changed"]["floor"]
    ):
        reasons.append("pose_or_quality")
    if trial["unmatched_feature_faces"] or base["unmatched_feature_faces"]:
        reasons.append("feature_attributes")
    if (
        max(trial["uv_error"].values()) > 1e-6
        or max(trial["delta_error"].values()) > 1e-6
        or trial["normal_error"] > 1e-4
        or any(
            t["opposed_skin"] or t["min_normal_length"] <= 0
            for t in trial["lighting_normals"].values()
        )
    ):
        reasons.append("export_channels")
    # Keep historical ribbon results reproducible. In the new experiment,
    # neither peak nor P90 may be traded for the other in the same window.
    section = trial["experiment"]["layout"] == "section_lattice"
    regressed = any if section else all
    for side, rail in trial["jaw"].items():
        if section:
            old_h, new_h = (r["hinges"][side] for r in (base, trial))
            if (
                new_h["p90_deg"] > old_h["p90_deg"]
                or new_h["steepest"][0]["degrees"] > old_h["steepest"][0]["degrees"]
            ):
                reasons.append(f"cheek_hinges_{side}")
        for key in ("4", "8", "pooled", "corners"):
            before = base["jaw"][side][key]
            if any(v > w for v, w in zip(rail[key], before)):
                reasons.append(f"turns_{side}_{key}")
        for key in ("windows_4", "windows_8"):
            previous = base["jaw"][side][key]
            for start, pair in rail[key].items():
                if regressed(v > w for v, w in zip(pair, previous[start])):
                    reasons.append(f"{key}_{side}_x{start}")
    evidence["numeric_rejections"] = reasons
    evidence["visual_review_required"] = True
    out.write_text(json.dumps(evidence, indent=2, allow_nan=False), encoding="utf-8")
    print("RIBBON_EXPORT", out, flush=True)


if __name__ == "__main__":
    main()
