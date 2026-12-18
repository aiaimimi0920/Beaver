"""Verify the lobe outline in both directions of the real NPR profile sweep."""

import argparse
import json
import sys
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt, map_coordinates

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pinna_audit import ear_attachment, ear_mask
from pinna_occlusion import sweep_ink
from quad_projection import camera
from ribbon_glb import primitive
from stage_review.prepare import comparison_audit, digest, read_export
from verify_malar_light import check_frame


def model(root, tag):
    # Bind the chart to the GLB and the bake, not just the tag in frames.json.
    file, folder, _, faces, _, points, _ = read_export(root, tag)
    with np.load(root / (tag + "-crown.npz")) as snapshot:
        tags = snapshot["new_regions"]
    assert tags.shape == (len(faces),)
    return SimpleNamespace(
        folder=folder,
        points=points,
        faces=faces,
        tags=tags,
        sha=digest(file),
        file=file,
    )


def seam_colors(image, faces, uv, chain):
    """Compare corresponding samples in two islands, not unrelated corner UVs."""
    pairs = []
    for i, j in pairwise(chain):
        rows = np.flatnonzero((faces == i).any(1) & (faces == j).any(1))
        if len(rows) != 2:
            raise ValueError("Missing second face on an ear texture seam")
        # A weld endpoint also has a third UV on the rear sheet. Read the
        # two actual incident faces for this edge instead of averaging it in.
        pair = faces[rows]
        ends = np.stack([(pair == v).argmax(1) for v in (i, j)], axis=1)
        pairs.append(uv[rows[:, None], ends])
    start, stop = np.moveaxis(pairs, 2, 0)
    samples = (
        start[:, :, None] + np.linspace(0, 1, 65)[:, None] * (stop - start)[:, :, None]
    )
    # Match the vertical flip in face_base.gdshader. This is a raw base-map
    # continuity check in 8-bit RGB, distinct from a shaded frame comparison.
    xy = samples * (1, -1) + (0, 1)
    ij = xy[..., ::-1] * image.shape[:2] - 0.5
    if not ((ij >= 0) & (ij <= np.array(image.shape[:2]) - 1)).all():
        raise ValueError("Unpadded ear seam UV")
    rgb = np.stack(
        [
            map_coordinates(c, np.moveaxis(ij, -1, 0), order=1, output=float)
            for c in image.transpose(2, 0, 1)
        ]
    )
    return np.abs(rgb[:, :, 0] - rgb[:, :, 1])


def palette(root, data):
    atlas = data.file.parent / "face_base.png"
    assert digest(atlas) == digest(root / "npr" / data.folder / atlas.name)
    with Image.open(atlas) as texture:
        image = np.asarray(texture.convert("RGB"))
    _, indices, _, _, maps = primitive(data.file)
    uv = maps[0][indices]
    report = json.loads((data.file.parent / "generation_report.json").read_bytes())
    pinna = report["surface_crown"].get("pinna")
    results = []
    for index, side in enumerate((-1, 1)):
        chain, heel = ear_attachment(data.faces, data.tags, side)
        diff = seam_colors(image, data.faces, uv, chain)
        row = {
            "side": 2 * index - 1,
            "mean_rgb": float(diff.mean()),
            "peak_channel": float(diff.max()),
            "upper_peak_channel": float(diff[:, 8:].max()),
        }
        if pinna:
            panel = pinna["panels"][index]
            np.testing.assert_array_equal(chain, panel["root"])
            rim = seam_colors(image, data.faces, uv, panel["rim"][3])
            row["return_peak_channel"] = float(rim.max())
            if len(heel):
                np.testing.assert_array_equal(heel, panel["return"]["heel"])
                rear = seam_colors(image, data.faces, uv, heel)
                row["heel_mean_rgb"] = float(rear.mean())
                row["heel_peak_channel"] = float(rear.max())
                assert rear.max() <= 8 and rear.mean() < 3.6, row
        results.append(row)
    return {"base_sha256": digest(atlas), "sides": results}


def footprint(pair, yaw):
    xy = []
    for data in pair:
        ear = data.faces[ear_mask(data.tags, -1 if yaw > 0 else 1)]
        screen = camera(data.points, (yaw, 0, 1.08, 0, 0), 720)
        xy.append(screen[np.unique(ear), :2])
    # One common window in the actual capture cameras. Include the cheek
    # immediately in front of the root and a guard band for the distance test.
    x, y = np.floor(np.vstack(xy).min(0)).astype(int) - 12
    u, v = np.ceil(np.vstack(xy).max(0)).astype(int) + 12
    assert 3 <= x < u <= 717 and 3 <= y < v <= 717
    return [int(i) for i in (x, y, u, v)]


