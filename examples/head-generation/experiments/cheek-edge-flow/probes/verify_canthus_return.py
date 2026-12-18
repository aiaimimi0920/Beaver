"""Audit the outer lid return on actual, independently reconstructed GLB poses."""

import argparse
import json
from pathlib import Path

import numpy as np

from compare_orbital_turn import hinges
from compare_surface_finish import clearance, measures
from compare_surface_insets import neighborhood
from malar_audit import orbit_for
from mouth_audit import frames, norm
from physical_turn import arc_turns, follow
from quad_projection import camera, draw_surface, sheet
from ribbon_glb import rim, turns
from surface_quality import corner_check
from swept_clearance import skin_clearance
from verify_profile import load_export
from verify_sparse_crown import channels

SPANS = (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8)
JAW_SPANS = (2, 4, 6, 8, 10, 12)


def compare_patch(before, after, side):
    key = 1 if side < 0 else 2
    orb = orbit_for(after, side)
    source = orbit_for(before, side)
    for name in ("strip", "locked", "rows", "bridge"):
        np.testing.assert_array_equal(source[name], orb[name])
    rays = follow(after.paths, np.asarray(orb["strip"])[:5], 1, 2)
    free = rays[:4, 2:-1].ravel()
    assert len(set(rays.flat)) == 35 and set(rays[:, [0, -1]].flat) <= after.hard
    assert not (set(orb["locked"]) | after.hard).intersection(free)
    np.testing.assert_array_equal(rays, orb["canthus"]["rays"])
    np.testing.assert_array_equal(free, orb["canthus"]["active"])
    assert not after.moves[:, free].any()
    assert (side * after.points[free, 0] > 0).all()
    travel = norm(after.points[free] - before.points[free])
    assert travel.min() > 0 and travel.max() < 0.1

    def incident(mesh):
        return mesh[np.isin(mesh, free).any(1)]

    cells, rails, faces = map(incident, (after.cells, after.paths, after.faces))
    pairs = neighborhood(after.faces, np.unique(faces), after.hard)
    pairs = pairs[np.isin(pairs, free).any((1, 2))]
    assert (len(cells), len(rails), len(pairs)) == (25, 44, 79)
    assert (after.tags[np.isin(after.faces, free).any(1)] == 1).all()
    touch = np.unique(np.r_[rays.ravel(), cells.ravel(), rails.ravel(), pairs.ravel()])
    assert not after.moves[[0, 3 - key]][:, touch].any()
    pinned = np.setdiff1d(np.r_[touch, orb["locked"]], free)
    np.testing.assert_array_equal(before.points[pinned], after.points[pinned])
    assert not corner_check(after.points, after.moves[key], cells)["uncertified"]
    separation = skin_clearance(after, faces, side, 0.47)
    initial = [
        np.linalg.inv(np.linalg.qr(frames(d.points, cells))[1]) for d in (before, after)
    ]
    samples = []
    for t in np.linspace(0, 1, 17):
        states = [d.points + t * d.moves[key] for d in (before, after)]
        angles = np.array([measures(p, rays[1:4, 1:4])[0] for p in states])
        assert (angles[1] < angles[0]).all()
        arcs = np.stack(
            [arc_turns(p, rays[:4], SPANS, 2049, knots=True) for p in states]
        )
        assert (arcs[1] < arcs[0]).all(), (side, t, arcs[1] - arcs[0])
        turns, spacing = np.array([measures(p, rails) for p in states]).transpose(
            1, 0, 2
        )
        folds = np.stack([hinges(p, pairs) for p in states])
        margin = np.array([clearance(p, cells).min() for p in states])
        rms = np.sqrt((turns**2).mean(1))
        assert margin[1] > margin[0] > 0.75
        assert turns[1].max() < turns[0].max() and rms[1] < rms[0]
        assert folds[1].max() < folds[0].max() and folds[1].mean() < folds[0].mean()
        worst = [
            (turns[1] - turns[0]).max(),
            (spacing[1] / spacing[0]).max(),
            (folds[1] - folds[0]).max(),
        ]
        assert np.all(np.array(worst) < [1, 1.025, 1]), (side, t, worst)
        stretch = np.stack(
            [
                np.linalg.svd(frames(p, cells) @ r, compute_uv=False)
                for p, r in zip(states, initial, strict=True)
            ]
        )
        center = stretch[:, :, 0]
        tips = stretch[:, :, 1:]
        extremes = np.column_stack(
            (
                center[..., 1].min(1),
                center[..., 0].max(1),
                tips[..., 1].min((1, 2)),
                tips[..., 0].max((1, 2)),
            )
        )
        if t:
            low, high, tip_low, tip_high = extremes[1] - extremes[0]
            assert low > 0 and high < 0 and tip_low >= 0 and tip_high < 0.0004
            if t == 1:
                assert tip_low > 0 and tip_high <= 0
        samples.append(
            {
                "blink": float(t),
                "goals_deg": angles.tolist(),
                "arc_peaks_deg": arcs.tolist(),
                "turn_rms": rms.tolist(),
                "hinge_peak": folds.max(1).tolist(),
                "min_corner_sine": margin.tolist(),
                "worst_turn_ratio_fold": list(map(float, worst)),
                "center_min_max_corner_min_max": extremes.tolist(),
            }
        )
    return {
        "side": side,
        "rays": rays.tolist(),
        "active": free.tolist(),
        "max_mm": float(travel.max()),
        "clearance": separation,
        "samples": samples,
    }


