"""Audit unmodified 1900x1080 --verify-review captures, latest left, vault right."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

STEPS = (16, 24, 32)


def silhouette(red, threshold):
    """Row zero is the first sampled row; columns start at the background."""
    edge = (red > threshold).argmax(axis=1)
    if edge.min() <= 200 or edge.max() >= 650:
        raise ValueError("Missing or clipped ear in the review pane")
    return edge


def corner_peaks(red):
    # Test every vertical starting phase, including a tip between two
    # coarse samples. These are pixel chords, not the physical GLB chords.
    x = silhouette(red, 80)
    result = []
    for n in STEPS:
        slopes = np.degrees(np.arctan2(x[n:] - x[:-n], n))
        result.append(float(abs(slopes[n:] - slopes[:-n]).max()))
    return result


def rim_ink(red):
    edge = silhouette(red, 170)
    band = red[np.arange(len(edge))[:, None], edge[:, None] + np.arange(3, 25)]
    if np.median(band) <= 230:
        raise ValueError("Expected an illuminated reverse patch")
    return int((band < 220).sum())


def measure(path, side, start, stop, inspect):
    with Image.open(path) as image:
        if image.size != (1900, 1080):
            raise ValueError("Expected a full-size review capture")
        red = np.asarray(image.convert("RGB"))[start:stop, :, 0]
    values = []
    for left in (17, 950):
        pane = red[:, left : left + 933]
        values.append(inspect(pane if side == "left" else pane[:, ::-1]))
    return {
        "file": path.name,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "side": side,
        "new": values[0],
        "old": values[1],
    }


def examine(shots):
    bends, ink = [], []
    for side in ("left", "right"):
        for suffix in ("", "_npr"):
            stem = "ear_return_left" if side == "left" else "ear_return"
            file = shots / f"{stem}{suffix}.png"
            row = measure(file, side, 428, 770, corner_peaks)
            assert np.all(np.array(row["new"]) < row["old"]), row
            bends.append(row)
        for yaw in (118, 123, 127):
            name = f"ear_back_{side}_{yaw}_npr.png"
            if (side, yaw) == ("left", 123):
                name = "ear_back_npr.png"
            row = measure(shots / name, side, 340, 823, rim_ink)
            assert row["old"] == row["new"] == 0, row
            ink.append({"yaw": yaw, **row})
    return {
        "pixel_chords": STEPS,
        "peak_turn_135_deg": bends,
        "rear_band_dark_pixels": ink,
    }


if __name__ == "__main__":
    folder, output = map(Path, sys.argv[1:])
    proof = examine(folder)
    with output.open("x", encoding="utf-8") as fp:
        json.dump(proof, fp, indent=2, allow_nan=False)
    print(
        "EAR_VIEWS_VERIFIED",
        len(proof["peak_turn_135_deg"]),
        len(proof["rear_band_dark_pixels"]),
    )
