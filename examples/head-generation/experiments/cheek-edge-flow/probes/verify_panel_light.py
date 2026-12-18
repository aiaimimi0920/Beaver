"""Compare the fixed 90-degree Godot close sweep, not an arbitrary scene."""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image


def measure(directory):
    rows = []
    for i in range(72):
        with Image.open(directory / f"sun{i:03}.png") as im:
            assert im.size == (1920, 640)
            light = np.asarray(im)[315:444, 640:935, :3].astype(float).mean(axis=-1)
        # 6 px either side of each sample: remove a constant luminance
        # slope, without attenuating alternating transverse bands.
        d = abs(light[12:] + light[:-12] - 2 * light[6:-6])
        y, x = np.indices(d.shape)
        y += 321
        zones = [
            (x >= 145) & (x < 186) & (y >= 342) & (y < 373),
            (x >= 162) & (x < 215) & (y >= 373) & (y < 409),
            (x >= 216) & (x < 273) & (y >= 371) & (y < 428),
        ]
        rows.append(
            [[float(np.mean(d[m])), *np.percentile(d[m], [95, 100])] for m in zones]
        )
    values = np.array(rows)
    assert np.ptp(values, axis=0).min() > 0, "Not a moving light"
    return {
        "mean": values.mean(axis=0).tolist(),
        "max": values.max(axis=0).tolist(),
        "frames": rows,
    }


if __name__ == "__main__":
    old, new, out = map(Path, sys.argv[1:])
    a, b = measure(old), measure(new)
    out.write_text(
        json.dumps(
            {
                "zones": ["lobe", "below", "forward"],
                "columns": ["mean", "p95", "max"],
                "before": a,
                "after": b,
            },
            indent=2,
            allow_nan=False,
        ),
        encoding="utf-8",
    )
    for stat in ("mean", "max"):
        print(stat, a[stat], b[stat])
        assert (np.array(b[stat]) < np.array(a[stat])).all()
