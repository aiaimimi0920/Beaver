"""Audit the rear reveal, earless contour and pinna in actual Godot screenshots."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from check_ear_views import corner_peaks, measure, rim_ink, silhouette
from check_taper_views import capture, compare_profiles
from contour_sheet import PANE, SIDES, paired_views, sources

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pinna_occlusion import rear_ink
from verify_pinna_light import model


def trio(shots, side, key):
    # The candidate is checked against the entire second capture in paired_views.
    first, second = [shots / (stem + ".png") for stem in sources(side, key)]
    return *capture(first, side), capture(second, side)[1]


def edge(pane, rows):
    # Clay always has blue >91, background <91. Not applicable to materials.
    first = (pane[rows, :, 2] > 91).argmax(1)
    if first.min() < 45 or first.max() > 610:
        raise ValueError("Missing or clipped silhouette")
    return first


def distances(new, old, guide):
    result = {}
    for key, path in (("new", new), ("old", old)):
        error = abs(path - guide)
        result[key] = {"mean_px": float(error.mean()), "peak_px": int(error.max())}
    if not all(result["new"][k] < result["old"][k] for k in result["old"]):
        raise ValueError(f"No improvement in contour and peak: {result}")
    return result


def hidden(face, skin):
    rows, cols = np.nonzero((face[149:984] != skin[149:984]).any(2))
    if (
        len(rows) < 10000
        or rows.min() + 149 < 530
        or rows.max() + 149 > 750
        or ((cols > 240) & (cols < PANE - 241)).any()
        or min((cols < 240).sum(), (cols >= PANE - 240).sum()) < 5000
    ):
        raise ValueError("Ear switch changed the face or missed an ear")
    return len(rows)


def frontal(shots, side):
    a = trio(shots, side, "face")
    b = trio(shots, side, "face_skin")
    changed = [hidden(x, y) for x, y in zip(a, b, strict=True)]
    rows = slice(476, 805)
    result = distances(*(edge(img, rows) for img in b))
    if result["new"]["peak_px"] > 4:
        raise ValueError("Earless cheek does not follow the frontal guide")
    # Upper rim, not the attachment. The cheek below it has moved.
    for panes, band in (
        (a, slice(541, 620)),
        (trio(shots, side, "profile_clay"), slice(255, 450)),
    ):
        np.testing.assert_array_equal(edge(panes[0], band), edge(panes[1], band))
    return {"ear_switch_px": changed, "cheek_rows": [rows.start, rows.stop], **result}


def reveal_width(face, skin):
    # Common image rows, not a crop relative to each ear's new lowest point.
    rows = slice(679, 732)
    delta = (face[rows] != skin[rows]).any(2)
    if not delta.any(1).all():
        raise ValueError("Missing lobe in the rear view")
    # Positive if the cheek reaches farther out than the visible lobe.
    return delta.argmax(1) - edge(skin, rows)


def rear(shots, side):
    full, skin = (trio(shots, side, key) for key in ("rear", "rear_skin"))
    widths = [reveal_width(*pair) for pair in zip(full, skin, strict=True)]
    report = distances(*widths)
    if not (
        widths[0].min() > 0
        and np.diff(widths[0]).min() >= -1
        and report["new"]["peak_px"] <= 4
    ):
        raise ValueError("The cheek is not gradually revealed behind the lobe")
    ends = [[int(w[0]), int(w[-1])] for w in widths]
    return {"rows": [679, 732], "ends_new_old_guide_px": ends, **report}


def rear_band(shots, side, yaw, data):
    name = f"ear_back_{side}_{yaw}_npr.png"
    if side == "left" and yaw == 123:
        name = "ear_back_npr.png"
    path = shots / name
    # Retain exactly the original sampling band and raw counts. The new
    # cheek is behind the ear; test ink against the two real depth sheets.
    row = measure(path, side, 340, 823, rim_ink)
    red = capture(path, side)[0][340:823, :, 0]
    start = silhouette(red, 170)
    ids = start[:, None] + np.arange(3, 25)
    y, i = np.nonzero(red[np.arange(len(start))[:, None], ids] < 220)
    xy = np.column_stack((PANE - ids[y, i] - 0.5, y + 340.5))
    proof = rear_ink(data, -1 if side == "left" else 1, yaw, xy)
    if row["old"] or row["new"] != proof["count"]:
        raise ValueError(f"Unaccounted ink on rear lobe: {row}")
    return {"yaw": yaw, "occlusion_ink": proof, **row}


def examine(data, shots):
    pairs = paired_views(shots)
    names = {f"{stem}.png" for row in pairs for stem in row["sources"]}
    results = []
    for side in SIDES:
        whole = trio(shots, side, "return")
        rear_file = shots / (sources(side, "return")[0] + ".png")
        results.append(
            {
                "side": side,
                "frontal": frontal(shots, side),
                "rear": rear(shots, side),
                "lower_profile": compare_profiles(*trio(shots, side, "taper_clay")),
                "return_135": distances(
                    *(edge(pane, slice(428, 770)) for pane in whole)
                ),
                "peak_turn_135_deg": measure(rear_file, side, 428, 770, corner_peaks),
                "rear_light": [
                    rear_band(shots, side, yaw, data) for yaw in (118, 123, 127)
                ],
            }
        )
    return {
        "candidate_sha256": data.sha,
        "paired_views": pairs,
        "sha256": {
            n: hashlib.sha256((shots / n).read_bytes()).hexdigest()
            for n in sorted(names)
        },
        "sides": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("shots", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    proof = examine(model(args.root, "bands155"), args.shots)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(proof, file, indent=2, allow_nan=False)
    for row in proof["sides"]:
        print("CONTOUR_VIEWS_VERIFIED", row["side"], row["frontal"], row["rear"])
