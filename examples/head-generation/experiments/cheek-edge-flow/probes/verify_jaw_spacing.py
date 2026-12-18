"""Verify both sides of a speech-dependent jaw retension on exported GLBs."""

import argparse
import json
from pathlib import Path

import numpy as np
from compare_surface_finish import measures
from mouth_audit import check_uv
from physical_turn import arc_turns, follow
from quad_hypotheses import incidence
from quad_projection import camera, draw_surface, sheet
from surface_overlay import drift_bound
from verify_cheek_course import COLUMNS, check_pairs, speech_clearance, speech_samples
from verify_lower_relief import contact, load, shoulder_control

SPANS = (2, 4, 6)
PANELS = {
    "front": (9, 7, 33),
    "rear": (7, 3, 26),
    "shoulder": (35, 40, 118),
    "active": (54, 76, 177),
}


def complete_panel(d, ids):
    """Include BOTH halves of each cell and one adjacent face across its rim."""
    cells, paths = [g[np.isin(g, ids).any(1)] for g in (d.cells, d.paths)]
    graph = incidence(d.faces)
    indices = set()
    for quad in cells:
        pair = {
            i
            for edge in incidence([quad])
            for i in graph[edge]
            if set(d.faces[i]) <= set(quad)
        }
        assert len(pair) == 2 and indices.isdisjoint(pair)
        indices.update(pair)
    pairs = [
        pair
        for pair in graph.values()
        if len(pair) == 2 and not indices.isdisjoint(pair)
    ]
    return speech_samples(d, cells, paths, d.faces[sorted(indices)], d.faces[pairs])


def compare_groups(a, b, row):
    result = {}
    for key, expected in PANELS.items():
        old, new = [complete_panel(d, row[key]) for d in (a, b)]
        for record in (old, new):
            assert (record["cells"], record["stations"], record["hinges"]) == expected
            assert record["triangles"] == 2 * record["cells"]
        change = np.subtract(new["peaks"], old["peaks"])
        change[[4, 7, 9, 11, 13]] *= -1
        assert (change < 0).all(), (key, change)
        x, y = [np.asarray(t["samples"]) for t in (old, new)]
        assert (y[:, 1:4] < x[:, 1:4]).all() and (y[:, 4] > x[:, 4]).all(), key
        if key == "active":
            assert (y[:, [0, 5]] < x[:, [0, 5]]).all()
        result[key] = [old, new]
    return result


def scan_turns(a, b, row, *, rails=("rows", "columns", "lower"), limit=2.1):
    """Compare each continuous path, not just one extremum per chart."""
    lines = [follow(a.paths, np.atleast_2d(row[k]), 0, 0) for k in rails]
    through = a.paths[np.isin(a.paths, row["active"]).any(1)]
    history, turns = [], []
    for d in (a, b):
        samples, native = [], []
        for t in np.linspace(0, 1, 65):
            p = d.points + t * d.moves[0]
            native.append(measures(p, through)[0])
            samples.append(
                np.vstack([arc_turns(p, g, SPANS, 513, knots=True) for g in lines])
            )
        history.append(np.asarray(samples))
        turns.append(np.asarray(native))
    worst = (history[1] - history[0]).max(0)
    rise = float((turns[1] - turns[0]).max())
    assert worst.shape == (sum(map(len, lines)), len(SPANS)) and worst.max() < 0, worst
    assert rise < limit, rise
    return {
        "equal_mm": [x.max(0).tolist() for x in history],
        "max_change_by_line_deg": worst.tolist(),
        "worst_station_increase_deg": rise,
    }


def compare(a, b, row):
    side, free = row["side"], row["active"]
    result = compare_groups(a, b, row)
    result.update(scan_turns(a, b, row), side=side)
    assert len(result["max_change_by_line_deg"]) == 9
    masks = [np.isin(d.faces, free).any(1) for d in (a, b)]
    tri = [d.faces[k] for d, k in zip((a, b), masks, strict=True)]
    assert len(tri[0]) == len(tri[1]) == 104
    rim = np.setdiff1d(tri[0], free)
    chart = {"side": side, "rim": rim.tolist(), "inside": free}
    result["material"] = check_uv(a, b, chart, ear_masks=masks, jaw=True)
    result["surface"] = drift_bound(a, b, tri, side, steps=256)
    assert result["surface"]["continuous_upper_mm"] < 0.18
    result["clearance"] = speech_clearance(b, tri[1], 1.65)
    peaks = []
    for d in (a, b):
        tris = shoulder_control(d, side, row["shoulder"])
        peaks.append(float(contact(d, tris, side).max()))
    assert peaks[1] < min(0.02, peaks[0])
    result["tangent_y_peak"] = peaks
    return result


def plate(a, b, row, stats, output):
    yaw, pitch = 57, -24
    center = (
        camera(a.points, (yaw, pitch, 1, 0, 0), 1)[row["front"] + row["rear"], :2].mean(
            0
        )
        - 0.5
    )
    view = (yaw, pitch, 0.265, center[0], -center[1])
    images = []
    for t, name in ((0, "中性"), (1, "张嘴")):
        for i, d in enumerate((a, b)):
            p = d.points + t * d.moves[0]
            pic = draw_surface(
                p,
                d.faces[np.isin(d.tags, (1, 2))],
                d.cells,
                view,
                600,
                row["rows"] + [row["lower"]],
                row["columns"],
                unpaired=True,
            )
            ratio = stats["active"][i]["samples"][64 * t][3]
            phase = ("调整前", "调整后")[i]
            images.append((f"{name}　/　{phase}　最大格边长短比 {ratio:.2f}", pic))
    sheet(
        images,
        2,
        "侧颌　/　保留原格边，重排两侧间距",
        "红色为四条横排和下缘短转向，黄色为四条纵列。实导出格边，按真实三角面遮挡。",
    ).save(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("before", "after"):
        parser.add_argument(key, nargs=2, type=Path, metavar=("REPORT", "DIR"))
    parser.add_argument("crossings", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    a, b = load(*args.before), load(*args.after)
    for field in ("index", "cells", "paths"):
        np.testing.assert_array_equal(getattr(a, field), getattr(b, field))
    np.testing.assert_array_equal(a.moves[1:], b.moves[1:])
    receipt = json.loads(args.after[0].read_bytes())["jaw_spacing"]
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
    image = args.output.with_suffix(".png")
    if image.exists() or args.output.exists():
        raise FileExistsError(args.output)
    plate(a, b, receipt["panels"][0], sides[0], image)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    print("JAW_SPACING", b.sha256, [s["active"][1]["peaks"] for s in sides])


if __name__ == "__main__":
    main()
