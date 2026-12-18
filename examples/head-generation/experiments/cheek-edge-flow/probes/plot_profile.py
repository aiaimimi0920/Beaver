"""Local review plates: real exported edges only; the reference never enters a solve."""

import argparse
import json
from pathlib import Path

import numpy as np
from compare_surface_finish import clearance, measures
from compare_surface_insets import surface_network
from malar_audit import orbit_for
from quad_flow_audit import reference
from quad_projection import draw_surface, sheet
from verify_profile import load_export


def describe(points, cells, hard):
    """Descriptive only: a reconstructed subset and a generated cage differ in density."""
    cells = np.asarray(cells)
    paths = np.asarray(surface_network(cells.tolist(), hard)[0])
    turn, ratio = measures(points, paths)
    margin = clearance(points, cells).min(1)
    station = points[paths[:, 1]]
    center = points[cells].mean(1)
    bottom = points[:, 2].min()
    result = {}
    for label, h in [("all", np.inf), ("lower_25_mm", 25)]:
        grid = center[:, 2] < bottom + h
        mask = station[:, 2] < bottom + h
        result[label] = {
            "cells": int(grid.sum()),
            "stations": int(mask.sum()),
            "p50_p90_peak_turn": np.percentile(turn[mask], [50, 90, 100]).tolist(),
            "p90_peak_ratio": np.percentile(ratio[mask], [90, 100]).tolist(),
            "min_p10_p50_corner": np.percentile(margin[grid], [0, 10, 50]).tolist(),
        }
    return result


def rail_samples(points, rows):
    """Same physical spans on all three marked rows, independent of edge count."""
    rows = np.asarray(rows)
    quads = np.stack(
        (rows[:-1, :-1], rows[1:, :-1], rows[1:, 1:], rows[:-1, 1:]), axis=-1
    )
    sine = clearance(points, quads.reshape(-1, 4))
    assert sine.min() > 0
    angles = np.rad2deg(np.arcsin(np.minimum(1, sine.min(1))))
    results = []
    for line in points[rows]:
        length = np.linalg.norm(np.diff(line, axis=0), axis=1)
        arc = np.r_[0, np.cumsum(length)]
        assert length.min() > 0 and arc[-1] > 16
        item = {"length_mm": float(arc[-1])}
        for span in (4, 8):
            # Include both limiting windows and slide along the real edges.
            centers = np.linspace(span, arc[-1] - span, 257)
            grid = centers[:, None] + [-span, 0, span]
            pts = np.stack([np.interp(grid, arc, x) for x in line.T], axis=-1)
            a, b = np.diff(pts, axis=1).transpose(1, 0, 2)
            turn = np.degrees(
                np.arctan2(np.linalg.norm(np.cross(a, b), axis=1), (a * b).sum(1))
            )
            item[f"p90_peak_{span}mm"] = np.percentile(turn, [90, 100]).tolist()
        results.append(item)
    return {"rows": results, "corner_margin_deg": angles.reshape(2, -1).tolist()}


def blink_nodes(model, target):
    """The compact export renumbers even untouched eye supports."""
    orbit = orbit_for(model, -1)
    if "buffer" in orbit["blink"]:
        nodes = np.asarray(orbit["blink"]["buffer"]["nodes"])
    else:
        # A pre-buffer control has no named stencil. Only reuse the
        # target indices after confirming the common strip and all cells.
        other = orbit_for(target, -1)
        np.testing.assert_array_equal(orbit["strip"], other["strip"])
        nodes = np.asarray(other["blink"]["buffer"]["nodes"])
    assert nodes.shape == (8, 3) and np.unique(nodes).size == 24
    cells = {tuple(sorted(row)) for row in model.cells}
    for i in range(7):
        for j in range(2):
            assert tuple(sorted(nodes[i : i + 2, j : j + 2].flat)) in cells
    return nodes


