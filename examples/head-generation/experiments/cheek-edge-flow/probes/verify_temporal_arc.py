"""Read back the upper return and its two neighbours on each exported eye."""

import argparse
import json
from pathlib import Path

import numpy as np
from compare_orbital_turn import hinges
from compare_surface_finish import measures
from compare_surface_insets import neighborhood
from mouth_audit import check_uv
from orbital_audit import temporal_banks
from orbital_motion import blink_field, mixed_drift
from physical_turn import arc_turns, follow
from plot_return_flow import plot
from quad_projection import camera, sheet
from swept_clearance import skin_clearance
from verify_cheek_course import COLUMNS, SPANS, check_pairs
from verify_lid_sweep import skin_pairs
from verify_lower_relief import load
from verify_upper_wing import finish_groups

PANELS = {
    "active": (40, 75, 133),
    "turn": (20, 36, 69),
    "exit": (20, 37, 69),
    "outer": (24, 43, 83),
    "canthus": (25, 44, 85),
    "upper": (22, 42, 77),
}


def guard(key, change, diff):
    # finish_groups has already reversed the sign of minimum sine.
    diff[:, [7, 9, 11, 13]] *= -1
    assert (diff <= 1e-9).all(), (key, diff.max(0))
    if key in ("active", "turn", "exit", "outer"):
        assert (diff[:, :7] < 0).all(), (key, diff[:, :7].max(0))
        assert (change[:13] < 0).all(), (key, change)


def trajectory(a, b, row, tri):
    """Compare the worst native station of EACH line and each equal-span peak."""
    groups = [follow(a.paths, row[k], 0, 0) for k in ("rows", "posts")]
    triples = [np.lib.stride_tricks.sliding_window_view(g, 3, axis=1) for g in groups]
    paths = a.paths[np.isin(a.paths, row["active"]).any(1)]
    adjacent = neighborhood(a.faces, np.unique(tri), set())
    pairs = adjacent[np.isin(adjacent, row["active"]).any((1, 2))]
    assert len(paths) == 75 and len(pairs) == 127

    def read(p):
        native = np.concatenate(
            [
                measures(p, g.reshape(-1, 3))[0].reshape(len(g), -1).max(1)
                for g in triples
            ]
        )
        windows = np.vstack([arc_turns(p, g, SPANS, 513, knots=True) for g in groups])
        turns, gap = measures(p, paths)
        return native, windows, turns, np.log(gap), hinges(p, pairs)

    records = []
    for weight in np.linspace(0, 1, 65):
        samples = [read(d.points + weight * d.moves[0]) for d in (a, b)]
        records.append([np.stack(v) for v in zip(*samples, strict=True)])
    native, spans, turns, pitch, folds = [
        np.stack(r) for r in zip(*records, strict=True)
    ]
    assert native.shape == (65, 2, 11) and spans.shape == (65, 2, 11, 4)
    assert (native[:, 1] < native[:, 0]).all()
    assert (spans[:, 1] < spans[:, 0]).all()
    # Smoothing a bend redistributes turning to its neighbours. Measure
    # losses at each old station and each hinge, not just panel maxima.
    limits = []
    for values, maximum in zip((turns, pitch, folds), (4, 0.07, 1.5), strict=True):
        assert (
            np.linalg.norm(values[:, 1], axis=1) < np.linalg.norm(values[:, 0], axis=1)
        ).all()
        loss = float((values[:, 1] - values[:, 0]).max())
        assert loss < maximum, loss
        limits.append(loss)
    rate = abs(np.diff(turns, axis=0)).max((0, 2)) * 64
    assert rate[1] < rate[0]
    return {
        "native_degrees": native.tolist(),
        "arc_degrees": spans.tolist(),
        "largest_turn_log_pitch_fold_increase": limits,
        "largest_turn_step_per_unit_blink": rate.tolist(),
    }


def compare(a, b, receipt):
    side = receipt["side"]
    row = temporal_banks(a, a.index, side)
    for k, v in row.items():
        assert v == receipt[k], k
    key = 1 if side < 0 else 2
    x, y = blink_field(a, key), blink_field(b, key)
    groups = [(k, row[k], counts) for k, counts in PANELS.items()]
    result = finish_groups(x, y, groups, guard)
    ids = np.array(row["active"])
    mask = np.isin(a.faces, ids).any(1)
    tri = a.faces[mask]
    assert len(tri) == 77
    plan = {
        "side": side,
        "inside": row["active"],
        "rim": np.setdiff1d(tri, ids).tolist(),
    }
    surface = mixed_drift(a, b, tri, side)
    assert surface["mixed_upper_mm"] < 0.10, surface
    result.update(
        side=side,
        trajectory=trajectory(x, y, row, tri),
        surface=surface,
        material=check_uv(a, b, plan, ear_masks=(mask, mask)),
        clearance=skin_clearance(b, tri, side, 0.02),
        nonadjacent=skin_pairs(b, tri, side, 0.4),
    )
    return result


def plate(a, b, row, stats, output):
    images = []
    aim = np.array(row["turn"]).ravel()
    center = camera(a.points + 0.5 * a.moves[1], (32, 0, 1, 0, 0), 1)[aim, :2]
    x, y = center.mean(0) - 0.5
    view = (32, 0, 0.108, x, -y)
    for t in (0, 1):
        for i, d in enumerate((a, b)):
            pic = plot(d, view, 620, row["rows"], row["posts"], aim, key=1, weight=t)
            values = stats["active"][i]["samples"][64 * t]
            label = ("调整前", "调整后")[i]
            pose = ("睁眼", "闭眼")[t]
            images.append(
                (
                    f"{pose}　{label}　转角峰值 {values[1]:.2f}°　节距比 {values[2]:.2f}",
                    pic,
                )
            )
    sheet(
        images,
        2,
        "外眼角上方到太阳穴　/　等比例前后对照",
        "红色为绕眼横带，黄色为通向太阳穴的纵列。统计完整 40 格及相邻转向，角度按导出的三维实边计算。",
    ).save(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("before", "after"):
        parser.add_argument(key, nargs=2, type=Path, metavar=("REPORT", "DIR"))
    parser.add_argument("crossings", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    image = args.output.with_suffix(".png")
    if image.exists() or args.output.exists():
        raise FileExistsError(args.output)
    a, b = load(*args.before), load(*args.after)
    for key in ("index", "cells", "paths", "faces", "tags"):
        np.testing.assert_array_equal(getattr(a, key), getattr(b, key))
    np.testing.assert_array_equal(a.moves[0], b.moves[0])
    receipt = json.loads(args.after[0].read_bytes())["temporal_arc"]
    assert a.sha256 == receipt["parent_sha256"]
    assert [r["side"] for r in receipt["panels"]] == [-1, 1]
    check_pairs(a, b, json.loads(args.crossings.read_bytes()))
    sides = [compare(a, b, row) for row in receipt["panels"]]
    result = {
        "sha256": [a.sha256, b.sha256],
        "columns": COLUMNS,
        "spans_mm": SPANS,
        "sides": sides,
    }
    plate(a, b, receipt["panels"][0], sides[0], image)
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(result, f, allow_nan=False, indent=2)
    for side in sides:
        print(
            "TEMPORAL",
            side["side"],
            side["surface"]["mixed_upper_mm"],
            side["active"][1]["peaks"],
        )


if __name__ == "__main__":
    main()
