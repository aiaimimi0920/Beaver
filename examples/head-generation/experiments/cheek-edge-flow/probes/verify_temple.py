"""Read the actual exported temple panels, including their joins and texture charts."""

import argparse
import json
from pathlib import Path

import numpy as np
from compare_orbital_turn import hinges
from compare_surface_finish import clearance, measures
from mouth_audit import check_uv, norm, patch_distance
from quad_hypotheses import incidence
from quad_projection import camera, draw_surface, sheet
from ribbon_glb import primitive
from verify_profile import load_export


def marked(d, plan):
    return np.isin(d.faces, plan["rim"] + plan["inside"]).all(1)


def preserved(before, after, plans, cross):
    """Match triangles by orientation, not by their mutable row number."""
    inside = [i for plan in plans for i in plan["inside"]]
    n = len(before.points)
    kept = np.setdiff1d(np.arange(n), inside)
    assert before.hard == after.hard and not set(inside) & after.hard
    np.testing.assert_array_equal(before.points[kept], after.points[kept])
    np.testing.assert_array_equal(before.moves, after.moves[:, :n])
    assert not after.moves[:, inside].any()
    assert len(after.points) == n + 108 and len(after.faces) == len(before.faces) + 216
    np.testing.assert_array_equal(before.cells, after.cells[:-160])

    def exterior(d):
        mask = np.any([marked(d, p) for p in plans], axis=0)
        assert not np.isin(d.faces[~mask], inside).any()
        faces = d.faces[~mask]
        order = np.lexsort(faces.T)
        _, tri, _, _, uv = primitive(d.folder / "semantic_face_export.glb")
        assert len(uv) == 3
        return faces[order], np.stack([layer[tri[~mask][order]] for layer in uv]), mask

    old, uv, _ = exterior(before)
    new, new_uv, mask = exterior(after)
    np.testing.assert_array_equal(old, new)
    np.testing.assert_array_equal(uv, new_uv)
    poses = json.loads(cross.read_bytes())["trial"]
    assert len(poses) == 19
    for row in poses:
        assert not mask[np.asarray(row["pairs"], dtype=int)].any()
    return {
        "unchanged_positions": len(kept),
        "unchanged_key_vectors_per_key": n,
        "unchanged_uv_triangles": len(old),
        "poses_without_patch_crossings": len(poses),
    }


def shape(d, plan, *, mask=None, skin=None):
    if mask is None:
        mask = marked(d, plan)
    tris = d.faces[mask]
    p = d.points[tris]
    edges = np.roll(p, 1, 1) - p
    length = norm(edges)
    unit = edges / length[..., None]
    angle = np.rad2deg(
        np.arccos(np.clip((-unit * np.roll(unit, -1, 1)).sum(-1), -1, 1))
    )
    pairs = [
        pair
        for edge, pair in incidence(d.faces).items()
        if len(pair) == 2
        and not set(edge) <= d.hard
        and mask[pair].any()
        and (skin is None or skin[pair].all())
    ]
    both = mask[pairs].all(1)
    fold = hinges(d.points, d.faces[pairs])
    return {
        "triangles": len(tris),
        "edge_mm": np.percentile(length, [0, 100]).tolist(),
        "angle_deg": np.percentile(angle, [0, 100]).tolist(),
        "aspect": float((length.max(1) / length.min(1)).max()),
        "internal_p90_peak_deg": np.percentile(fold[both], [90, 100]).tolist(),
        "join_p90_peak_deg": np.percentile(fold[~both], [90, 100]).tolist(),
    }


def station_check(before, after, plan):
    old = set(map(tuple, before.paths))
    new = set(map(tuple, after.paths))
    assert old < new and len(new - old) == 224
    domain = set(plan["rim"] + plan["inside"])
    paths = np.asarray(sorted(row for row in new - old if row[1] in domain))
    assert len(paths) == 112 and not after.moves[:, list(domain)].any()
    angle, ratio = measures(after.points, paths)
    grid = np.array(plan["cells"])
    lengths = norm(after.points[grid] - after.points[np.roll(grid, 1, 1)])
    sine = clearance(after.points, grid)
    assert angle.max() < 17 and ratio.max() < 1.8
    assert sine.min() > 0.52 and (lengths.max(1) / lengths.min(1)).max() < 3.3
    return {
        "stations": len(paths),
        "p90_peak_deg": np.percentile(angle, [90, 100]).tolist(),
        "max_spacing_ratio": float(ratio.max()),
        "min_corner_sine": float(sine.min()),
        "max_quad_edge_ratio": float((lengths.max(1) / lengths.min(1)).max()),
    }


