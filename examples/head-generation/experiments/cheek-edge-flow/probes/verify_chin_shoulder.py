"""Recheck both shoulder fans, including the handoff to the oblique silhouette."""

import json

import numpy as np
from compare_surface_finish import clearance
from jaw_contours import survey
from plot_return_flow import plot
from quad_projection import camera, sheet
from verify_cheek_course import COLUMNS, inspect
from verify_chin_fan import drift, lines
from verify_jaw_envelope import STEPS, inputs, paired
from verify_jaw_polish import polish_regions
from verify_lower_relief import compare_channels
from verify_temple_arch import compare_lines


def compare(a, b, side_index):
    crown = b.source["surface_crown"]
    row = crown["chin_shoulder"][side_index]
    fan = crown["chin_fan"][side_index]
    side, ids, body = row["side"], np.array(row["active"]), fan["inside"]
    assert side == fan["side"] == 2 * side_index - 1
    regions = {
        "landing": paired(a, b, ids[:4], (8, 10, 16, 29)),
        "inside": paired(a, b, ids[:9], (16, 21, 32, 56)),
        "perimeter": paired(a, b, ids[9:], (17, 29, 34, 62)),
        "shoulder": paired(a, b, ids, (25, 39, 50, 85)),
        "fan": paired(a, b, body, (47, 72, 94, 156)),
        "incident": paired(a, b, ids, (25, 39, 47, 79), inspect),
        "prior_landing": paired(a, b, ids[:4], (8, 10, 14, 25), inspect),
        "prior_fan": paired(a, b, body, (47, 72, 92, 152), inspect),
    }
    change = regions["landing"]["worst_change"]
    assert change[1] < -0.75 and change[2] < -0.15 and change[4] < -0.09, change
    # Measure that exact three-way corner, not a changing extremum of the bank.
    sine = np.array(
        [
            [clearance(d.points + t * d.moves[0], ids[None, :4]).min() for t in STEPS]
            for d in (a, b)
        ]
    )
    assert sine[1].min() > 0.59 and (sine[1] - sine[0]).min() > 0.09
    routes = lines(fan)[2:]
    # Each limit fits the shortest half length encountered in both exports.
    turns = [
        compare_lines(a, b, np.array([path]), np.arange(1, hi + 0.01, 0.125).tolist())
        for path, hi in zip(routes, (5, 4, 2.75, 4.5), strict=True)
    ]
    surface, gap = drift(a, b, ids)
    assert surface["continuous_upper_mm"] < 0.08
    previous = polish_regions(
        a,
        b,
        crown["jaw_polish"][side_index],
        crown["chin_sole"][side_index],
        b.plans["jaw_spacing"][side_index],
    )
    before, after = survey(a, side), survey(b, side)
    assert before.shape == (305, 11)
    np.testing.assert_array_equal(before, after)
    return {
        "side": side,
        "regions": regions,
        "landing_min_sine": sine.tolist(),
        "turns": turns,
        "surface": surface,
        "clearance": gap,
        "prior_regions": {
            key: value["worst_change"] for key, value in previous.items()
        },
        "unchanged_jaw_samples": len(before),
    }


def plate(a, b, result, path):
    panels = []
    routes = [r["lines"][0] for r in result["turns"]]
    ids = b.source["surface_crown"]["chin_shoulder"][1]["active"]
    points = a.points + 0.5 * a.moves[0]
    screen = camera(points, (-23, -11, 1, 0, 0), 1)[ids[:4], :2]
    x, y = screen.mean(0) - 0.5
    for t, label in ((0, "中性"), (0.5, "半张嘴"), (1, "张嘴")):
        for j, d in enumerate((a, b)):
            pic = plot(
                d,
                (-23, -11, 0.078, x, -y),
                530,
                routes[::2],
                routes[1::2],
                ids[:4],
                weight=t,
            )
            sine = result["landing_min_sine"][j][round(64 * t)]
            panels.append(
                (f"{label}　{('原版', '精修')[j]}　最小角正弦 {sine:.3f}", pic)
            )
    sheet(
        panels,
        2,
        "下巴侧面　/　三向交点的四边格",
        "圆点标出同一格；角正弦越接近 1，夹角越接近直角。两边保留相同口型位移与相机。",
    ).save(path)


def main():
    a, b, out = inputs("chin_shoulder")
    ids = np.concatenate(
        [r["active"] for r in b.source["surface_crown"]["chin_shoulder"]]
    )
    proof = compare_channels(a, b, ids, [])
    assert proof["moved"] == 32 and proof["projected_corners"] == 192
    sides = [compare(a, b, i) for i in range(2)]
    plate(a, b, sides[1], out.with_suffix(".png"))
    with out.open("x", encoding="utf-8") as file:
        json.dump(
            {
                "sha256": [a.sha256, b.sha256],
                "columns": COLUMNS,
                "channels": proof,
                "sides": sides,
            },
            file,
            indent=2,
            allow_nan=False,
        )
    for s in sides:
        print(
            "CHIN_SHOULDER", s["side"], np.min(s["landing_min_sine"], 1), s["surface"]
        )


if __name__ == "__main__":
    main()
