"""Audit spacing, surface displacement and anchors on two same-topology GLBs."""

import argparse
import json
from pathlib import Path

import numpy as np
from compare_surface_finish import clearance, measures
from mouth_audit import norm, patch_distance
from quad_projection import camera, draw_surface, sheet
from ribbon_glb import primitive
from verify_profile import load_export


def balance_domain(before, after):
    """Allow only paired, lower-face tangential edits outside the protected charts."""
    bands = after.bands
    changes = bands.get("equalization")
    if changes is None:
        return np.array([], dtype=int)
    assert [r["side"] for r in changes] == [-1, 1]
    left, right = (np.array(r["active"]) for r in changes)
    ids = np.r_[left, right]
    assert len(left) == len(right) == 264 and len(set(ids)) == len(ids)
    if "shoulders" in bands:
        shoulders = bands["shoulders"]
        assert [r["side"] for r in shoulders] == [-1, 1]
        a, b = (np.array(r["active"]) for r in shoulders)
        assert len(a) == len(b) == 77 and len(set(np.r_[a, b])) == 154
        x, y, z = before.points[np.r_[a, b]].T
        assert np.all(
            (abs(x) > 12) & (abs(x) < 46) & (z >= 1564) & (z < 1589) & (y < -58)
        )
        # A station can take part in both solves. It must keep its mirror
        # partner and only be counted once in the exported displacement.
        pairs = dict(zip(np.r_[left, a], np.r_[right, b], strict=True))
        assert all(pairs[i] == j for i, j in zip(left, right, strict=True))
        left, right = np.array(list(pairs.items())).T
        ids = np.r_[left, right]
        assert len(left) == 274 and len(set(ids)) == 548
    allowed = set(before.bands["free"])
    fixed = set(before.hard)
    for row in bands["profile"]:
        fixed.update(row["arc"] + row["bridge"])
    for row in bands["sleeves"]:
        allowed.update(row["inside"])
        fixed.update(np.ravel(row["rails"]))
    for row in bands["mouth_ribbons"]:
        fixed.update(row["rim"] + row["inside"])
    assert set(ids) <= allowed - fixed
    assert (before.points[left, 0] < 0).all() and (before.points[right, 0] > 0).all()
    x, y, z = before.points[ids].T
    assert np.all((abs(x) < 64) & (y < -11) & (z < 1590))
    assert np.all((z < 1568) | ((abs(x) < 48) & (y < -55)))
    assert not before.moves[1:, ids].any()
    np.testing.assert_array_equal(before.moves[1:, ids], after.moves[1:, ids])
    # Blender stores separate float32 positions and subtracts them on export.
    np.testing.assert_allclose(
        before.moves[0, ids], after.moves[0, ids], atol=0.00012, rtol=0
    )
    mirror = [-1, 1, 1]
    gap = before.points[left, None] * mirror - before.points[right]
    np.testing.assert_array_equal(norm(gap) < 0.05, np.eye(len(left), dtype=bool))
    delta = after.points[ids] - before.points[ids]
    a, b = np.split(delta, 2)
    assert norm(a * mirror - b).max() < 0.00025
    assert 0 < norm(delta).min() and norm(delta).max() < 2.5
    return ids


def compare_exports(before, after):
    assert before.hard == after.hard
    for key in ("paths", "cells", "rows"):
        np.testing.assert_array_equal(getattr(before, key), getattr(after, key))
    ids = balance_domain(before, after)
    plans = after.bands["mouth_ribbons"] if "shoulders" in after.bands else []
    assert len(ids) == (548 if plans else 528)
    inside = [i for row in plans for i in row["inside"]]
    assert len(inside) == (120 if plans else 0)
    assert not after.moves[1:, inside].any()
    static = np.setdiff1d(np.arange(len(before.points)), np.r_[ids, inside])
    np.testing.assert_array_equal(before.points[static], after.points[static])
    np.testing.assert_array_equal(before.moves[:, static], after.moves[:, static])

    def texture(d):
        _, tris, _, _, uv = primitive(d.folder / "semantic_face_export.glb")
        # Only the two oral charts can choose different export diagonals.
        # Their complete UVs and chart transfer are checked from the pre-
        # retopology export by verify_mouth_ribbon, not by point identity.
        outside = np.ones(len(d.faces), dtype=bool)
        for row in plans:
            local = np.isin(d.faces, row["inside"] + row["rim"]).all(1)
            assert local.sum() == 152
            outside &= ~local
        indices = np.flatnonzero(outside)
        if plans:
            indices = indices[np.lexsort(d.faces[indices].T)]
        return d.faces[indices], [layer[tris[indices]] for layer in uv]

    (prior, old), (faces, new) = map(texture, (before, after))
    np.testing.assert_array_equal(prior, faces)
    for key in (0, 2):
        np.testing.assert_array_equal(old[key], new[key])
    touched = np.isin(faces, ids)
    np.testing.assert_array_equal(old[1][~touched], new[1][~touched])
    x, _, z = after.points[faces[touched]].T
    expect = np.column_stack((0.5 + x / 235, 1 - (z + 21 - 1500) / 310))
    np.testing.assert_allclose(new[1][touched], expect, rtol=0, atol=2e-6)
    return {
        "sha256": [d.sha256 for d in (before, after)],
        "static": len(static),
        "adjusted": len(ids),
        "oral_interior_checked_separately": len(inside),
        "matched_faces": len(faces),
        "peak_vertex_slide_mm": float(
            norm(after.points[ids] - before.points[ids]).max()
        ),
        "peak_mouth_delta_error_mm": float(
            abs(after.moves[0, ids] - before.moves[0, ids]).max()
        ),
    }


