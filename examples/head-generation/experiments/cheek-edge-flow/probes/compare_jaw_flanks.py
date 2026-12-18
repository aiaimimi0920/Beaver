"""Verify the marked lateral strip against the last export without the inserts."""

import json
import sys
from pathlib import Path

import numpy as np

from compare_surface_finish import clearance, measures
from quad_projection import draw_surface, sheet


def compare(before, after, plans, runs):
    a, b = before["new"], after["new"]
    stations = before["stations"]
    np.testing.assert_array_equal(stations, after["stations"])
    np.testing.assert_array_equal(before["new_cells"], after["prior_cells"])
    assert len(b) == len(a) + 6
    change = np.linalg.norm(b[: len(a)] - a, axis=1)
    allowed = set()
    for plan in plans:
        nodes = plan["nodes"]
        allowed.update(nodes[:21])
        # Not even the two ends of the crease or the open edge may float.
        assert not change[np.asarray(nodes)[[0, 5, 13, 14, 15, 16]]].any()
    assert set(np.flatnonzero(change)) <= allowed
    patches = np.array([q for plan in plans for q in plan["cells"]])
    assert len(patches) == 28
    lookup = {tuple(row): i for i, row in enumerate(stations)}
    indices = [[lookup[tuple(t)] for t in run["stations"]] for run in runs]
    samples = []
    for t in np.linspace(0, 1, 17):
        x = a + t * (before["new_open"] - a)
        y = b + t * (after["new_open"] - b)
        old = measures(x, stations)[0]
        new = measures(y, stations)[0]
        samples.append(
            {
                "open": float(t),
                "station_increase": float(max(new - old)),
                "run_increase": float(
                    max(new[ix].max() - old[ix].max() for ix in indices)
                ),
                "flank_clearance": float(clearance(y, patches).min()),
            }
        )
    result = {
        "changed": int(np.count_nonzero(change)),
        "max_mm": float(change.max()),
        "max_station_increase": max(row["station_increase"] for row in samples),
        "max_run_increase": max(row["run_increase"] for row in samples),
        "min_clearance": min(row["flank_clearance"] for row in samples),
    }
    print(result)
    assert result["max_station_increase"] <= 1 and result["max_run_increase"] <= 1
    assert result["min_clearance"] > 0.15
    return {**result, "samples": samples}


def plot(before, after, dst):
    # Original oblique panel: 720 px, 45 degrees. Keep the centre of the
    # user's box fixed while zooming; do not refit the camera per version.
    view = (
        45,
        0,
        0.79 * 250 / 720,
        0.11 + (115 - 360) * 0.79 / 720,
        -0.13 - (574 - 360) * 0.79 / 720,
    )
    panels = []
    for raw, title in [(False, "四边格"), (True, "实际三角切分")]:
        for data, version in [(before, "重接前"), (after, "重接后")]:
            frame = draw_surface(
                data["new"],
                data["new_faces"],
                data["new_cells"].tolist(),
                view,
                620,
                raw=raw,
            )
            panels.append((f"{version}   /   {title}", frame))
    sheet(
        panels,
        2,
        "下颌侧面到脸颊   /   红框同机位放大",
        "上排只画有生成来源的四边格。下排画出全部导出边，包含收口三角形和格内对角线。",
    ).save(dst.with_suffix(".flank.png"))


def main(old, new, folder):
    stats = json.loads(new.read_text(encoding="utf-8"))
    report = json.loads((folder / "generation_report.json").read_text(encoding="utf-8"))
    plans = report["surface_bands"]["flanks"]
    with (
        np.load(old.with_suffix(".npz")) as before,
        np.load(new.with_suffix(".npz")) as after,
    ):
        result = compare(before, after, plans, stats["matched_runs"]["neutral"])
        plot(before, after, new)
        with new.with_suffix(".flank.json").open("x", encoding="utf-8") as file:
            json.dump(result, file, indent=2, allow_nan=False)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
