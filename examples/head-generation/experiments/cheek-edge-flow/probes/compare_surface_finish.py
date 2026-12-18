"""Compare two verified exports of the same cage. Inputs: BEFORE.json AFTER.json."""

import json
import sys
from pathlib import Path

import numpy as np

from quad_projection import camera, draw_surface, sheet


def clearance(points, cells):
    """Signed corner sine projected onto the whole cell's area normal."""
    p = points[cells]
    outgoing = np.roll(p, -1, axis=1) - p
    incoming = np.roll(outgoing, 1, axis=1)
    normals = np.cross(incoming, outgoing)
    mean = normals.mean(axis=1, keepdims=True)
    mean /= np.linalg.norm(mean, axis=-1, keepdims=True)
    return (normals * mean).sum(-1) / (
        np.linalg.norm(incoming, axis=-1) * np.linalg.norm(outgoing, axis=-1)
    )


def measures(points, stations):
    x, y = np.diff(points[stations], axis=1).transpose(1, 0, 2)
    turn = np.degrees(
        np.arctan2(np.linalg.norm(np.cross(x, y), axis=1), (x * y).sum(1))
    )
    ratio = np.linalg.norm(x, axis=1) / np.linalg.norm(y, axis=1)
    return turn, np.maximum(ratio, 1 / ratio)


def compare(old, new, runs):
    for key in ("new_faces", "new_cells", "stations"):
        np.testing.assert_array_equal(old[key], new[key])
    cells, stations = new["new_cells"], new["stations"]
    lookup = {tuple(row): i for i, row in enumerate(stations)}
    indices = [[lookup[tuple(s)] for s in run["stations"]] for run in runs]
    poses = [(data["new"], data["new_open"] - data["new"]) for data in (old, new)]
    np.testing.assert_allclose(poses[0][1], poses[1][1], atol=0.00012, rtol=0)
    samples = []
    for t in np.linspace(0, 1, 17):
        peaks, turns, margins, ratios = [], [], [], []
        for neutral, motion in poses:
            p = neutral + t * motion
            turn, ratio = measures(p, stations)
            turns.append(turn)
            peaks.append(np.array([turn[ix].max() for ix in indices]))
            margins.append(float(clearance(p, cells).min()))
            ratios.append(float(ratio.max()))
        samples.append(
            {
                "open": float(t),
                "max_station_increase": float(max(turns[1] - turns[0])),
                "max_run_increase": float(max(peaks[1] - peaks[0])),
                "min_clearance": margins,
                "max_spacing_ratio": ratios,
            }
        )
    distance = np.linalg.norm(new["new"] - old["new"], axis=1)
    return {
        "stations": len(stations),
        "runs": len(indices),
        "max_mm": float(distance.max()),
        "samples": samples,
    }


def plot(old, new, path):
    panels = []
    cells, stations = old["new_cells"], old["stations"]
    before = old["new"]
    # Select once from the previous export, never independently per panel.
    cell, corner = np.unravel_index(clearance(before, cells).argmin(), cells.shape)
    quad = cells[cell]
    pin = quad[corner]
    direction = -np.sign(before[pin, 0])
    x, _, z = before[stations[:, 1]].T
    underside = (z < 1540) & (x < 0)
    chin = np.where(underside, measures(before, stations)[1], -np.inf).argmax()
    mouth = measures(old["new_open"], stations)[1].argmax()
    for title, key, rail, center, yaw, pitch, scale, index in [
        (
            "嘴角 · 角点余量",
            "new",
            [*quad, quad[0]],
            pin,
            15 * direction,
            0,
            0.045,
            None,
        ),
        (
            "全开 · 边长比",
            "new_open",
            stations[mouth],
            stations[mouth, 1],
            -20 * np.sign(x[mouth]),
            0,
            0.13,
            mouth,
        ),
        (
            "底面 · 边长比",
            "new",
            stations[chin],
            stations[chin, 1],
            30,
            -65,
            0.17,
            chin,
        ),
    ]:
        u, v, _ = camera(old[key], (yaw, pitch, 1, 0, 0), 1)[center]
        view = (yaw, pitch, scale, u - 0.5, 0.5 - v)
        for label, data in [("前", old), ("后", new)]:
            p = data[key]
            value = (
                f"{clearance(p, cells)[cell, corner]:.3f}"
                if index is None
                else f"{measures(p, stations)[1][index]:.3f} 倍"
            )
            frame = draw_surface(
                p, data["new_faces"], cells.tolist(), view, 540, [rail], (), [center]
            )
            panels.append((f"{title}   /   {label}    {value}", frame))
    sheet(
        panels,
        2,
        "四边面带精修   /   同一格与同一站",
        "上：角点余量越接近零越易压平。中、下：红线两边的三维长短比，越接近 1 越均匀。",
    ).save(path.with_suffix(".finish.png"))


def main(a, b):
    runs = json.loads(b.read_text(encoding="utf-8"))["matched_runs"]["neutral"]
    with np.load(a.with_suffix(".npz")) as old, np.load(b.with_suffix(".npz")) as new:
        result = compare(old, new, runs)
        with b.with_suffix(".finish.json").open("x", encoding="utf-8") as file:
            json.dump(result, file, indent=2, allow_nan=False)
        samples = result["samples"]
        print(result["max_mm"], samples[0], samples[-1])
        for key in ("max_station_increase", "max_run_increase"):
            peak = max(row[key] for row in samples)
            print(key, peak)
            assert peak <= 1
        assert min(row["min_clearance"][1] for row in samples) > min(
            row["min_clearance"][0] for row in samples
        )
        plot(old, new, b)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
