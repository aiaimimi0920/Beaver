"""Audit same-topology detail passes using fixed neutral regions and real edges."""

import json
import sys
from pathlib import Path

import numpy as np

from compare_surface_finish import clearance, measures
from quad_projection import camera, draw_surface, sheet

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from surface_bands import surface_network


def regions(points):
    """Diagnostic windows in the calibrated Aster frame (mm), not solver inputs."""
    x, y, z = points.T
    a = abs(x)
    return np.select(
        [
            z > 1660,
            z > 1635,
            (a < 16) & (z > 1576),
            (a > 63) & (z > 1570),
            z > 1600,
            z > 1576,
            (a < 24) & (z >= 1546),
            (a >= 24) & (z >= 1546),
            y > -55,
        ],
        [
            "forehead",
            "brow",
            "nose",
            "temple",
            "eye",
            "cheek",
            "mouth",
            "jaw",
            "underside",
        ],
        "chin",
    )


def compare(before, after, paths, cells):
    neutral = before["new"]
    stations = regions(neutral[paths[:, 1]])
    panels = regions(neutral[cells].mean(1))
    result = {}
    for key in ("new", "new_open"):
        rows = {}
        for data in (before, after):
            turns, ratios = measures(data[key], paths)
            corners = clearance(data[key], cells)
            for name in np.unique(stations):
                selected = stations == name
                rows.setdefault(str(name), []).append(
                    {
                        "stations": int(selected.sum()),
                        "turn_p90": float(np.percentile(turns[selected], 90)),
                        "turn_peak": float(turns[selected].max()),
                        "ratio_peak": float(ratios[selected].max()),
                        "min_corner": float(corners[panels == name].min()),
                    }
                )
        result[key] = rows
    return result


def illustrate(before, after, paths, cells, dst):
    panels = []
    neutral = before["new"]
    x, _, _ = neutral[paths[:, 1]].T
    zones = regions(neutral[paths[:, 1]])
    # Preselect once, based only on turns in the previous export.
    for title, zone, key, yaw, scale in [
        ("眉弓", "brow", "new", 15, 0.145),
        ("眼下至颊面", "cheek", "new", 35, 0.155),
        ("张嘴 · 下唇侧", "mouth", "new_open", 15, 0.115),
    ]:
        turns = measures(before[key], paths)[0]
        i = np.where((zones == zone) & (x < 0), turns, -np.inf).argmax()
        rail = paths[i]
        u, v, _ = camera(before[key], (yaw, 0, 1, 0, 0), 1)[rail[1]]
        view = (yaw, 0, scale, u - 0.5, 0.5 - v)
        for label, data in [("前", before), ("后", after)]:
            p = data[key]
            angle = measures(p, rail[None])[0].item()
            image = draw_surface(
                p, data["new_faces"], cells.tolist(), view, 500, [rail], (), [rail[1]]
            )
            panels.append((f"{title}   /   {label}   {angle:.2f}°", image))
    # Two opposing three-way terminations at a fixed six-way junction.
    valence = np.bincount(cells.ravel())
    wedge = (valence[cells] == 6) & (np.roll(valence[cells], 2, axis=1) == 3)
    wedge &= abs(neutral[cells, 0]) < 0.01
    assert wedge.sum() == 2
    centers = np.unique(cells[wedge])
    assert len(centers) == 1
    center = centers.item()
    rails = [np.roll(cells[row], 1 - col)[:3] for row, col in zip(*np.where(wedge))]
    u, v, _ = camera(neutral, (0, 0, 1, 0, 0), 1)[center]
    view = (0, 0, 0.10, u - 0.5, 0.5 - v + 0.012)
    for label, data in [("前", before), ("后", after)]:
        p = data["new"]
        margin = clearance(p, cells)[wedge].min()
        image = draw_surface(
            p, data["new_faces"], cells.tolist(), view, 500, rails, (), [center]
        )
        panels.append((f"下唇下方   /   {label}    余量 {margin:.3f}", image))
    sheet(
        panels,
        2,
        "局部四边面带   /   相同机位与顶点",
        "前三排为红线的三维转角，末排为两侧窄角的较小余量。保留真实遮挡。",
    ).save(dst.with_suffix(".regions.png"))


def main(old, new, folder):
    bands = json.loads((folder / "generation_report.json").read_text(encoding="utf-8"))[
        "surface_bands"
    ]
    with (
        np.load(old.with_suffix(".npz")) as before,
        np.load(new.with_suffix(".npz")) as after,
    ):
        for key in ("new_faces", "new_cells"):
            np.testing.assert_array_equal(before[key], after[key])
        cells = after["new_cells"]
        np.testing.assert_array_equal(cells, bands["cells"])
        paths = np.array(surface_network(bands["cells"], set(bands["hard"]))[0])
        assert len(paths) == bands["paths"]
        distance = np.linalg.norm(after["new"] - before["new"], axis=1)
        moved = np.flatnonzero(distance)
        assert set(moved) <= set(bands["free"])
        result = compare(before, after, paths, cells)
        result["moved"] = len(moved)
        result["max_mm"] = float(distance.max())
        for key, rows in result.items():
            if isinstance(rows, dict):
                for name, pair in rows.items():
                    print(
                        key,
                        name,
                        np.round([list(row.values()) for row in pair], 4).tolist(),
                    )
        print("moved", len(moved), result["max_mm"])
        illustrate(before, after, paths, cells, new)
        with new.with_suffix(".regions.json").open("x", encoding="utf-8") as file:
            json.dump(result, file, indent=2, allow_nan=False)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