def write_plates(src, before, after, dst):
    ref, confirmed, source = reference(src)
    p, f, _, rails, posts = ref
    dst.mkdir(exist_ok=False)
    fields = {
        "reference_confirmed": describe(p, confirmed, set()),
        "reference_supported_cells": source["checked"],
        "reference_rail_peaks": [max(r["turn_deg"]) for r in source["rails"]],
        "equal_arc": {
            "reference": rail_samples(p, source["original_rows"]),
            "before": rail_samples(before.points, before.rows[0]),
            "after": rail_samples(after.points, after.rows[0]),
        },
        "before": describe(before.points, before.cells, before.hard),
        "after": describe(after.points, after.cells, after.hard),
        "export_sha256": [before.sha256, after.sha256],
    }
    with (dst / "field.json").open("x", encoding="utf-8") as file:
        json.dump(fields, file, indent=2, allow_nan=False)

    def view(d, spec, size, flow=(), cross=(), weights=(0, 0, 0), marks=()):
        v = d.points + np.einsum("i,ijk->jk", weights, d.moves)
        return draw_surface(v, d.faces, d.cells, spec, size, flow, cross, marks)

    close = (30, -40, 0.273, 0.111, -0.257)
    compact = "surface_crown" in after.source
    labels = ["高密", "减线"] if compact else ["调整前", "调整后"]
    models = (before, after)
    panels = [
        (
            "银狼  /  稳定配对区域",
            draw_surface(p, f, confirmed, close, 700, rails, posts),
        )
    ]
    for label, d in zip(labels, models):
        rows = d.rows[0]
        panels.append((label + "  /  实导出", view(d, close, 700, rows, rows.T)))
    sheet(
        panels,
        3,
        "下颌到脸颊  /  同机位追踪三排四边面",
        "红线沿着连续面带，黄线为横截边。银狼只画跨方案稳定的推断格；两张脸的端点与密度不同。",
    ).save(dst / "rails.png")

    panels = []
    for name, spec in [
        ("正面", (0, 0, 1.083, 0, 0)),
        ("侧前方", (54, 0, 1.083, 0, 0)),
        ("仰视", (30, -40, 1.1, 0, 0)),
    ]:
        panels.append(
            (name + "  /  银狼（稳定格）", draw_surface(p, f, confirmed, spec, 660))
        )
        panels.append((name + "  /  新生成", view(after, spec, 660)))
    sheet(
        panels,
        2,
        "独立脸  /  中性全貌",
        "所有三角面参与遮挡，只画有四边格证据的边。空白不表示缺面，亦不代表参考的原始控制笼。",
    ).save(dst / "overview.png")

    panels = []
    for name, spec in [
        ("下巴分流", (30, -40, 0.158, 0.159, -0.265)),
        ("下颌底面", (15, -70, 0.195, -0.086, -0.239)),
    ]:
        for label, d in zip(labels, models):
            marks = ()
            if name == "下巴分流" and d.bands.get("sleeves"):
                flow = d.rows[0, :, 2:]
                marks = flow[:, -1]
            elif name == "下巴分流":
                a, b = d.rows[0, 0, -2:]
                (path,) = [t for t in d.paths if t[1] == b and a in (t[0], t[2])]
                flow = [path]
                marks = [b]
            else:
                (flank,) = [
                    x for x in d.bands["flanks"] if d.points[x["nodes"][1], 0] < 0
                ]
                marks = np.array(flank["nodes"])[[17, 19]]
                flow = ()
            panels.append(
                (name + "  /  " + label, view(d, spec, 660, flow, marks=marks))
            )
    sheet(
        panels,
        2,
        "下巴  /  分流点与底面",
        (
            "上：两版均沿四价站延伸到中线。下：黄点是底面相邻的四价、五价汇流点。"
            if before.bands.get("sleeves")
            else "上：旧线在分流处转向底面，新线沿四价站延伸到中线。下：黄点是底面相邻的四价、五价汇流点。"
        ),
    ).save(dst / "exit.png")

    grids = [blink_nodes(d, after) for d in models]
    panels = []
    for t, name in [(0, "睁眼"), (0.5, "半闭"), (1, "全闭")]:
        for label, d, nodes in zip(labels, models, grids, strict=True):
            lanes = nodes[2:6, :2]
            panels.append(
                (
                    name + "  /  " + label,
                    view(
                        d,
                        (35, 0, 0.173, -0.165, -0.137),
                        600,
                        nodes.T,
                        nodes,
                        (0, t, 0),
                        lanes.ravel(),
                    ),
                )
            )
    sheet(
        panels,
        2,
        "下眼睑至颧骨  /  闭眼过程",
        "两列标出同一组点。红黄线交叉处为 8 × 3 支撑区，浅黄点是 4 × 2 核心；没有放大位移。",
    ).save(dst / "blink.png")

    panels = []
    for t, name in [(0, "中性"), (1, "张嘴")]:
        for label, d in zip(labels, models):
            panels.append(
                (
                    name + "  /  " + label,
                    view(d, (28, 0, 0.033, 0.0326, -0.359), 640, weights=(t, 0, 0)),
                )
            )
    sheet(
        panels,
        2,
        "嘴角  /  封口与两侧窄格",
        "同一缩放。仅绘制可追溯的四边格，不补画口腔与未配对三角形的边。",
    ).save(dst / "lip.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in (
        "old_report",
        "new_report",
        "old_dir",
        "new_dir",
        "reference_trace",
        "output",
    ):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    old = load_export(args.old_report, args.old_dir)
    new = load_export(args.new_report, args.new_dir)
    write_plates(args.reference_trace, old, new, args.output)
