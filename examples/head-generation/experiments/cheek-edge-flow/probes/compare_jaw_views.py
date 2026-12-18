"""Neutral, equal-height silhouette survey. Keep only aggregate reference statistics."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

import numpy as np
from jaw_contours import GRID, connections, projected, turns
from ribbon_glb import primitive
from verify_lower_relief import load

PITCH = tuple(range(-12, 13, 2))
YAW = tuple(range(-24, 25, 2))
SPANS = (2, 3, 4, 6)


def aligned(points, target):
    """Match scale and chin depth, not the shape or the location of each defect."""
    height = np.ptp(points[:, 2])
    if not height > 0 or not np.isfinite(points).all():
        raise ValueError("Invalid reference height")
    result = points * (np.ptp(target[:, 2]) / height)
    for p in (result, target):
        tip = np.unique(p[p[:, 2] == p[:, 2].min()], axis=0)
        if len(tip) != 1 or abs(tip[0, 0]) > 0.001:
            raise ValueError("Expected one central chin tip")
    result[:, 1] += target[target[:, 2].argmin(), 1] - result[result[:, 2].argmin(), 1]
    return result


def distribution(a):
    loss = np.maximum(0.0, -a)
    return {
        "rms_deg": float(np.sqrt(np.mean(loss**2))),
        "median_p90_p98_worst_deg": np.percentile(loss, [50, 90, 98, 100]).tolist(),
        "over_one_degree": int((loss > 1).sum()),
    }


def dense(points, edges):
    """Local yaw mirrors with the bank; a positive loss means an inward notch."""
    output = {}
    for side in (-1, 1):
        values = []
        for pitch in PITCH:
            for yaw in YAW:
                line = projected(points, edges, side, pitch, yaw)
                values.append([turns(line, span)[1].min() for span in SPANS])
        output[side] = {
            span: distribution(column)
            for span, column in zip(SPANS, np.asarray(values).T, strict=True)
        }
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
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
    if args.output.exists():
        raise FileExistsError(args.output)
    models = [load(*t) for t in args.head]
    first = models[0].points
    ref, tri = primitive(args.reference)[:2]
    base = dense(aligned(ref, first), connections(tri))
    results = {
        "reference_sha256": sha256(args.reference.read_bytes()).hexdigest(),
        "height_mm": float(np.ptp(first[:, 2])),
        "pitch": PITCH,
        "local_yaw": YAW,
        "samples_per_side": len(PITCH) * len(YAW),
        "half_chords_mm": SPANS,
        "x_max_mm": float(GRID[-1]),
        "step_mm": float(GRID[1]),
        "reference_neutral": base,
        "candidates": [],
    }
    print("REFERENCE", [base[s][3] for s in (-1, 1)])
    for d in models:
        # All candidates share the very same fixed pivot and scale. Do not
        # register the chin again per pose: that would change the sampled span.
        np.testing.assert_array_equal(
            first[first[:, 2].argmin()], d.points[d.points[:, 2].argmin()]
        )
        if np.ptp(first[:, 2]) != np.ptp(d.points[:, 2]):
            raise ValueError("Inconsistent candidate heights")
        edges = connections(d.faces)
        history = {}
        for pose in (0, 0.5, 1):
            history[pose] = dense(d.points + pose * d.moves[0], edges)
            print("JAW_VIEWS", d.sha256, pose, [history[pose][s][3] for s in (-1, 1)])
        results["candidates"].append({"sha256": d.sha256, "speech": history})
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(results, file, indent=2, allow_nan=False)


if __name__ == "__main__":
    main()
