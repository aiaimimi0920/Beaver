"""Audit the new and previous lobes in matched 1900 × 1080 Godot captures."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from check_ear_views import STEPS, corner_peaks, measure, rim_ink
from PIL import Image
from taper_sheet import PANE, SIDES, paired_views, sources


def capture(path, side):
    with Image.open(path) as image:
        if image.size != (1900, 1080):
            raise ValueError(f"Expected a full-size ear capture: {path.name}")
        rgb = np.asarray(image.convert("RGB"))
    # Flip only the measurement direction, not the saved screenshot. Start
    # each row in the background and move inwards to the actual profile.
    pair = [rgb[:, x : x + PANE] for x in (17, 950)]
    return [p[:, ::-1] if side == "right" else p for p in pair]


def profile(rgb):
    # The same public preset, neutral face height and camera in every pane.
    # Stay above the jaw corner and below the middle helix. Do not locate
    # the crop from the candidates' moving silhouettes.
    # The unlit clay floor in review_surface.gdshader is 0.128 linear
    # blue (about 100 sRGB), above the background (at most 83). A red
    # cutoff would count the shading on the far lip as empty space.
    strip = rgb[310:796, :, 2]
    edge = (strip > 91).argmax(1)
    if edge.min() < 65 or edge.max() > 610:
        raise ValueError("Missing or clipped lower pinna")
    return edge


def bends(x):
    result = []
    for k in STEPS:
        slope = np.degrees(np.arctan2(x[k:] - x[:-k], k))
        result.append(float(abs(slope[k:] - slope[:-k]).max()))
    return result


def compare_profiles(new, old, guide):
    expected = profile(guide)
    result = {"reference_turns_deg": bends(expected)}
    for key, rgb in (("old", old), ("new", new)):
        edge = profile(rgb)
        difference = abs(edge - expected)
        result[key] = {
            "mean_px": float(difference.mean()),
            "peak_px": int(difference.max()),
            "turns_deg": bends(edge),
        }
    for key in ("mean_px", "peak_px"):
        if result["new"][key] >= result["old"][key]:
            raise ValueError(f"Lower pinna silhouette did not improve: {result}")
    # Subpixel rasterization is not a continuous-geometry measurement.
    # A new notch must fail even when the average width has improved.
    if max(result["new"]["turns_deg"]) > max(result["old"]["turns_deg"]) + 3:
        raise ValueError(f"New sharp shoulder in the lobe: {result}")
    return result


def examine(shots):
    pairs = paired_views(shots)
    front, back, ink = [], [], []
    for side in SIDES:
        main, ref = [shots / (key + ".png") for key in sources(side, "taper_clay")]
        new, old = capture(main, side)
        _, silver = capture(ref, side)
        row = compare_profiles(new, old, silver)
        row.update(
            side=side,
            files=[p.name for p in (main, ref)],
            sha256=[hashlib.sha256(p.read_bytes()).hexdigest() for p in (main, ref)],
        )
        upper = shots / f"caps_{side}_upper_clay.png"
        a, b = [v[208:928, 106:826] for v in capture(upper, side)]
        if a.std() < 12 or not np.array_equal(a, b):
            raise ValueError(f"Upper ear changed: {side}")
        front.append(row)

        # The two original rear-heel views may be exactly equal this time.
        # Keep the older vault-to-cap improvement audit independent.
        for suffix in ("", "_npr"):
            stem = "ear_return_left" if side == "left" else "ear_return"
            record = measure(
                shots / f"{stem}{suffix}.png", side, 428, 770, corner_peaks
            )
            assert np.all(np.array(record["new"]) <= record["old"]), record
            back.append(record)
        for yaw in (118, 123, 127):
            name = f"ear_back_{side}_{yaw}_npr.png"
            if side == "left" and yaw == 123:
                name = "ear_back_npr.png"
            record = measure(shots / name, side, 340, 823, rim_ink)
            assert record["old"] == record["new"] == 0, record
            ink.append({"yaw": yaw, **record})
    return {
        "paired_views": pairs,
        "profile_rows": [310, 796],
        "pixel_chords": STEPS,
        "lower_profile": front,
        "peak_turn_135_deg": back,
        "rear_band_dark_pixels": ink,
    }


if __name__ == "__main__":
    folder, output = map(Path, sys.argv[1:])
    proof = examine(folder)
    with output.open("x", encoding="utf-8") as fp:
        json.dump(proof, fp, indent=2, allow_nan=False)
    print("TAPER_VIEWS_VERIFIED", len(proof["paired_views"]), proof["lower_profile"])
