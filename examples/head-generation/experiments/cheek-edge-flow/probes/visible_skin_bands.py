"""Local, neutral, equal-height comparison. Never write reference coordinates or paths."""

import argparse
import json
from pathlib import Path

import numpy as np
from compare_surface_finish import clearance, measures
from mouth_audit import norm
from quad_flow_audit import reference
from quad_panel_study import components
from surface_bands import surface_network
from verify_lower_relief import load

# abs(x) and height from the bottom of each face, in millimetres.
# Windows deliberately overlap. These are not mutually exclusive anatomy tags.
WINDOWS = {
    "chin": (0, 26, 0, 18),
    "jaw": (26, 55, 18, 42),
    "lip_wing": (20, 36, 28, 55),
    "cheek": (26, 65, 42, 77),
    "lower_orbit": (25, 64, 66, 90),
    "outer_orbit": (48, 69, 77, 116),
    "temple": (52, 80, 118, 158),
    "forehead": (0, 45, 150, 200),
}


def visible(points, faces):
    """Resolve the nearest outward-facing intersection down each frontal pixel ray."""
    a, b, c = np.moveaxis(points[faces], 1, 0)
    d, e = b - a, c - a
    area = d[:, 0] * e[:, 2] - d[:, 2] * e[:, 0]
    front = area > 1e-8
    a, d, e, area = [g[front] for g in (a, d, e, area)]

    def query(p):
        x = p[:, None, 0] - a[:, 0]
        z = p[:, None, 2] - a[:, 2]
        u = (x * e[:, 2] - z * e[:, 0]) / area
        w = (z * d[:, 0] - x * d[:, 2]) / area
        inside = (u >= -1e-8) & (w >= -1e-8) & (u + w <= 1.00000001)
        y = np.where(inside, a[:, 1] + u * d[:, 1] + w * e[:, 1], np.inf).min(1)
        return abs(p[:, 1] - y) < 1e-4

    return np.concatenate(
        [query(points[i : i + 128]) for i in range(0, len(points), 128)]
    )


def window(points, bounds):
    left, right, low, high = bounds
    x, z = abs(points[:, 0]), points[:, 2]
    return (x >= left) & (x < right) & (z >= low) & (z < high)


def fixed_turn(points, paths, span):
    """Use only visible opposite edges. Do not extrapolate across a pole or an opening."""
    link = {(a, b): c for i, b, j in paths for a, c in ((i, j), (j, i))}

    def walk(i, j):
        remaining = span
        seen = {i}
        while j is not None and j not in seen:
            v = points[j] - points[i]
            length = np.linalg.norm(v)
            if length >= remaining:
                return points[i] + v * (remaining / length)
            remaining -= length
            seen.add(j)
            i, j = j, link.get((i, j))
        return None

    result = np.full(len(paths), np.nan)
    for k, (a, b, c) in enumerate(paths):
        x, y = walk(b, a), walk(b, c)
        if x is not None and y is not None:
            u, v = points[b] - x, y - points[b]
            result[k] = np.degrees(np.arctan2(np.linalg.norm(np.cross(u, v)), u @ v))
    return result


def distribution(section):
    x = section[np.isfinite(section)]
    if not len(x):
        return {"count": 0}
    return {
        "count": len(x),
        "median_p90_peak": np.percentile(x, [50, 90, 100]).tolist(),
    }


def report(p, faces, cells):
    exposed = visible(p, faces)
    # Both meshes use the same topological definition. No author-only masks.
    paths = np.array(surface_network(cells)[0])
    paths = paths[exposed[paths].all(1)]
    g = cells[exposed[cells].all(1)]
    turn, pitch = measures(p, paths)
    lengths = norm(p[g] - p[np.roll(g, 1, 1)])
    aspect = lengths.max(1) / lengths.min(1)
    sine = clearance(p, g).min(1)
    physical = {str(d): fixed_turn(p, paths, d) for d in (4, 6, 8)}
    zones = {}
    for key, bounds in WINDOWS.items():
        sel = window(p[paths[:, 1]], bounds)
        grid = window(p[g].mean(1), bounds)
        if not grid.any() or not sel.any():
            raise ValueError(f"Missing visible samples in {key}")
        zones[key] = {
            "turn_deg": distribution(turn[sel]),
            "fixed_mm_deg": {k: distribution(v[sel]) for k, v in physical.items()},
            "pitch_ratio": distribution(pitch[sel]),
            "aspect": distribution(aspect[grid]),
            "corner_sine_min_p10": np.percentile(sine[grid], [0, 10]).tolist(),
            "edge_mm": distribution(lengths[grid].ravel()),
        }
    return {
        "triangles": len(faces),
        "cells": len(cells),
        "exposed_cells": len(g),
        "windows": zones,
    }


def benchmark(src):
    (p, f, _, _, _), stable, details = reference(src)
    x, inv = np.unique(p, axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    ff = inv[f]
    main = ff[max(components(ff), key=len)]
    cells = inv[np.asarray(stable)]
    cells = cells[np.isin(cells, np.unique(main)).all(1)]
    stats = report(x, main, cells)
    stats["stable_all_components"] = details["stable"]
    return stats


def candidate(d):
    faces = d.faces[np.isin(d.tags, (1, 2))]
    points = d.points.copy()
    skin = np.unique(faces)
    points[:, 2] -= points[skin, 2].min()
    if abs(points[skin, 2].max() - 233.4781885) > 0.001:
        raise ValueError("Unexpected skin height")
    return dict(sha256=d.sha256, **report(points, faces, d.cells))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference_capture", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--head",
        type=Path,
        nargs=2,
        action="append",
        required=True,
        metavar=("REPORT", "DIR"),
    )
    args = parser.parse_args()
    results = {
        "height_mm": 233.4781885,
        "windows_xz_mm": WINDOWS,
        "reference": benchmark(args.reference_capture),
        "candidates": [candidate(load(*pair)) for pair in args.head],
    }
    with args.output.open("x", encoding="utf-8") as fp:
        json.dump(results, fp, indent=2, allow_nan=False)
    print(
        "VISIBLE_SKIN",
        results["reference"]["stable_all_components"],
        [v["sha256"] for v in results["candidates"]],
    )


if __name__ == "__main__":
    main()
