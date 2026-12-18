"""Plot verified skin cells from verify_surface_bands.py, not inferred GLB pairs."""

import json
import sys
from pathlib import Path

import numpy as np

from quad_projection import camera, draw_surface, sheet


def station_sheet(path, data):
    """Revisit the worst individual stations, not necessarily peak turns of a run."""
    panels = []
    stations = data["stations"]
    cells = data["new_cells"].tolist()

    def angle(p, triples):
        x, y = np.diff(p[triples], axis=1).transpose(1, 0, 2)
        return np.degrees(
            np.arctan2(np.linalg.norm(np.cross(x, y), axis=1), (x * y).sum(1))
        )

    for label, pose, yaw, pitch, scale, low, high in [
        ("外眼角", "", 48, 0, 0.12, 1576, np.inf),
        ("下巴", "", 30, -40, 0.15, 0, 1546),
        ("口周 · 全开", "_open", 20, 0, 0.10, 1546, 1576),
    ]:
        before, after = data["last" + pose], data["new" + pose]
        old = angle(data["old" + pose], data["source_stations"])
        change = angle(before, stations) - old
        x, _, z = before[stations[:, 1]].T
        ids = np.flatnonzero((change > 1) & (x < 0) & (z >= low) & (z < high))
        if not len(ids):
            continue
        worst = stations[ids[np.argmax(change[ids])]]
        u, v, _ = camera(before, (yaw, pitch, 1, 0, 0), 1)[worst[1]]
        view = (yaw, pitch, scale, u - 0.5, 0.5 - v)
        for points, version in [(before, "精修前"), (after, "精修后")]:
            value = angle(points, worst[None])[0]
            use_prior = points is before and "prior_faces" in data
            image = draw_surface(
                points,
                data["prior_faces" if use_prior else "new_faces"],
                data["prior_cells"].tolist() if use_prior else cells,
                view,
                560,
                [worst],
                stations[ids],
                [worst[1]],
            )
            panels.append((f"{label}  /  {version}     {value:.2f}°", image))
    if panels:
        sheet(
            panels,
            2,
            "单个转角复核   /   相同位置与机位",
            "红线为各区此前退步最大的左侧转角，金色为附近其他退步点。标注为三维转角，不是投影角。",
        ).save(path.with_suffix(".stations.png"))


def detail_sheet(path, report, data):
    """Draw shared runs using the actual topology of each export."""

    def mesh(prior):
        prefix = "prior" if prior and "prior_faces" in data else "new"
        return data[prefix + "_faces"], data[prefix + "_cells"].tolist()

    before = data["previous_open"]
    after = data["new_open"]
    panels = []

    def peak(points, triples):
        a, b, c = np.moveaxis(points[triples], 1, 0)
        x, y = b - a, c - b
        degrees = np.degrees(
            np.arctan2(np.linalg.norm(np.cross(x, y), axis=1), (x * y).sum(1))
        )
        return degrees.max(), triples[degrees.argmax(), 1]

    targets = {"外眼角": [], "口周": []}
    for run in report["matched_runs"]["open"]:
        triples = np.array(run["stations"])
        angle, i = peak(before, triples)
        if angle > run["old_peak"] + 1 and before[i, 0] < 0:
            targets["外眼角" if before[i, 2] >= 1576 else "口周"].append(triples)

    rows = [r["ids"] for r in report["candidate"]["-1"]]
    for key, title in [("previous", "早期版"), ("new", "新版")]:
        faces, cells = mesh(key == "previous")
        p = data[key]
        angles = [
            peak(p, np.lib.stride_tricks.sliding_window_view(row, 3))[0] for row in rows
        ]
        img = draw_surface(
            p,
            faces,
            cells,
            (30, -40, 0.205, 0.104, -0.264),
            620,
            rows,
            list(zip(*rows)),
            [rows[1][-1]],
        )
        panels.append(
            (title + "  /  下巴三排    " + " · ".join(f"{a:.1f}°" for a in angles), img)
        )
    for label, paths in targets.items():
        if not paths:
            continue
        yaw, scale = (48, 0.12) if label == "外眼角" else (20, 0.19)
        ids = [peak(before, r)[1] for r in paths]
        u, v, _ = camera(before, (yaw, 0, 1, 0, 0), 1)[ids].mean(0)
        view = (yaw, 0, scale, u - 0.5, 0.5 - v)
        for p, title in [(before, "早期版"), (after, "新版")]:
            faces, cells = mesh(p is before)
            angles, marked = zip(*(peak(p, r) for r in paths))
            img = draw_surface(
                p, faces, cells, view, 620, np.concatenate(paths), (), marked
            )
            panels.append(
                (
                    title
                    + "  /  全开 · "
                    + label
                    + "    "
                    + " · ".join(f"{a:.1f}°" for a in angles),
                    img,
                )
            )
    sheet(
        panels,
        2,
        "汇流与折点   /   相同四边格，早期版与本次生成结果",
        "红线为实际走线，角度为整段最大转角。圆点标出下巴三价点、张嘴时眼角和口周的峰值位置。",
    ).save(path.with_suffix(".detail.png"))


