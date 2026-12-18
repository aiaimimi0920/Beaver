"""Show the final skin, including every triangle not backed by a verified quad."""

import argparse
import json
from itertools import pairwise
from pathlib import Path

import numpy as np
from compare_malar_coupling import compression_meter, vertical_stations
from compare_orbital_turn import blink_stations
from compare_surface_finish import measures
from physical_turn import follow
from quad_projection import camera, draw_surface, sheet
from verify_lower_relief import load
from verify_profile import rail_stats
from verify_sparse_crown import before_jaw, survivors


def plot(d, view, size, rails=(), posts=(), marked=(), *, key=0, weight=0):
    skin = d.faces[np.isin(d.tags, [1, 2])]
    return draw_surface(
        d.points + weight * d.moves[key],
        skin,
        d.cells,
        view,
        size,
        rails,
        posts,
        marked,
        unpaired=True,
    )


def temple_plate(parent, final, root, previous):
    panels = []
    for row in final.source["surface_crown"]["temple_return"]["panels"]:
        rim, inside = row["rim"], row["inside"]
        side = row["side"]
        yaw = -side * 74
        screen = camera(final.points, (yaw, 0, 1, 0, 0), 1)[rim, :2]
        x, y = (screen.max(0) + screen.min(0)) / 2 - 0.5
        view = (yaw, 0, 0.239, x, -y)
        original = [
            list(pair) for f in previous[row["source"]] for pair in pairwise([*f, f[0]])
        ]
        paths = final.paths[final.paths[:, 1] == inside[0]]
        (u,) = [t for t in paths if rim[1] in t]
        (v,) = [t for t in paths if rim[8] in t]
        angles = measures(final.points, np.array([u, v]))[0]
        before = plot(parent, view, 560, original)
        after = plot(final, view, 560, [u], [v], [inside[0]])
        panels.extend(
            [
                (f"原三角扇　/　{yaw:+d}°　9 个三角", before),
                (
                    f"重接后　/　5 格 ＋ 1 个三角面　{angles[0]:.2f}° · {angles[1]:.2f}°",
                    after,
                ),
            ]
        )
    sheet(
        panels,
        2,
        "太阳穴上缘　/　从发际线接回侧脸",
        "左：原扇区全部实边。右：红、黄线为两条连续面带，圆点为交点；顶端仍留一个收口三角。",
    ).save(root / "temple.png")


def entry_plate(base, final, root):
    panels = []
    for t, pose in ((0, "中性"), (1, "张嘴")):
        for d, name in ((base, "优化前"), (final, "优化后")):
            rows = d.rows[0]
            p = d.points + d.moves[0] * t
            angle = measures(p, rows[0, 1:4][None])[0][0]
            posts = follow(d.paths, rows[:, 1:6].T, 1, 0)
            spec = (30, -40, 0.126, 0.086, -0.239)
            pic = plot(d, spec, 545, rows, posts, [rows[0, 2]], weight=t)
            panels.append((f"{name}　/　{pose}　入口 {angle:.2f}°", pic))
    sheet(
        panels,
        2,
        "下巴入口　/　同三排、同一机位",
        "红色是横排，黄色是纵列，圆点为入口。角度按三维原边计算。",
    ).save(root / "entry.png")