def compare_underside(before, after, side):
    a, b = [
        next(row for row in d.bands["profile"] if row["side"] == side)
        for d in (before, after)
    ]
    assert a["arc"] == b["arc"] and a["bridge"] == b["bridge"]
    arc = np.asarray(b["arc"])
    ids = b["trim"]["active"]
    np.testing.assert_array_equal(arc[1:7], ids)
    assert not after.moves[1:, ids].any()
    peaks = norm(after.points[ids] - before.points[ids])
    assert peaks.min() > 0 and peaks.max() < 0.03
    assert (after.tags[np.isin(after.faces, ids).any(1)] == 2).all()

    def profile(d, weight):
        p = d.points + weight * d.moves[0]
        # Walk the exported boundary independently of the generator's guide.
        curve = rim(p, d.faces, side)
        np.testing.assert_array_equal(curve[: len(arc)], p[arc])
        values = turns(curve)
        envelope = arc_turns(
            curve, np.arange(len(curve))[None], JAW_SPANS, 4097, knots=True
        )[0]
        return envelope, np.r_[values["4"], values["8"]]

    samples = []
    for t in np.linspace(0, 1, 17):
        (u, a_stats), (v, b_stats) = [profile(d, t) for d in (before, after)]
        # A changed leading segment also shifts the cumulative abscissa at
        # later, geometrically identical knots by a few double-precision ULPs.
        assert (v - u < 1e-10).all() and (v[3:] < u[3:]).all()
        assert (b_stats - a_stats).max() < 0.02
        if not t:
            assert (b_stats < a_stats).all() and (v < u).all()
        samples.append(
            {
                "open": float(t),
                "arc_peaks_deg": [u.tolist(), v.tolist()],
                "regular_p90_peak_4_8": [a_stats.tolist(), b_stats.tolist()],
            }
        )
    return {
        "side": side,
        "active": ids,
        "max_mm": float(peaks.max()),
        "samples": samples,
    }


def plate(before, after, row, output):
    panels = []
    rays = np.array(row["rays"])
    # The meridians and the crossing strips must both be actual cell edges.
    dx, dy = camera(before.points, (25, 0, 1, 0, 0), 1)[rays[2, 2], :2] - 0.5
    for sample in (row["samples"][0], row["samples"][-1]):
        t = sample["blink"]
        for i, d in enumerate((before, after)):
            p = d.points + t * d.moves[1]
            peak = max(sample["goals_deg"][i])
            name = "精修前" if not i else "精修后"
            skin = d.faces[np.isin(d.tags, (1, 2))]
            image = draw_surface(
                p,
                skin,
                d.cells,
                (25, 0, 0.116, dx, -dy),
                640,
                rails=rays[1:4],
                posts=rays[:, 2:5].T,
                marked=rays[1:4, 2],
            )
            panels.append((f"{name}　闭眼 {t:.0%}　径向峰值 {peak:.2f}°", image))
    sheet(
        panels,
        2,
        "外眼角至颧骨上缘　/　转向检查",
        "仅显示皮肤层。红线从眼眶向外，黄线沿眼眶；圆点是三个转折站，角度按三维实长计算。",
    ).save(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("before_report", "before_dir", "after_report", "after_dir", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--plate", type=Path)
    args = parser.parse_args()
    a = load_export(args.before_report, args.before_dir)
    b = load_export(args.after_report, args.after_dir)
    channels(a, args.before_report)
    channels(b, args.after_report)
    assert a.hard == b.hard
    for attr in ("rows", "cells", "paths", "faces", "tags"):
        np.testing.assert_array_equal(getattr(a, attr), getattr(b, attr))
    np.testing.assert_array_equal(a.moves, b.moves)
    hold = [3, 4, 7, 8]
    np.testing.assert_array_equal(a.channels[..., hold], b.channels[..., hold])
    result = {
        "sha256": [a.sha256, b.sha256],
        "spans_mm": SPANS,
        "jaw_spans_mm": JAW_SPANS,
        "returns": [compare_patch(a, b, side) for side in (-1, 1)],
        "underside": [compare_underside(a, b, side) for side in (-1, 1)],
    }
    active = np.concatenate([r["active"] for r in result["returns"]])
    jaw = np.concatenate([r["active"] for r in result["underside"]])
    changed = np.flatnonzero(norm(a.points - b.points) > 0)
    np.testing.assert_array_equal(changed, np.sort(np.r_[active, jaw]))
    # UV2 is the SDF projection, not a second authored island. Recompute
    # its expected coordinates (including glTF's vertical flip) at every edit.
    moved = np.isin(a.faces, changed)
    np.testing.assert_array_equal(a.channels[~moved], b.channels[~moved])
    for data in (a, b):
        x, _, z = data.points[data.faces[moved]].T
        atlas = np.column_stack((0.5 + x / 235, 1 - (z + 21 - 1500) / 310))
        np.testing.assert_allclose(
            data.channels[moved, 5:7], atlas.clip(0, 1), atol=1e-7, rtol=0
        )
    result["projected_uv2_corners"] = int(moved.sum())
    result["changed_vertices"] = len(changed)
    result["max_mouth_error_mm"] = float(abs(a.moves[0] - b.moves[0]).max())
    np.testing.assert_array_equal(a.points[list(a.hard)], b.points[list(a.hard)])
    if args.plate:
        plate(a, b, result["returns"][0], args.plate)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    print("CANTHUS", result["sha256"], [r["max_mm"] for r in result["returns"]])


if __name__ == "__main__":
    main()
