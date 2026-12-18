"""Audit the post-canthus arch, brow and cheek junction on both exported blinks."""

import json

import numpy as np
from arch_audit import arch_layout
from compare_surface_finish import measures
from orbital_motion import blink_field, mixed_drift, rates
from physical_turn import arc_turns, follow
from plot_return_flow import plot
from quad_projection import camera, sheet
from swept_clearance import skin_clearance
from verify_cheek_course import COLUMNS, SPANS
from verify_jaw_envelope import STEPS, inputs, paired
from verify_lid_sweep import skin_pairs
from verify_temporal_arc import PANELS

RADII = (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8)


def compare_lines(a, b, lines, spans):
    triples = np.lib.stride_tricks.sliding_window_view(lines, 3, axis=1)
    native, fixed = [], []
    for d in (a, b):
        follow(d.paths, lines, 0, 0)
        mm, bends = [], []
        for t in STEPS:
            p = d.points + t * d.moves[0]
            mm.append(arc_turns(p, lines, spans, 513, knots=True))
            turns = measures(p, triples.reshape(-1, 3))[0].reshape(len(lines), -1)
            bends.append(turns.max(1))
        fixed.append(np.array(mm))
        native.append(np.array(bends))
    delta = fixed[1] - fixed[0]
    drift = native[1] - native[0]
    assert delta.max() < 1e-8, delta.max(0)
    assert drift.max() < 1e-8, drift.max(0)
    return {
        "lines": lines.tolist(),
        "spans_mm": spans,
        "max_change_deg": delta.max(0).tolist(),
        "max_station_change_deg": drift.max(0).tolist(),
        "peaks_deg": [q.max(0).tolist() for q in fixed],
        "native_deg": [q.tolist() for q in native],
    }


def compare(a, b, panel):
    side = panel["side"]
    key = 1 if side < 0 else 2
    row, brow, ids = arch_layout(b, b.index, side)
    np.testing.assert_array_equal(ids, panel["active"])
    x, y = blink_field(a, key), blink_field(b, key)
    grid = np.array(row["active"])
    still = grid[~a.moves[key, grid].any(1)]
    (step,) = [
        p
        for p in b.source["surface_crown"]["malar_step"]["panels"]
        if p["side"] == side
    ]
    # The five cheek junction cells remain anchored but their outside
    # hinges share vertices with the two southernmost canthus controls.
    groups = {
        name: (row[name], (cells, stations, cells * 2, hinges))
        for name, (cells, stations, hinges) in PANELS.items()
    }
    groups.update(
        stationary=(still, (28, 51, 56, 96)),
        brow=(brow, (20, 35, 40, 69)),
        crown=(ids[:40], (55, 102, 110, 181)),
        combined=(ids, (74, 136, 148, 242)),
        malar=(step["cells"], (16, 20, 32, 57)),
    )
    regions = {name: paired(x, y, *g) for name, g in groups.items()}
    corner = np.array(row["canthus"]).reshape(4, 4)
    rays = follow(a.paths, corner, 2, 1)
    lines = {
        "upper": compare_lines(x, y, np.array(row["rows"]), SPANS),
        "posts": compare_lines(x, y, np.array(row["posts"]), SPANS),
        "canthus": compare_lines(x, y, rays, RADII),
    }
    # The protected pivot is deliberately not a free variable. Inspect the
    # four incident cells separately so panel-wide peaks cannot conceal it.
    pivot = [corner[-1, 0]]
    regions["pivot"] = paired(x, y, pivot, (4, 6, 8, 16))
    tri = b.faces[np.isin(b.faces, ids).any(1)]
    surface = mixed_drift(a, b, tri, side)
    assert surface["mixed_upper_mm"] < 0.14
    return {
        "side": side,
        "regions": regions,
        "lines": lines,
        "surface": surface,
        "rates": rates(x, y, ids, (136, 234)),
        "clearance": skin_clearance(b, tri, side, 0.02),
        "nonadjacent": skin_pairs(b, tri, side, 0.4),
    }


def plate(a, b, result, path):
    images = []
    lines = result["lines"]
    rows = np.array(lines["upper"]["lines"])
    posts = lines["posts"]["lines"] + lines["canthus"]["lines"]
    aim = rows[2, 5:8]
    screen = camera(a.points + 0.5 * a.moves[1], (38, 0, 1, 0, 0), 1)[
        np.unique(posts), :2
    ]
    x, y = (screen.max(0) + screen.min(0)) / 2 - 0.5
    view = (38, 0, 0.152, x, -y)
    for t, pose in ((0, "睁眼"), (0.5, "半闭"), (1, "全闭")):
        for i, d in enumerate((a, b)):
            pic = plot(d, view, 540, rows, posts, aim, key=1, weight=t)
            points = d.points + t * d.moves[1]
            peak = measures(points, aim[None])[0][0]
            images.append((f"{pose}　{('原版', '精修')[i]}　标记处 {peak:.2f}°", pic))
    sheet(
        images,
        2,
        "外眼角至额侧　/　同机位闭眼过程",
        "红色为绕眼横带，黄色为跨向额侧的纵列。标记处按相邻两条三维实边计算。",
    ).save(path)


def main():
    a, b, out = inputs("temple_arch")
    for field in ("index", "cells", "paths", "faces", "tags", "moves"):
        np.testing.assert_array_equal(getattr(a, field), getattr(b, field))
    panels = b.source["surface_crown"]["temple_arch"]
    sides = [compare(a, b, p) for p in panels]
    plate(a, b, sides[0], out.with_suffix(".png"))
    with out.open("x", encoding="utf-8") as file:
        json.dump(
            {"sha256": [a.sha256, b.sha256], "columns": COLUMNS, "sides": sides},
            file,
            indent=2,
            allow_nan=False,
        )
    for r in sides:
        print("TEMPLE_ARCH", r["side"], r["surface"]["mixed_upper_mm"], r["rates"])


if __name__ == "__main__":
    main()
