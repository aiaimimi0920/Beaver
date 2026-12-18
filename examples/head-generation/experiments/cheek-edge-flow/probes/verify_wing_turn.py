"""Measure the mouth to cheek transition on the final 65-step speech motion."""

import json

import numpy as np
from finish_audit import arc_layout
from mouth_audit import check_uv
from physical_turn import arc_turns, follow
from plot_return_flow import plot
from quad_projection import camera, sheet
from surface_overlay import drift_bound
from verify_cheek_course import COLUMNS, speech_clearance
from verify_jaw_envelope import SPANS, STEPS, inputs, paired
from verify_jaw_spacing import scan_turns
from wing_turn_audit import wing_tracks


def cross_section(a, b, row):
    """Check all contacts along the full arcs, not just one fixed vertex."""
    result = scan_turns(a, b, row, rails=("rows", "columns"), limit=2.1)
    tracks = np.array(row["rows"])
    extended = follow(a.paths, tracks, 4, 4)
    for name, lines in (("upper", tracks), ("through_cheek", extended)):
        follow(b.paths, lines, 0, 0)
        data = np.array(
            [
                [
                    arc_turns(d.points + t * d.moves[0], lines, SPANS, 513, knots=True)
                    for t in STEPS
                ]
                for d in (a, b)
            ]
        )
        change = (data[1] - data[0]).max(0)
        assert change.max() < 1.0e-8 and change[:, -1].max() < -1.5, (name, change)
        result[name] = {
            "lines": lines.tolist(),
            "spans_mm": SPANS,
            "samples_deg": data.tolist(),
            "max_change_deg": change.tolist(),
        }
    return result


def compare(a, b, side):
    row, free = wing_tracks(a, a.index, side)
    current, ids = wing_tracks(b, b.index, side)
    assert current == row
    np.testing.assert_array_equal(ids, free)
    np.testing.assert_array_equal(a.moves, b.moves)
    grid = np.asarray(row["grid"])
    lower = arc_layout(a, a.index, side)
    course = next(r for r in a.plans["cheek_course"] if r["side"] == side)
    jaw = next(r for r in a.plans["jaw_spacing"] if r["side"] == side)
    groups = (
        ("core", row["inside"], (24, 45, 48, 82)),
        ("bend", grid[1:4, 4:9], (24, 45, 48, 82)),
        ("combined", free, (56, 107, 112, 185)),
        ("wing", row["active"], (120, 235, 240, 385)),
        ("cheek", a.index[course["active"]], (126, 242, 252, 405)),
        ("corner", a.index[course["inside"]], (13, 24, 26, 47)),
        ("lower", lower["active"], (65, 119, 130, 216)),
        ("jaw", a.index[jaw["active"]], (54, 76, 108, 177)),
    )
    regions = {name: paired(a, b, nodes, counts) for name, nodes, counts in groups}
    old, new = [np.asarray(r["samples"]) for r in regions["core"]["stats"]]
    assert (new[:, :4] < old[:, :4]).all()
    assert (new[:, 4] > old[:, 4]).all() and (new[:, 5] < old[:, 5]).all()
    # The longest cell occurs with lips together, not at full speech.
    assert new[:, 3].max() < old[:, 3].max() - 0.15
    assert (new[:, 3] < old[:, 3] - 0.05).all()
    mask = np.isin(a.faces, free).any(1)
    tri = a.faces[mask]
    assert len(tri) == 105
    chart = {
        "side": side,
        "inside": free.tolist(),
        "rim": np.setdiff1d(tri, free).tolist(),
    }
    result = {
        "side": side,
        "tracks": cross_section(a, b, row),
        "regions": regions,
        "surface": drift_bound(a, b, [tri, tri], side, steps=256, frontal=True),
        "material": check_uv(a, b, chart, ear_masks=(mask, mask)),
        "clearance": speech_clearance(b, tri, 0.7),
    }
    assert result["surface"]["continuous_upper_mm"] < 0.07
    return result


def plate(a, b, record, path):
    row, _ = wing_tracks(a, a.index, record["side"])
    x, y = camera(a.points, (12, 0, 1, 0, 0), 1)[row["inside"], :2].mean(0) - 0.5
    view = (12, 0, 0.135, x, 0.006 - y)
    pics = []
    for step, pose in ((0, "中性"), (32, "半张嘴"), (64, "张嘴")):
        for i, d in enumerate((a, b)):
            pic = plot(d, view, 560, row["rows"], row["columns"], weight=step / 64)
            ratio = record["regions"]["core"]["stats"][i]["samples"][step][3]
            peak = record["tracks"]["upper"]["samples_deg"][i][step][0][-1]
            phase = ("调整前", "调整后")[i]
            pics.append((f"{pose}　{phase}　转角 {peak:.2f}°　长短比 {ratio:.2f}", pic))
    sheet(
        pics,
        2,
        "嘴角上缘至面颊　/　三条横排与六条纵列",
        "转角取近唇横排的 8 mm 半弦峰值，长短比取相同的 24 个支撑格。三组形态键位移不变。",
    ).save(path)


def main():
    a, b, output = inputs("wing_turn")
    sides = [compare(a, b, side) for side in (-1, 1)]
    plate(a, b, sides[0], output.with_suffix(".png"))
    record = {"sha256": [a.sha256, b.sha256], "columns": COLUMNS, "sides": sides}
    with output.open("x", encoding="utf-8") as f:
        json.dump(record, f, indent=2, allow_nan=False)
    for side in sides:
        print(
            "WING_TURN",
            side["side"],
            side["surface"]["continuous_upper_mm"],
            side["tracks"]["upper"]["max_change_deg"],
        )


if __name__ == "__main__":
    main()