def blink_report(d, root):
    panels, sides = [], []
    for record in d.plans["insets"]:
        if "orbit" not in record:
            continue
        source = record["orbit"]
        lanes = d.index[source["blink"]["lanes"]]
        strip = d.index[source["strip"]]
        assert min(lanes.min(), strip.min()) >= 0
        key = 1 if d.points[lanes[0, 0], 0] < 0 else 2
        orbit = {"strip": strip, "blink": {"lanes": lanes}}
        across = blink_stations(orbit)
        down = vertical_stations(orbit, d.paths)
        target = np.vstack([across, down])
        follow(d.paths, target, 0, 0)
        gauge = compression_meter(d.points, d.cells, lanes)
        samples = []
        yaw = 26 if key == 1 else -26
        x, y = camera(d.points, (yaw, 0, 1, 0, 0), 1)[lanes, :2].mean((0, 1)) - 0.5
        for i in range(65):
            t = i / 64
            p = d.points + t * d.moves[key]
            turns = measures(p, target)[0]
            u, v = float(turns[:4].max()), float(turns[4:].max())
            edge, stretch, margin = gauge(p)
            samples.append([t, u, v, edge, stretch, margin])
            if key == 1 and i % 16 == 0 and i != 48:
                image = plot(
                    d,
                    (yaw, 0, 0.155, x, -y + 0.01),
                    520,
                    across,
                    down,
                    key=key,
                    weight=t,
                )
                panels.append((f"闭眼 {t:.0%}　横向 {u:.2f}°　纵向 {v:.2f}°", image))
        sides.append({"side": -1 if key == 1 else 1, "samples": samples})
    assert sorted(s["side"] for s in sides) == [-1, 1]
    sheet(
        panels,
        2,
        "下眼睑外侧至颧骨　/　最终导出",
        "红线沿眼眶，黄线从下眼睑接向颧骨。数字为各方向在该姿态的最大三维转角。",
    ).save(root / "blink.png")
    return sides


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("base", "parent", "final"):
        parser.add_argument(key, nargs=2, type=Path, metavar=("REPORT", "DIR"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    base, parent, final = [load(*pair) for pair in (args.base, args.parent, args.final)]
    report = json.loads(args.final[0].read_bytes())
    assert report["temple_return"]["parent_sha256"] == parent.sha256
    prior = survivors(report, "chin_sole", len(final.points))
    previous = before_jaw(report, prior)
    np.testing.assert_array_equal(base.rows, previous[final.rows])
    changes = np.zeros(base.moves.shape[:2], dtype=bool)
    if "malar_step" in report:
        for panel in final.source["surface_crown"]["malar_step"]["panels"]:
            key = 1 if panel["side"] < 0 else 2
            changes[key, previous[panel["inside"][2:5:2]]] = True
        np.testing.assert_array_equal(
            np.argwhere(changes), report["malar_step"]["rekeyed"]
        )
    if "lid_sweep" in report:
        for key, panel in enumerate(final.source["surface_crown"]["lid_sweep"], 1):
            active = panel["active"]
            assert len(active) == len(set(active)) == 46
            assert not changes[key, previous[active]].any()
            changes[key, previous[active]] = True
    # The lower pass reuses 42 handles of lid_sweep; the upper return
    # touches a separate set. Count the union, not the sum of the passes.
    for stage, reused in (("orbit_finish", 42), ("temporal_arc", 0)):
        if stage not in report:
            continue
        finish = final.source["surface_crown"][stage]
        for key, row in enumerate(finish["panels"], 1):
            live = np.array(row["active"])[np.any(row["key_delta_mm"], axis=1)]
            assert len(live) == report[stage]["panels"][key - 1]["blink_controls"]
            assert np.count_nonzero(changes[key, previous[live]]) == reused
            changes[key, previous[live]] = True
    kept = previous[previous < len(base.points)]
    retired = np.setdiff1d(np.arange(len(base.points)), kept)
    assert not base.moves[1:, retired].any()
    blink_diff = base.moves[1:, kept] != final.moves[1:, : len(kept)]
    np.testing.assert_array_equal(blink_diff.any(2), changes[1:, kept])
    root = args.output
    root.mkdir()
    temple_plate(parent, final, root, previous)
    entry_plate(base, final, root)
    data = {
        "sha256": [d.sha256 for d in (base, parent, final)],
        "chin": [
            rail_stats(final.points, rows, side)
            for rows, side in zip(final.rows, [-1, 1], strict=True)
        ],
        "blink_columns": [
            "weight",
            "across_deg",
            "down_deg",
            "shortest_relative_edge",
            "min_center_stretch",
            "min_corner_sine",
        ],
        "blink": blink_report(final, root),
    }
    details = (
        report.get("chin_sole")
        or report.get("jaw_bridge")
        or report.get("malar_step", report["temple_return"])
    )
    paired = 2 * len(final.cells)
    count = details["skin_triangles"]
    assert count - paired == details["unpaired_skin_triangles"]
    panels = [
        (f"偏航 {yaw}°", plot(final, (yaw, 0, 1.10, 0, 0), 800)) for yaw in (0, 38, 74)
    ]
    sheet(
        panels,
        3,
        "全脸皮肤　/　实导出布线",
        f"共 {len(final.cells)} 个可追踪四边格，保留 {count - paired} 个独立三角。只隐藏有配对证据的对角线；不含眼球、眉睫、头发和耳廓。",
    ).save(root / "skin.png")
    (root / "measurements.json").write_text(
        json.dumps(data, indent=2, allow_nan=False), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
