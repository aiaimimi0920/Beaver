"""Three arcs and six spokes above the mouth: real speech, material and contact."""

import argparse
import json
from pathlib import Path

import numpy as np
from mouth_audit import check_uv
from quad_projection import camera, draw_surface, sheet
from surface_overlay import drift_bound
from verify_cheek_course import COLUMNS, check_pairs, speech_clearance
from verify_jaw_spacing import SPANS, complete_panel, scan_turns
from verify_lower_relief import load


def finish_groups(a, b, tests, guard):
    """Use whole quads and their outside folds, not just triangles containing handles."""
    result = {}
    for key, ids, counts in tests:
        old, new = [complete_panel(d, ids) for d in (a, b)]
        for r in (old, new):
            assert (r["cells"], r["stations"], r["hinges"]) == counts
            assert r["triangles"] == r["cells"] * 2
        change = np.subtract(new["peaks"], old["peaks"])
        change[[4, 7, 9, 11, 13]] *= -1
        assert (change <= 1e-9).all(), (key, change)
        diff = np.subtract(new["samples"], old["samples"])
        diff[:, 4] *= -1
        guard(key, change, diff)
        result[key] = [old, new]
    return result


def compare_groups(a, b, row):
    (course,) = [r for r in a.plans["cheek_course"] if r["side"] == row["side"]]
    tests = [
        ("inside", row["inside"], (24, 45, 82)),
        ("active", row["active"], (120, 235, 385)),
        ("prior_corner", a.index[course["inside"]], (13, 24, 47)),
        ("prior_cheek", a.index[course["active"]], (126, 242, 405)),
    ]

    def guard(key, change, diff):
        assert (diff[:, :6] <= 1e-9).all(), (key, diff[:, :6].max(0))
        if key in ("inside", "active"):
            assert (diff[:, :6] < 0).all() and (change[:13] < 0).all()
        if key == "inside":
            assert change[13] < 0 and (diff[:, 6] < 0).all()

    return finish_groups(a, b, tests, guard)


def compare(a, b, row):
    side, free = row["side"], row["active"]
    result = compare_groups(a, b, row)
    result.update(
        scan_turns(a, b, row, rails=("rows", "columns"), limit=2.65), side=side
    )
    assert len(result["max_change_by_line_deg"]) == 9
    touched = np.isin(a.faces, free).any(1)
    tri = a.faces[touched]
    assert len(tri) == 235
    chart = {"side": side, "rim": np.setdiff1d(tri, free).tolist(), "inside": free}
    result["material"] = check_uv(a, b, chart, ear_masks=(touched, touched))
    result["surface"] = drift_bound(a, b, [tri, tri], side, steps=256, frontal=True)
    assert result["surface"]["continuous_upper_mm"] < 0.12
    result["clearance"] = speech_clearance(b, tri, 0.70)
    return result


def plate(a, b, row, stats, output):
    center = camera(a.points, (12, 0, 1, 0, 0), 1)[row["inside"], :2].mean(0) - 0.5
    view = (12, 0, 0.155, center[0], -center[1] + 0.006)
    images = []
    for t, label in ((0, "中性"), (0.5, "半张嘴"), (1, "张嘴")):
        for i, d in enumerate((a, b)):
            pic = draw_surface(
                d.points + t * d.moves[0],
                d.faces[np.isin(d.tags, (1, 2))],
                d.cells,
                view,
                534,
                row["rows"],
                row["columns"],
                unpaired=True,
            )
            before = ("调整前", "调整后")[i]
            values = stats["inside"][i]["samples"][round(64 * t)]
            images.append(
                (
                    f"{label}　/　{before}　转角峰值 {values[1]:.1f}°　节距比 {values[2]:.2f}",
                    pic,
                )
            )
    sheet(
        images,
        2,
        "口角上缘到颊部　/　三排横带与六条纵带",
        "红色为沿唇线的横带，黄色为向外展开的纵带。读回实导出格边，峰值统计相同的 24 格区域。",
    ).save(output)


def verify_finish(stage, description, evaluate, draw):
    parser = argparse.ArgumentParser(description=description)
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
    np.testing.assert_array_equal(a.moves[1:], b.moves[1:])
    receipt = json.loads(args.after[0].read_bytes())[stage]
    assert a.sha256 == receipt["parent_sha256"]
    assert [r["side"] for r in receipt["panels"]] == [-1, 1]
    check_pairs(a, b, json.loads(args.crossings.read_bytes()))
    sides = [evaluate(a, b, row) for row in receipt["panels"]]
    result = {
        "sha256": [a.sha256, b.sha256],
        "columns": COLUMNS,
        "spans_mm": SPANS,
        "sides": sides,
    }
    draw(a, b, receipt["panels"][0], sides[0], image)
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2, allow_nan=False)
    print(stage.upper(), b.sha256, [s["inside"][1]["peaks"] for s in sides])


def main():
    verify_finish("upper_wing", __doc__, compare, plate)


if __name__ == "__main__":
    main()