def windows(d, side):
    x, y, z = d.points[d.cells].mean(1).T
    low = (side * x > 0) & (z < 1551)
    back = low & (y > -60)
    x1, y1, z1 = d.points[d.paths[:, 1]].T
    return {
        "lower": d.cells[low],
        "outer": d.cells[back & (abs(x) > 35)],
        "chin": d.cells[back & (abs(x) < 17)],
        "cheek": d.paths[
            (side * x1 > 18) & (side * x1 < 43) & (z1 > 1565) & (z1 < 1590)
        ],
        "rear": d.paths[(side * x1 > 0) & (y1 > -60) & (z1 < 1550)],
    }


def score(p, zone):
    if zone.shape[1] == 3:
        return measures(p, zone)[0]
    edge = norm(np.diff(p[zone[:, [0, 1, 2, 3, 0]]], axis=1))
    return edge.max(1) / edge.min(1)


def compare_side(before, after, row):
    zones = windows(before, row["side"])
    active = set(row["active"])
    for shoulder in after.bands.get("shoulders", []):
        if shoulder["side"] == row["side"]:
            active.update(shoulder["active"])
    local = before.faces[np.isin(before.faces, list(active)).any(1)]
    assert set(map(tuple, local)) <= set(map(tuple, after.faces))
    samples = []
    for t in np.linspace(0, 1, 17):
        points = [d.points + t * d.moves[0] for d in (before, after)]
        sample = {"open": float(t)}
        for name, zone in zones.items():
            a, b = [score(p, zone) for p in points]
            # Require improvement both at the old offender and at the new
            # maximum, so a sliver cannot simply travel to the next cell.
            assert b[a.argmax()] < a.max() and b.max() < a.max()
            if zone.shape[1] == 4:
                assert b.max() < 6
            sample[name] = [float(a.max()), float(b.max())]
        margin = [
            np.rad2deg(np.arcsin(clearance(p, zones["lower"]).min(1))) for p in points
        ]
        sample["lower_margin_min_p10_p50_deg"] = np.percentile(
            margin, [0, 10, 50], axis=1
        ).T.tolist()
        assert min(margin[1]) > min(margin[0])
        if t in (0, 0.5, 1):
            src, dst = [p[local] for p in points]
            offsets = [patch_distance(src, dst), patch_distance(dst, src)]
            assert (np.asarray(offsets) < [0.12, 0.36]).all()
            sample["bidirectional_p90_peak_mm"] = offsets
        samples.append(sample)
    return {
        "side": row["side"],
        "count": {k: len(v) for k, v in zones.items()},
        "samples": samples,
    }


def plate(before, after, dst):
    panels = []
    zones = windows(before, -1)
    for title, key, yaw, pitch, scale in (
        ("下颌外侧", "outer", 42, -53, 0.231),
        ("下巴底面", "chin", 22, -81, 0.242),
        ("颧下到唇外", "cheek", 21, -4, 0.167),
    ):
        zone = zones[key]
        target = zone[score(before.points, zone).argmax()]
        anchor = (
            camera(before.points, (yaw, pitch, 1, 0, 0), 1)[target, :2].mean(0) - 0.5
        )
        spec = (yaw, pitch, scale, anchor[0], -anchor[1])
        path = target if len(target) == 3 else np.r_[target, target[0]]
        for d, label in ((before, "调整前"), (after, "调整后")):
            value = score(d.points, target[None])[0]
            text = (
                f"转角 {value:.1f}°" if len(target) == 3 else f"边长比 {value:.2f} : 1"
            )
            view = draw_surface(d.points, d.faces, d.cells, spec, 600, rails=[path])
            panels.append((f"{title}　/　{label}　{text}", view))
    sheet(
        panels,
        2,
        "下颌与颊部  /  四边格的纵横间距",
        "红线追踪调整前最窄的同一格或转向最急的同一站。边长比取一格中最长边与最短边之比。",
    ).save(dst)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("old_report", "new_report", "old_dir", "new_dir", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--plate", type=Path)
    args = parser.parse_args()
    before = load_export(args.old_report, args.old_dir)
    after = load_export(args.new_report, args.new_dir)
    result = compare_exports(before, after)
    result["sides"] = [
        compare_side(before, after, r) for r in after.bands["equalization"]
    ]
    if args.plate:
        plate(before, after, args.plate)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    print("PANEL_BALANCE", result["sha256"], result["adjusted"])


if __name__ == "__main__":
    main()
