"""Check the exported side joins, normal fields and corner charts, not the solver seed."""

import argparse
import json
from pathlib import Path

import numpy as np
from compare_surface_finish import clearance, measures
from disk_audit import EAR_FRONT, ear_front_mask, prior_grid
from mouth_audit import check_uv, frames, norm, patch_distance
from quad_projection import camera, draw_surface, sheet
from ribbon_glb import primitive
from verify_profile import load_export
from verify_temple import shape


def read(path, folder):
    d = load_export(path, folder)
    with np.load(path.with_suffix(".npz")) as data:
        d.tags = data["new_regions"]
    _, tri, normals, keys, uv = primitive(folder / "semantic_face_export.glb")
    d.normals = normals[tri]
    d.normal_moves = np.array([w[tri] for _, w in keys.values()])
    d.uv = np.stack([v[tri] for v in uv])
    return d


def unchanged(before, after, plans, cross):
    n = len(before.points)
    assert len(after.points) == n + 32 and len(after.faces) == len(before.faces) + 64
    assert after.hard == before.hard
    assert prior_grid(after.cells.tolist(), plans, EAR_FRONT) == before.cells.tolist()
    inside = [i for plan in plans for i in plan["inside"]]
    kept = np.setdiff1d(np.arange(n), inside)
    np.testing.assert_array_equal(before.points[kept], after.points[kept])
    np.testing.assert_array_equal(before.moves[:, kept], after.moves[:, kept])
    np.testing.assert_array_equal(before.moves[1:], after.moves[1:, :n])
    assert not after.moves[1:, inside].any()
    error = norm(before.moves[0] - after.moves[0, :n]).max()
    assert error < 0.00012 and norm(after.moves[0, inside]).max() < 0.06

    def exterior(d):
        mask = np.any([ear_front_mask(d.faces, p) for p in plans], axis=0)
        assert not np.isin(d.faces[~mask], inside).any()
        order = np.flatnonzero(~mask)[np.lexsort(d.faces[~mask].T)]
        return mask, order

    _, old = exterior(before)
    mask, new = exterior(after)
    np.testing.assert_array_equal(before.faces[old], after.faces[new])
    np.testing.assert_array_equal(before.tags[old], after.tags[new])
    np.testing.assert_array_equal(before.uv[:, old], after.uv[:, new])
    poses = json.loads(cross.read_bytes())["trial"]
    assert len(poses) == 19
    assert not any(mask[np.array(row["pairs"], dtype=int)].any() for row in poses)
    return {
        "positions": len(kept),
        "ear_exterior_uv_triangles": len(old),
        "blink_vectors_per_key": n,
        "max_old_mouth_error_mm": float(error),
        "poses_without_patch_crossings": len(poses),
    }


def panel_check(before, after, plan):
    masks = [ear_front_mask(d.faces, plan) for d in (before, after)]
    np.testing.assert_array_equal(
        before.faces[masks[0]], np.array(plan["source"])[:, 1:]
    )
    a, b = [
        shape(d, plan, mask=m, skin=np.isin(d.tags, [1, 2]))
        for d, m in zip((before, after), masks, strict=True)
    ]
    assert (a["triangles"], b["triangles"]) == (61, 93)
    assert b["angle_deg"][0] > max(12, a["angle_deg"][0])
    assert b["aspect"] < min(4.6, a["aspect"])
    assert b["edge_mm"][1] < a["edge_mm"][1]
    for k in ("internal_p90_peak_deg", "join_p90_peak_deg"):
        assert np.all(np.array(b[k]) < a[k])
    dist = []
    for t in (0, 1):
        left, right = [
            (d.points + t * d.moves[0])[d.faces[m]]
            for d, m in zip((before, after), masks, strict=True)
        ]
        dist.append([patch_distance(left, right), patch_distance(right, left)])
    assert np.max(dist) < 0.38
    old, new = [set(map(tuple, d.paths)) for d in (before, after)]
    assert old < new and len(new - old) == 160
    domain = set(plan["rim"] + plan["inside"])
    paths = np.array([r for r in sorted(new - old) if r[1] in domain])
    assert len(paths) == 80
    grid = np.array(plan["cells"])
    ref = np.linalg.inv(np.linalg.qr(frames(after.points, grid))[1])
    poses = []
    for t in np.linspace(0, 1, 17):
        points = after.points + t * after.moves[0]
        turn, ratio = measures(points, paths)
        sine = clearance(points, grid)
        stretch = np.linalg.svd(frames(points, grid) @ ref, compute_uv=False)
        assert turn.max() < 23 and np.percentile(turn, 90) < 11
        assert ratio.max() < 1.8 and sine.min() > 0.7
        assert stretch.min() > 0.98 and stretch.max() < 1.02
        poses.append(
            {
                "open": float(t),
                "p90_peak_deg": np.percentile(turn, [90, 100]).tolist(),
                "max_spacing_ratio": float(ratio.max()),
                "min_corner_sine": float(sine.min()),
                "stretch": np.percentile(stretch, [0, 100]).tolist(),
            }
        )
    return {
        "side": plan["side"],
        "before": a,
        "after": b,
        "stations": len(paths),
        "speech": poses,
        "samples_p90_peak_mm": dist,
        "uv": check_uv(before, after, plan, lateral=True, ear_masks=masks),
    }


