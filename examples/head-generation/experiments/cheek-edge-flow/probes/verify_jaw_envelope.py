"""Re-check the underside and lateral rails with the exported speech key."""

import argparse
import json
from pathlib import Path

import numpy as np
from compare_surface_finish import measures
from jaw_contours import compare_contours
from physical_turn import arc_turns, follow
from plot_return_flow import plot
from quad_projection import camera, sheet
from surface_overlay import edges, track_bound
from verify_cheek_course import COLUMNS, check_pairs, inspect, speech_clearance
from verify_jaw_spacing import complete_panel
from verify_lower_relief import compare_channels, load

STEPS = np.linspace(0, 1, 65)
SPANS = (2, 4, 6, 8)


def paired(a, b, ids, expected, method=complete_panel):
    pair = [method(d, ids) for d in (a, b)]
    for stats in pair:
        assert (
            tuple(stats[k] for k in ("cells", "stations", "triangles", "hinges"))
            == expected
        )
    change = np.subtract(pair[1]["samples"], pair[0]["samples"])
    assert change.shape == (len(STEPS), len(COLUMNS))
    change[:, [4, 7, 9, 11, 13]] *= -1
    assert change.max() < 1e-8, change.max(0)
    return {"stats": pair, "worst_change": change.max(0).tolist()}


def cover(a, b, ids, side, sole):
    tri = b.faces[np.isin(b.faces, ids).any(1)]
    assert len(tri) == (39 if sole else 53)
    nodes = np.unique(tri)
    assert not b.moves[1:, nodes].any()
    local = np.searchsorted(nodes, tri)
    lines, rim = edges(local)
    if sole:
        t = np.radians(47)
        c, s = np.cos(t), np.sin(t)
        frame = np.array([[1, 0, 0], [0, -c, s], [0, -s, -c]])
    else:
        c, s = np.cos(-0.35), side * np.sin(-0.35)
        frame = np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]])
    result = track_bound(
        a.points[nodes],
        b.points[nodes],
        a.moves[0, nodes],
        b.moves[0, nodes],
        [local] * 2,
        [lines] * 2,
        rim,
        frame,
        192,
    )
    assert result["continuous_upper_mm"] < 0.15, result
    result["clearance"] = speech_clearance(b, tri, 0.6 if sole else 1.0)
    return result


def rails(a, b, cols, rows):
    result = {}
    for key, group in (("columns", cols), ("rows", rows)):
        for d in (a, b):
            follow(d.paths, group, 0, 0)
        first, last = [
            np.asarray(
                [
                    arc_turns(d.points + t * d.moves[0], group, SPANS, 513, knots=True)
                    for t in STEPS
                ]
            )
            for d in (a, b)
        ]
        delta = (last - first).max(0)
        assert delta.max() <= (-0.4 if key == "columns" else 1e-8), delta
        result[key] = {
            "lines": group.tolist(),
            "spans_mm": SPANS,
            "peaks_deg": [v.max(0).tolist() for v in (first, last)],
            "max_change_deg": delta.tolist(),
        }
    return result


def compare(a, b, panel, prior, row):
    side, flank = panel["side"], panel["flank"]
    cols = follow(b.paths, row[:, -2:-5:-1].T, 0, 3)
    grid = np.array(panel["grid"])
    np.testing.assert_array_equal(grid, cols[:, 2:].T)
    assert side == prior["side"]
    result = {
        "side": side,
        "sole": paired(a, b, grid, (20, 33, 40, 69)),
        "flank": paired(a, b, flank, (30, 44, 60, 104)),
        "old_support": paired(a, b, prior["inside"], (16, 25, 29, 50), inspect),
        "combined": paired(a, b, np.r_[grid.ravel(), flank], (50, 77, 100, 173)),
        "lines": rails(a, b, cols, row[:, ::-1]),
        "contours": compare_contours(a, b, side),
    }
    for name, ids, limit in (("sole", grid, 3.2), ("flank", flank, 2.2)):
        local = b.paths[np.isin(b.paths, ids).any(1)]
        turn = [
            np.array([measures(d.points + t * d.moves[0], local)[0] for t in STEPS])
            for d in (a, b)
        ]
        rise = float(np.max(turn[1] - turn[0]))
        assert rise < limit
        result[name]["largest_station_increase_deg"] = rise
        result[name]["surface"] = cover(a, b, ids, side, name == "sole")
    return result


def plate(a, b, sides, output):
    pictures = []
    columns = [line for s in sides for line in s["lines"]["columns"]["lines"]]
    rows = [line for s in sides for line in s["lines"]["rows"]["lines"]]
    center = np.unique(columns)
    for pitch, t, label in ((0, 0, "正面"), (-48, 0, "底面"), (-48, 1, "底面 · 张嘴")):
        x, y = camera(a.points, (0, pitch, 1, 0, 0), 1)[center, :2].mean(0) - 0.5
        for k, d in enumerate((a, b)):
            image = plot(d, (0, pitch, 0.30, x, -y), 560, rows, columns, weight=t)
            peak = max(s["sole"]["stats"][k]["samples"][64 * t][1] for s in sides)
            pictures.append(
                (f"{label}　/　{('原版', '调整后')[k]}　底面峰值 {peak:.2f}°", image)
            )
    sheet(
        pictures,
        2,
        "下巴转到底面　/　沿三条纵列分摊转角",
        "红色为原有横排，黄色为穿过下缘的纵列。尺寸与视角一致；峰值按三维原边计算，不是投影夹角。",
    ).save(output)


def inputs(stage):
    parser = argparse.ArgumentParser(description=stage)
    for key in ("before", "after"):
        parser.add_argument(key, nargs=2, type=Path, metavar=("REPORT", "DIR"))
    parser.add_argument("crossings", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or args.output.with_suffix(".png").exists():
        raise FileExistsError(args.output)
    a, b = load(*args.before), load(*args.after)
    receipt = json.loads(args.after[0].read_bytes())
    assert receipt[stage]["parent_sha256"] == a.sha256
    check_pairs(a, b, json.loads(args.crossings.read_bytes()))
    return a, b, args.output


def main():
    a, b, output = inputs("jaw_envelope")
    crown = b.source["surface_crown"]
    panels = crown["jaw_envelope"]
    allowed = np.concatenate([np.r_[np.ravel(r["grid"]), r["flank"]] for r in panels])
    proof = compare_channels(a, b, allowed, [])
    assert proof["moved"] == 56 and proof["projected_corners"] == 344
    sides = [
        compare(a, b, *group)
        for group in zip(panels, crown["chin_sole"], b.rows, strict=True)
    ]
    plate(a, b, sides, output.with_suffix(".png"))
    result = {
        "sha256": [a.sha256, b.sha256],
        "columns": COLUMNS,
        "channels": proof,
        "sides": sides,
    }
    with output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    for s in sides:
        print(
            "JAW_ENVELOPE",
            s["side"],
            s["contours"]["front_min_deg"],
            s["contours"]["oblique_min_deg"],
        )


if __name__ == "__main__":
    main()