def verify(before, after, plan):
    ta, tb = [d.points[d.faces[marked(d, plan)]] for d in (before, after)]
    assert (len(ta), len(tb)) == (52, 160)
    np.testing.assert_array_equal(
        before.faces[marked(before, plan)], np.array(plan["source"])[:, 1:]
    )
    a, b = [shape(d, plan) for d in (before, after)]
    dist = [patch_distance(ta, tb), patch_distance(tb, ta)]
    assert np.max(dist) < 0.38
    assert b["edge_mm"][1] < min(20, a["edge_mm"][1])
    assert b["angle_deg"][0] > max(17, a["angle_deg"][0])
    assert b["aspect"] < min(3.35, a["aspect"])
    assert np.all(np.array(b["internal_p90_peak_deg"]) < a["internal_p90_peak_deg"])
    return {
        "side": plan["side"],
        "before": a,
        "after": b,
        "sampled_p90_peak_mm": dist,
        "grid": station_check(before, after, plan),
        "uv": check_uv(before, after, plan, lateral=True),
    }


def trace_panel(d, plan):
    """Never plot a through line across a pole or a crease."""
    nodes = set(plan["inside"] + plan["rim"])
    follow = {
        (i, j): k
        for a, j, b in d.paths
        for i, k in ((a, b), (b, a))
        if {a, j, b} <= nodes
    }
    runs = []
    for a, b in follow:
        if (b, a) in follow:
            continue
        row = [a, b]
        while tuple(row[-2:]) in follow:
            nxt = follow[tuple(row[-2:])]
            assert nxt not in row
            row.append(nxt)
        if len(row) >= 5 and row[0] < row[-1]:
            runs.append(row)
    long = [r for r in runs if len(r) >= 11]
    short = sorted(
        (r for r in runs if len(r) < 11), key=lambda r: d.points[r, 2].mean()
    )
    assert len(long) >= 3 and len(short) >= 8
    return long, short[1::3]


def plate(before, after, output):
    panels = []
    for plan in after.bands["temples"]:
        yaw = -plan["side"] * 73
        xy = camera(after.points, (yaw, 0, 1, 0, 0), 1)[plan["rim"], :2]
        dx, dy = (xy.min(0) + xy.max(0)) / 2 - 0.5
        spec = (yaw, 0, np.ptp(xy, axis=0).max() * 1.14, dx, -dy)
        for label, d, raw in (
            ("原导出 · 三角面", before, True),
            ("新导出 · 三角面", after, True),
            ("新生成 · 可追溯四边格", after, False),
        ):
            paths = () if raw else trace_panel(d, plan)
            image = draw_surface(d.points, d.faces, d.cells, spec, 600, *paths, raw=raw)
            panels.append((label, image))
    sheet(
        panels,
        3,
        "侧额至耳上  /  同机位、同尺度",
        "上下两行分别从两侧观察。前两列保留全部导出边；右列红、黄只沿真实四价点穿行，在折痕和分流点停下。",
    ).save(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("old_report", "new_report", "old_dir", "new_dir", "cross", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--plate", type=Path)
    args = parser.parse_args()
    before = load_export(args.old_report, args.old_dir)
    after = load_export(args.new_report, args.new_dir)
    plans = after.bands["temples"]
    result = {
        "sha256": [d.sha256 for d in (before, after)],
        "unchanged": preserved(before, after, plans, args.cross),
        "panels": [verify(before, after, plan) for plan in plans],
    }
    if args.plate:
        plate(before, after, args.plate)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    print("TEMPLE", result["sha256"], result["unchanged"])


if __name__ == "__main__":
    main()