def normal_field(d, ids):
    """Compare exported NORMAL at every incident corner to the true skin area normal."""
    mask = d.tags == 1
    f = d.faces[mask]
    ids = np.asarray(ids)
    assert not np.isin(d.faces[~mask], ids).any() and not d.hard.intersection(ids)
    stats = []
    for pose in [np.zeros(3), *np.eye(3), np.ones(3)]:
        p = d.points + np.einsum("i,ijk->jk", pose, d.moves)
        corners = d.normals[mask] + np.einsum(
            "i,ijkl->jkl", pose, d.normal_moves[:, mask]
        )
        on = np.isin(f, ids)
        np.testing.assert_allclose(norm(corners[on]), 1, atol=1e-3, rtol=0)
        n = np.zeros_like(p)
        n[f] = corners
        np.testing.assert_allclose(n[f[on]], corners[on], atol=0.00025, rtol=0)
        a, b, c = np.moveaxis(p[f], 1, 0)
        geo = np.zeros_like(p)
        np.add.at(geo, f, np.cross(b - a, c - a)[:, None])
        v, w = n[ids], geo[ids]
        angle = np.rad2deg(np.arctan2(norm(np.cross(v, w)), (v * w).sum(1)))
        copies = (norm(v[:, None] - v) < 0.001).sum(1)
        stats.append(
            {
                "pose": pose.tolist(),
                "median_p90_peak_deg": np.percentile(angle, [50, 90, 100]).tolist(),
                "near_identical_max": int(copies.max()),
            }
        )
    return stats


def shading(before, after):
    rows = []
    for side in (-1, 1):

        def panel(key, side=side):
            return next(r for r in after.bands[key] if r["side"] == side)

        eye = next(
            r
            for r in after.bands["insets"]
            if "orbit" in r and side * after.points[r["nodes"][0], 0] > 0
        )
        for name, ids in (
            ("temple", panel("temples")["inside"]),
            ("ear", panel("preauricular")["inside"]),
            ("orbit", eye["nodes"][-3:]),
        ):
            prior = normal_field(before, [i for i in ids if i < len(before.points)])
            actual = normal_field(after, ids)
            assert max(row["median_p90_peak_deg"][-1] for row in actual) < 6.5
            assert max(row["near_identical_max"] for row in actual) <= 2
            rows.append(
                {
                    "side": side,
                    "panel": name,
                    "sites": len(ids),
                    "before": prior,
                    "after": actual,
                }
            )
    return rows


def plate(before, after, output):
    panels = []
    for plan in after.bands["preauricular"]:
        side = plan["side"]
        yaw = -side * 76
        xy = camera(after.points, (yaw, 0, 1, 0, 0), 1)[plan["rim"], :2]
        dx, dy = (xy.min(0) + xy.max(0)) / 2 - 0.5
        spec = (yaw, 0, np.ptp(xy, axis=0).max() * 1.25, dx, -dy)
        for label, d, raw in (
            ("前 · 全部三角边", before, True),
            ("后 · 全部三角边", after, True),
            ("后 · 真实四边格与终止点", after, False),
        ):
            marks = () if raw else np.unique(plan["tips"])
            panels.append(
                (
                    label,
                    draw_surface(
                        d.points, d.faces, d.cells, spec, 560, marked=marks, raw=raw
                    ),
                )
            )
    sheet(
        panels,
        3,
        "耳前至下颌  /  两侧同尺度",
        "左、中为实际导出，右列只画有来源的四边格；浅黄色标出五处三角收口的顶点。",
    ).save(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("old_report", "new_report", "old_dir", "new_dir", "cross", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--plate", type=Path)
    args = parser.parse_args()
    before, after = (
        read(args.old_report, args.old_dir),
        read(args.new_report, args.new_dir),
    )
    plans = after.bands["preauricular"]
    result = {
        "sha256": [d.sha256 for d in (before, after)],
        "unchanged": unchanged(before, after, plans, args.cross),
        "panels": [panel_check(before, after, p) for p in plans],
        "lighting": shading(before, after),
    }
    if args.plate:
        plate(before, after, args.plate)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    print("SIDE_FINISH", result["sha256"], result["unchanged"])


if __name__ == "__main__":
    main()
