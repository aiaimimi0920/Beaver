"""Audit the temple and sublabial replacements, or their same-topology fit."""

import json
import sys
from collections import defaultdict
from itertools import pairwise
from pathlib import Path

import numpy as np

from compare_surface_finish import clearance, measures
from quad_projection import camera, draw_surface, sheet
from surface_quality import check_stations

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from surface_bands import surface_network


def steps(row):
    return pairwise([*row, row[0]])


def neighborhood(triangles, nodes, hard):
    """Include the outside face of each rim edge, but not unrelated hinges."""
    adjacent = defaultdict(list)
    for i, t in enumerate(triangles):
        for edge in steps(t):
            adjacent[tuple(sorted(edge))].append(i)
    inside = set(np.flatnonzero(np.isin(triangles, nodes).all(1)))
    pairs = [
        pair
        for edge, pair in adjacent.items()
        if len(pair) == 2 and inside.intersection(pair) and not set(edge) <= hard
    ]
    return triangles[pairs]


def hinge(p, pairs):
    a, b, c = np.moveaxis(p[pairs], 2, 0)
    normal = np.cross(b - a, c - a)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    return float(np.degrees(np.arccos(np.clip(normal.prod(1).sum(-1), -1, 1))).max())


def compare(a, b, bands):
    old, new = a["new"], b["new"]
    assert len(new) == len(old) + 8
    for key in ("new", "new_open"):
        np.testing.assert_array_equal(a[key], b[key][: len(old)])
    hard = set(bands["hard"])
    paths = [set(surface_network(x["new_cells"].tolist(), hard)[0]) for x in (a, b)]
    check_stations(*paths, bands)
    common = paths[0] & paths[1]
    add = np.array(sorted(paths[1] - paths[0]))
    result = {
        "preserved": len(common),
        "retired": len(paths[0] - common),
        "added": len(add),
    }
    assert len(add) == 54 and result["retired"] == 6
    patches = []
    for plan in bands["insets"]:
        nodes = plan["nodes"]
        lip = len(nodes) == 7
        rim = nodes[: 6 if lip else 24]
        pair_a = neighborhood(a["new_faces"], rim, hard)
        pair_b = neighborhood(b["new_faces"], nodes, hard)
        current = np.array(plan["cells"])
        if lip:
            for data, degree in [(a, 6), (b, 4)]:
                assert np.count_nonzero(data["new_cells"] == rim[0]) == degree
            assert np.isin(b["new_faces"], [rim[0], rim[3]]).sum(1).max() == 1
        else:
            assert all(
                (
                    min(nodes[i], nodes[28 - i]),
                    nodes[i + 17],
                    max(nodes[i], nodes[28 - i]),
                )
                in paths[1]
                for i in (7, 8, 9)
            )
        samples = []
        for t in np.linspace(0, 1, 17):
            x = old + t * (a["new_open"] - old)
            y = new + t * (b["new_open"] - new)
            samples.append(
                {
                    "open": float(t),
                    "min_clearance": float(clearance(y, current).min()),
                    "peak_dihedral": [hinge(x, pair_a), hinge(y, pair_b)],
                }
            )
        margin = min(row["min_clearance"] for row in samples)
        assert margin > 0.4
        print("lip" if lip else "temple", margin, samples[0], samples[-1])
        patches.append(samples)
    for key in ("new", "new_open"):
        turn, ratio = measures(b[key], add)
        result[key] = {"max_turn": float(turn.max()), "max_ratio": float(ratio.max())}
    return {**result, "patches": patches}


def plot(a, b, bands, path):
    temple, lip = [
        next(
            row["nodes"]
            for row in bands["insets"]
            if len(row["nodes"]) == n and b["new"][row["nodes"][1], 0] < 0
        )
        for n in (27, 7)
    ]
    panels = []
    for title, key, pin, yaw, scale, raw in [
        ("太阳穴", "new", temple[25], 65, 0.27, False),
        ("太阳穴 · 实际切分", "new", temple[25], 65, 0.27, True),
        ("下唇下方", "new", lip[5], 0, 0.12, False),
        ("下唇下方 · 张嘴", "new_open", lip[5], 0, 0.12, False),
    ]:
        u, v, _ = camera(b[key], (yaw, 0, 1, 0, 0), 1)[pin]
        for version, data in [("前", a), ("后", b)]:
            view = (yaw, 0, scale, u - 0.5, 0.5 - v)
            frame = draw_surface(
                data[key],
                data["new_faces"],
                data["new_cells"].tolist(),
                view,
                520,
                raw=raw,
            )
            panels.append((f"{title}   /   {version}", frame))
    sheet(
        panels,
        2,
        "太阳穴与下唇   /   同机位重接前后",
        "第二排展示全部三角边。其余只画真实四边格，保留遮挡与收口三角形。",
    ).save(path.with_suffix(".insets.png"))


