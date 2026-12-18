"""Paired Godot sweeps from capture_ribbon.gd --chin-fork, fixed 640px panes."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image


def measure(path, name, box, radii, *, panels=2, start=0):
    x, y, w, h = box
    samples = []
    for frame in range(start, start + 72):
        with Image.open(path / f"{name}{frame:03}.png") as image:
            assert image.size == (1920, 640)
            panes = np.asarray(image)[y : y + h, :, :3].reshape(h, 3, 640, 3)
            samples.append(
                panes[:, :panels, x : x + w].astype(np.float32).mean(axis=-1)
            )
    v = np.stack(samples).transpose(2, 0, 1, 3)
    assert np.min(np.ptp(v.mean(axis=(2, 3)), axis=1)) > 5
    if panels == 3:
        # Compare whole windows, not a per-model mask. A silhouette or
        # the dark viewport background would dominate the second difference.
        assert v.shape == (3, 72, h, w) and v.min() > 65
    results = {}
    for radius in radii:
        k = radius
        center = 2 * v[:, :, k:-k, k:-k]
        horizontal = v[:, :, k:-k, 2 * k :] + v[:, :, k:-k, : -2 * k]
        vertical = v[:, :, 2 * k :, k:-k] + v[:, :, : -2 * k, k:-k]
        d = np.maximum(abs(horizontal - center), abs(vertical - center))
        results[k] = [
            {
                "mean": float(a.mean()),
                "p95_p99_p999_peak": np.percentile(a, [95, 99, 99.9, 100]).tolist(),
                "peak_frame": start + int(a.max(axis=(1, 2)).argmax()),
            }
            for a in d
        ]
    return {"xywh": box, "steps": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("views", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--profile", action="store_true", help="Include reference and cheek windows"
    )
    args = parser.parse_args()
    root, out = args.views, args.out
    panes = 3 if args.profile else 2
    # Include the chin crease. Never crop to the pixels that improved.
    report = {
        "side": measure(root, "sun", (335, 515, 115, 63), (1, 3, 6), panels=panes),
        "underside": measure(
            root, "chin", (110, 199, 287, 254), (1, 6, 12), panels=panes
        ),
    }
    if args.profile:
        report["cheek_side"] = measure(
            root, "sun", (198, 282, 260, 134), (3, 6, 12), panels=3
        )
        report["cheek_45"] = measure(
            root, "sweep", (178, 415, 116, 76), (1, 3, 6), panels=3, start=72
        )
        report["temple"] = measure(
            root, "sweep", (223, 270, 134, 110), (3, 6, 12), panels=3, start=144
        )
        report["upper_temple"] = measure(
            root, "sweep", (251, 150, 125, 115), (3, 6, 12), panels=3, start=144
        )
    out.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    for name, row in report.items():
        for k, pair in row["steps"].items():
            print(
                name,
                k,
                [
                    np.round([a["mean"], *a["p95_p99_p999_peak"]], 3).tolist()
                    for a in pair
                ],
            )
