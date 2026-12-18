"""Measure the static ear-side crossing under both directions of the profile sweep."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image
from quad_projection import camera
from verify_lower_relief import load


def footprint(a, b, yaw):
    """Compare exactly the same window in both panes, including the support rim."""
    k = int(yaw < 0)
    panel = b.source["surface_crown"]["malar_crossing"]["panels"][k]
    assert panel["side"] * yaw < 0
    active = panel["active"]
    xy = []
    for d in (a, b):
        faces = d.faces[np.isin(d.faces, active).any(1)]
        assert len(faces) == 39 and not d.moves[:, faces].any()
        screen = camera(d.points, (yaw, 0, 1.08, 0, 0), 720)
        xy.append(screen[np.unique(faces), :2])
    x, y = np.floor(np.vstack(xy).min(0)).astype(int)
    u, v = np.ceil(np.vstack(xy).max(0)).astype(int)
    assert 0 < x < u < 720 and 0 < y < v < 720
    return [int(i) for i in (x, y, u, v)]


def check_frame(row, name, yaw, i, pair):
    assert row["name"] == name
    s = row["state"]
    assert not s["body"] and not s["hair"] and s["mode"] == "render"
    assert (s["yaw"], s["pitch"], s["light"], s["zoom"]) == (yaw, 0, 5 * i, 1.08)
    blink = max(0, 1 - abs(i - 36) / 6)
    mouth = 0.5 - 0.5 * np.cos(np.radians(i * 20))
    np.testing.assert_allclose(
        [s["mouth"], s["blink.L"], s["blink.R"]], [mouth, blink, blink], atol=1e-6
    )
    for d, read in zip(pair, row["reads"], strict=True):
        atlas = read["sdf"]
        assert atlas["available"] and atlas["enabled"] and atlas["atlas_bound"]
        assert atlas["render_material_active"] and not atlas["debug"]
        assert (
            atlas["atlas_path"]
            == "res://assets/aster/" + d.folder.name + "/sdf/face_sdf360.png"
        )
        assert abs(read["height"] * 1000 - np.ptp(d.points[:, 2])) < 1e-5
        assert read["morph"] == {
            "MouthOpen": s["mouth"],
            "blink.L": s["blink.L"],
            "blink.R": s["blink.R"],
        }


def sweep(a, b, root):
    receipt = json.loads((root / "frames.json").read_bytes())
    rows = receipt["frames"]
    assert receipt["renderer"] == "forward_plus" and len(rows) == 4 * 72
    results = []
    for j, yaw in enumerate((-90, -70, 70, 90)):
        rect = footprint(a, b, yaw)
        x, y, u, v = rect
        frames = []
        for i in range(72):
            name = f"profile_{yaw}_{i:03d}"
            check_frame(rows[j * 72 + i], name, yaw, i, (a, b))
            with Image.open(root / (name + ".png")) as frame:
                assert frame.size == (1440, 720)
                panes = np.stack(np.hsplit(np.asarray(frame.convert("RGB")), 2))
            roi = panes[:, y:v, x:u].astype(np.int16)
            delta = abs(roi[1] - roi[0]).max(2)
            frames.append(
                {
                    "name": name,
                    "max_delta": int(delta.max()),
                    "mean_delta": float(delta.mean()),
                    "min_red": int(roi[..., 0].min()),
                    "levels": roi.mean((1, 2, 3)).tolist(),
                }
            )
        sweep_range = np.ptp([r["levels"] for r in frames], axis=0)
        # A flat white capture or a window clipped by hair is not evidence.
        assert sweep_range.min() > 12 and min(r["min_red"] for r in frames) > 200
        assert max(r["max_delta"] for r in frames) <= 2
        results.append(
            {"yaw": yaw, "xyxy": rect, "range": sweep_range.tolist(), "frames": frames}
        )
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("before", "after"):
        parser.add_argument(key, nargs=2, type=Path, metavar=("REPORT", "DIR"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    a, b = load(*args.before), load(*args.after)
    receipt = json.loads(args.after[0].read_bytes())
    assert receipt["malar_crossing"]["parent_sha256"] == a.sha256
    report = sweep(a, b, args.folder)
    result = {"sha256": [a.sha256, b.sha256], "views": report}
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(result, f, allow_nan=False, indent=2)
    for row in report:
        print(
            "MALAR_LIGHT",
            row["yaw"],
            max(v["max_delta"] for v in row["frames"]),
            row["range"],
        )


if __name__ == "__main__":
    main()