def compare_fit(a, b, bands, dst):
    from compare_surface_finish import compare as matched

    runs = json.loads(dst.read_text(encoding="utf-8"))["matched_runs"]["neutral"]
    stats = matched(a, b, runs)
    assert max(row["max_run_increase"] for row in stats["samples"]) < 1
    before, after = a["new"], b["new"]
    plans = bands["insets"]
    hard = set(bands["hard"])
    paths = np.array(surface_network(bands["cells"], hard)[0])
    distance = np.linalg.norm(after - before, axis=1)
    allowed = {i for plan in plans for i in plan["fit"]["free"]}
    assert len(allowed) == 36 and not allowed & hard
    assert set(np.flatnonzero(distance)) <= allowed and distance.max() <= 0.8
    panels = []
    records = []
    for plan in plans:
        nodes = plan["nodes"]
        lip = bool(plan["removed"])
        region = neighborhood(a["new_faces"], nodes, hard)
        patch = np.asarray(plan["cells"])
        rails = paths[np.isin(paths[:, 1], nodes)]
        worst = rails[measures(before, rails)[0].argmax()]
        samples = []
        for t in np.linspace(0, 1, 17):
            x = before + t * (a["new_open"] - before)
            y = after + t * (b["new_open"] - after)
            angles = [hinge(p, region) for p in (x, y)]
            bends = [float(measures(p, rails)[0].max()) for p in (x, y)]
            margin = float(clearance(y, patch).min())
            assert margin > 0.45
            samples.append(
                {"open": float(t), "hinge": angles, "turn": bends, "minimum": margin}
            )
        assert all(row["hinge"][1] < row["hinge"][0] for row in samples[::16])
        if not lip:
            assert samples[0]["turn"][1] < samples[0]["turn"][0]
        records.append(samples)
        print("lip" if lip else "temple", samples[0], samples[-1])
        if before[nodes[1], 0] > 0:
            continue
        for key in ("new", "new_open") if lip else ("new",):
            title = (
                ("下唇 · 闭嘴" if key == "new" else "下唇 · 张嘴")
                if lip
                else "太阳穴 · 转角"
            )
            yaw, scale, pin = (0, 0.085, nodes[5]) if lip else (58, 0.145, worst[1])
            u, v, _ = camera(a[key], (yaw, 0, 1, 0, 0), 1)[pin]
            view = (yaw, 0, scale, u - 0.5, 0.5 - v)
            for name, data in [("前", a), ("后", b)]:
                p = data[key]
                if lip:
                    pair = max(region, key=lambda z: hinge(p, z[None]))
                    line = sorted(set(pair[0]) & set(pair[1]))
                    angle = hinge(p, region)
                else:
                    line, angle = worst, measures(p, worst[None])[0].item()
                frame = draw_surface(
                    p, data["new_faces"], bands["cells"], view, 540, [line], raw=lip
                )
                panels.append((f"{title}  /  {name}   {angle:.2f}°", frame))
    sheet(
        panels,
        2,
        "太阳穴与下唇   /   相同拓扑与机位",
        "上：同一排的三维转角。中、下：同一片区最陡的三角共边，峰值位置可能变化。",
    ).save(dst.with_suffix(".fit.png"))
    peak = max(
        float(
            (
                measures(after + t * (b["new_open"] - after), paths)[0]
                - measures(before + t * (a["new_open"] - before), paths)[0]
            ).max()
        )
        for t in np.linspace(0, 1, 17)
    )
    assert peak < 1
    print(
        "changed",
        np.count_nonzero(distance),
        "max mm",
        stats["max_mm"],
        "max increase",
        peak,
    )
    return {"patches": records, "matched": stats, "max_increase": peak}


def main(old, new, folder):
    bands = json.loads((folder / "generation_report.json").read_text(encoding="utf-8"))[
        "surface_bands"
    ]
    with np.load(old.with_suffix(".npz")) as a, np.load(new.with_suffix(".npz")) as b:
        if len(a["new"]) == len(b["new"]):
            result = compare_fit(a, b, bands, new)
            suffix = ".fit.json"
        else:
            result = compare(a, b, bands)
            print({k: v for k, v in result.items() if k != "patches"})
            plot(a, b, bands, new)
            suffix = ".insets.json"
        with new.with_suffix(suffix).open("x", encoding="utf-8") as file:
            json.dump(result, file, indent=2, allow_nan=False)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