def main(path):
    report = json.loads(path.read_text(encoding="utf-8"))
    with np.load(path.with_suffix(".npz")) as data:
        if "last" in data:
            station_sheet(path, data)
        if "previous" in data:
            detail_sheet(path, report, data)
        panels = []
        for label, view in [
            ("正面", (0, 0, 1.08, 0, 0)),
            ("斜侧", (45, 0, 0.79, 0.11, -0.13)),
            ("仰视", (30, -40, 0.16, 0.125, -0.264)),
        ]:
            for name, key, title in [
                ("old", "baseline", "原版"),
                ("new", "candidate", "新版"),
            ]:
                stats = report[key]
                rows = [r["ids"] for r in stats["-1"]] if label == "仰视" else []
                img = draw_surface(
                    data[name],
                    data[name + "_faces"],
                    data[name + "_cells"].tolist(),
                    view,
                    720,
                    rows,
                    list(zip(*rows)),
                )
                panels.append(
                    (f"{label}  /  {title}    {stats['cells']} 个皮肤四边格", img)
                )
        sheet(
            panels,
            2,
            "全脸面带   /   相同机位，实际导出位置",
            "只画有生成来源的皮肤四边格。红线沿原标注的三排实边，黄色为横向连接；无来源格和其他部件只作遮挡。",
        ).save(path.with_suffix(".png"))
        changes = report["matched_runs"]["neutral"]
        better = [
            p
            for row in changes
            if row["old_peak"] - row["new_peak"] > 1
            for p in row["stations"]
        ]
        worse = [
            p
            for row in changes
            if row["new_peak"] - row["old_peak"] > 1
            for p in row["stations"]
        ]
        panels = []
        for label, view in [
            ("正面", (0, 0, 1.08, 0, 0)),
            ("侧面", (85, 0, 1.08, 0, 0)),
            ("口鼻与下颌", (15, 0, 0.51, 0.075, -0.25)),
            ("下巴与底片", (30, -40, 0.42, 0.10, -0.26)),
        ]:
            panels.append(
                (
                    label,
                    draw_surface(
                        data["new"],
                        data["new_faces"],
                        data["new_cells"].tolist(),
                        view,
                        720,
                        worse,
                        better,
                    ),
                )
            )
        totals = report["same_stations"]["neutral"]["rail_peaks"]
        sheet(
            panels,
            2,
            "沿排最大转角   /   新版中性脸",
            f"可对照的 {totals['runs']} 段连续走线：金色为减小超过 1°（{totals['better_1deg']} 段），红色为增大超过 1°（{totals['worse_1deg']} 段）。其余不标色。",
        ).save(path.with_suffix(".runs.png"))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
