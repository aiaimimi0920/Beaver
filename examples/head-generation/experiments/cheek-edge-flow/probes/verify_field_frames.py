"""Visible-pixel regression for the current green-iris diagnostic, not a generic style test."""

import json
import sys
from itertools import pairwise
from pathlib import Path

import numpy as np
from PIL import Image


def measure(path):
    with Image.open(path) as image:
        if image.size != (1440, 720):
            raise ValueError(f"Unexpected framing in {path}")
        pixels = np.asarray(image.convert("RGB"), dtype=int)[:, 720:]
    r, g, b = pixels[300:480].transpose(2, 0, 1)
    iris = (g - r > 12) & (g >= b) & (g > 30)
    r, g, b = pixels[500:680].transpose(2, 0, 1)
    oral = (r > 40) & (r > g + 32) & (b < 108) & (r < 200)
    return {
        "iris_px": int(iris.sum()),
        "halves": [int(side.sum()) for side in np.hsplit(iris, 2)],
        "oral_px": int(oral.sum()),
    }


def main(root, output):
    receipt = json.loads((root / "frames.json").read_text(encoding="utf-8"))
    frames = {f["name"]: f for f in receipt["frames"]}
    assert len(frames) == len(receipt["frames"]) == 295
    assert receipt["renderer"] == "forward_plus"
    for name, row in frames.items():
        assert (root / (name + ".png")).is_file()
        assert len(row["reads"]) == 2 and all(
            r["sdf"]["atlas_bound"] for r in row["reads"]
        )
    views = {}
    for angle in range(-90, 91, 10):
        shots = {}
        for tag in ("neutral", "blink", "talk"):
            name = f"{tag}_{angle}"
            assert frames[name]["state"]["yaw"] == angle
            shots[tag] = measure(root / (name + ".png"))
        assert shots["neutral"]["iris_px"] > 0
        assert shots["blink"]["iris_px"] == 0
        if abs(angle) <= 60:
            assert shots["neutral"]["oral_px"] < shots["talk"]["oral_px"]
        views[angle] = shots
    poses = {}
    for angle in (-45, 0, 45):
        row = [measure(root / f"view_{angle}_0_{i:02d}.png") for i in range(16)]
        assert all(a["oral_px"] < b["oral_px"] for a, b in pairwise(row[:5]))
        assert row[13]["iris_px"] == 0 and row[13]["oral_px"] > 0
        if angle == 0:
            for j in (0, 1):
                series = [row[0], *row[5 + 4 * j : 9 + 4 * j]]
                assert all(a["halves"][j] > b["halves"][j] for a, b in pairwise(series))
                assert series[-1]["halves"][j] == 0
                assert len({q["halves"][1 - j] for q in series}) == 1
        poses[angle] = row
    output.write_text(
        json.dumps({"angles": views, "poses": poses}, indent=2), encoding="utf-8"
    )
    print("Visible markers", len(views), [q["oral_px"] for q in poses[0][:5]])


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
