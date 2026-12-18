"""Audit the 30 Hz --motion pass for the selected green-eyed face (NumPy/Pillow)."""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image


def sample(path):
    with Image.open(path) as src:
        assert src.size == (1440, 720)
        frame = np.array(src.convert("RGB"), dtype=np.int16)
    r, g, b = frame[:, 720:].transpose(2, 0, 1)
    iris = (g - r > 12) & (g >= b) & (g > 30)
    oral = (r > 40) & (r > g + 32) & (b < 108) & (r < 200)
    # Include the background as dark, so silhouettes and subpixel coverage
    # cannot count as new interior dark strokes. Test both panes identically.
    red = frame[470:700, :, 0]
    nearby = red
    for axis in (0, 1):
        pads = [(0, 0), (0, 0)]
        pads[axis] = (8, 8)
        padded = np.pad(nearby, pads, mode="edge")
        nearby = np.lib.stride_tricks.sliding_window_view(padded, 17, axis).min(-1)
    visible = np.abs(r - r[0, 0]) > 50
    assert visible.sum() > 90000
    return (
        {
            "iris": [int(h.sum()) for h in np.hsplit(iris, 2)],
            "oral": int(oral.sum()),
            "area": int(visible.sum()),
        },
        red,
        nearby,
        frame,
    )


def audit(root):
    receipt = json.loads((root / "frames.json").read_text(encoding="utf-8"))
    frames = receipt["frames"]
    assert receipt["renderer"] == "forward_plus" and len(frames) == 361
    rows = []
    prior_red = prior_near = previous = first = None
    for i, record in enumerate(frames):
        state = record["state"]
        assert record["name"] == f"move{i:03d}"
        assert not state["body"] and not state["hair"] and state["mode"] == "render"
        assert abs(state["yaw"] + 90 * np.cos(np.radians(i))) < 1e-4
        assert state["light"] == i + 32 and state["zoom"] == 1.18
        a, b = record["reads"]
        assert a["sdf"]["atlas_path"] != b["sdf"]["atlas_path"]
        for read in (a, b):
            assert read["sdf"]["atlas_bound"] and read["sdf"]["render_material_active"]
            assert read["morph"] == {
                "MouthOpen": state["mouth"],
                "blink.L": state["blink.L"],
                "blink.R": state["blink.R"],
            }
        row, red, near, image = sample(root / (record["name"] + ".png"))
        if i == 0:
            first = image
        if i >= 2:
            # One-frame dark marks, with an 8 px allowance for head movement.
            transient = (prior_red < 115) & (prior_near > 195) & (near > 195)
            rows[-1]["isolated_dark_px"] = [
                int(h.sum()) for h in np.hsplit(transient, 2)
            ]
        if i:
            prior_near = previous
        previous = near
        prior_red = red
        rows.append(row)
    assert np.array_equal(first, image)
    for center, halves in [(68, [0]), (112, [1]), (270, [0, 1])]:
        for i in range(center - 2, center + 3):
            assert all((n == 0) == (j in halves) for j, n in enumerate(rows[i]["iris"]))
        for i in [center - 9, center + 9]:
            assert min(rows[i]["iris"]) > 0
    assert min(r["oral"] for r in rows[268:273]) > 1500
    return rows


if __name__ == "__main__":
    root, out = map(Path, sys.argv[1:])
    rows = audit(root)
    out.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    isolated = np.array([r["isolated_dark_px"] for r in rows[1:-1]])
    print(
        "MOTION",
        len(rows),
        "isolated px sums and peaks",
        isolated.sum(0),
        isolated.max(0),
    )
    if isolated[:, 1].any():
        print("Inspect frames", np.flatnonzero(isolated[:, 1]) + 1)
        raise ValueError("Isolated dark strokes require review")