def interior(image, rect, marks=None):
    """Keep inner ink; exclude the three-pixel band next to the background."""
    x, y, u, v = rect
    roi = image[y - 3 : v + 3, x - 3 : u + 3]
    covered = (roi != image[0, 0]).any(-1)
    mask = distance_transform_edt(covered)[3:-3, 3:-3] > 3
    if covered.all() or not mask.any():
        raise ValueError("Missing lobe silhouette in the profile window")
    patch = image[y:v, x:u, 0]
    if marks is not None:
        rows, cols = np.nonzero(mask & (patch < 150))
        marks.append(np.column_stack((cols + x, rows + y)) + 0.5)
    red = patch[mask]
    return int((red < 150).sum()), int(red.min()), float(red.mean())


def check_sweep(yaw, values, same_chart):
    dark = values[:, :, 0].astype(int)
    span = np.ptp(values[:, :, 2], axis=0)
    # The first rolled chart removed a dark line. When comparing two
    # rolled ears neither pane may contain that line at any light angle.
    assert span.min() > 5, (yaw, span)
    if same_chart:
        assert not dark[:, 0].any(), (yaw, dark.max(0))
    else:
        assert dark[:, 0].min() > 0, (yaw, dark.min(0))
    assert not dark[:, 1].any(), (yaw, int(dark[:, 1].argmax()), dark.max(0))
    return dark, span


def sweep(pair, frames, same_chart):
    receipt = json.loads((frames / "frames.json").read_bytes())
    assert receipt["renderer"] == "forward_plus" and len(receipt["frames"]) == 288
    views = []
    for j, yaw in enumerate((-90, -70, 70, 90)):
        rect = footprint(pair, yaw)
        readings = []
        marks = [[], []]
        for i in range(72):
            name = f"profile_{yaw}_{i:03d}"
            check_frame(receipt["frames"][72 * j + i], name, yaw, i, pair)
            with Image.open(frames / (name + ".png")) as image:
                assert image.size == (1440, 720)
                panes = np.hsplit(np.asarray(image.convert("RGB")), 2)
            readings.append(
                [interior(pane, rect, marks[k]) for k, pane in enumerate(panes)]
            )
        values = np.asarray(readings)
        # A true occlusion is now inside the overall head silhouette. Keep
        # the raw readings as well as a geometry proof for every classified
        # pixel. Older attachments have no cheek strip and no exemption.
        contours = [sweep_ink(data, yaw, marks[k]) for k, data in enumerate(pair)]
        dark = values[:, :, 0].astype(int)
        inside = values.copy()
        inside[:, :, 0] -= [entry["count"] for entry in contours]
        unexplained, span = check_sweep(yaw, inside, same_chart)
        views.append(
            {
                "yaw": yaw,
                "xyxy": rect,
                "count": len(readings),
                "dark_px_min": dark.min(0).tolist(),
                "dark_px_max": dark.max(0).tolist(),
                "dark_px_sum": dark.sum(0).tolist(),
                "occlusion_ink": contours,
                "unexplained_px_max": unexplained.max(0).tolist(),
                "min_red": values[:, :, 1].min(0).astype(int).tolist(),
                "light_span": span.tolist(),
            }
        )
    return views


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("tags", nargs=2, metavar="BANDS")
    parser.add_argument("frames", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not all(t.startswith("bands") and t[5:].isdecimal() for t in args.tags):
        parser.error("Use two bandsNNN tags, prior first")
    pair = [model(args.root, t) for t in args.tags]
    hashes = [d.sha for d in pair]
    report = json.loads((args.root / (args.tags[1] + "-crown.json")).read_bytes())
    audit = comparison_audit(report, hashes)
    assert audit["ribbon_review"]["focus"] == "pinna"
    old, new = (palette(args.root, item) for item in pair)
    assert old["base_sha256"] == new["base_sha256"]
    same_chart = "seat" in report["ribbon_review"]
    for a, b in zip(old["sides"], new["sides"], strict=True):
        assert ("return_peak_channel" in a) == same_chart
        assert b["peak_channel"] <= a["peak_channel"]
        if same_chart:
            assert max(a["mean_rgb"], b["mean_rgb"]) < 2.5 and a["peak_channel"] <= 8
        else:
            assert b["mean_rgb"] < a["mean_rgb"]
        assert b["upper_peak_channel"] <= 4 and b["return_peak_channel"] <= 5, b
    views = sweep(pair, args.frames, same_chart)
    result = {
        "sha256": hashes,
        "atlas_seams": [old, new],
        "frames_sha256": digest(args.frames / "frames.json"),
        "views": views,
    }
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, allow_nan=False, indent=2)
    for row in views:
        print(
            "PINNA_LIGHT",
            row["yaw"],
            row["dark_px_max"],
            row["unexplained_px_max"],
            row["min_red"],
        )


if __name__ == "__main__":
    main()
