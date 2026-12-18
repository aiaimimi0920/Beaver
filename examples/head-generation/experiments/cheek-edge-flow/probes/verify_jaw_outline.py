"""Paired Godot pass: isolate actual outline ink inside the moving jaw, in pixels."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image
from quad_projection import camera, sheet
from scipy.ndimage import distance_transform_edt
from verify_sparse_crown import load_sparse


def inspect_band(on, off, x, y):
    """Use a halo wider than the measured band. Exclude the silhouette itself."""
    crop = np.s_[y - 66 : y + 66, x - 66 : x + 66]
    mask = off[crop][:, :, 0] > 120
    assert mask.shape == (132, 132)
    depth = distance_transform_edt(mask)
    delta = (off[crop].astype(np.int16) - on[crop]).mean(2)
    roi = np.s_[14:-14, 14:-14]
    d, ink = depth[roi], delta[roi]
    hit = (ink > 15) & (d > 2) & (d < 12)
    return {
        "pixels": int(hit.sum()),
        "depth": float(d[hit].max(initial=0)),
        "sum": float(ink[hit].sum()),
        "outer": int(((ink > 15) & (d <= 2)).sum()),
    }


def lower_span(on, off, left, right):
    """Scan continuously between the two side crops, including the chin tip.

    Use only the exterior boundary of the control pass. A dark mouth, nose
    or lash edge inside the head is not a silhouette and must not seed depth.
    """
    halo = 14
    assert halo <= left < right <= off.shape[1] - halo
    strip = np.s_[:, left - halo : right + halo]
    light = off[strip][..., 0] > 120
    if not light.any(0).all() or light[-1].any():
        raise ValueError("Missing or clipped lower silhouette")
    stop = len(light) - np.argmax(light[::-1], axis=0)
    inside = np.arange(len(light))[:, None] < stop
    depth = distance_transform_edt(inside)[:, halo:-halo]
    ink = (off[:, left:right].astype(np.int16) - on[:, left:right]).mean(2) > 15
    hit = ink & (depth > 2) & (depth < 12)
    return {
        "pixels": int(hit.sum()),
        "depth": float(depth[hit].max(initial=0)),
        "outer": int((ink & (depth <= 2)).sum()),
    }


def frames(root):
    doc = json.loads((root / "frames.json").read_bytes())
    assert doc["renderer"] == "forward_plus"
    return doc["frames"]


def read(path):
    with Image.open(path) as src:
        assert src.size == (1440, 720)
        return np.asarray(src.convert("RGB"))


def audit(data, root, motion):
    indices = [i for j in (90, 270) for i in range(j - 12, j + 13)]
    actual = frames(motion)
    assert len(actual) == 361
    names = {f"move{i:03d}": actual[i]["state"] for i in indices}
    for pitch in (-12, -6, 0, 6, 12):
        for i in range(-36, 37):
            for j in range(3):
                names[f"jaw_{pitch}_{i}_{j}"] = {
                    "yaw": i * 0.5,
                    "pitch": pitch,
                    "light": 32,
                    "mouth": j * 0.5,
                    "blink.L": 0,
                    "blink.R": 0,
                    "zoom": 1.18,
                    "mode": "render",
                    "body": False,
                    "hair": False,
                }
    shots = frames(root)
    assert [r["name"] for r in shots] == list(names)
    centers = [p["nodes"][5] for p in data.bands["flanks"]]
    centers.sort(key=lambda i: data.points[i, 0])
    assert len(centers) == 2 and set(centers) <= data.hard
    assert not data.moves[1:, centers].any()
    bounds = [data.points.min(0), data.points.max(0)]
    rows = {}
    spans = {}
    for row in shots:
        name, state = row["name"], row["state"]
        assert names[name] == state
        a, b = row["reads"]
        assert a == b
        assert all(
            a["sdf"][key]
            for key in ("available", "enabled", "atlas_bound", "render_material_active")
        )
        assert a["sdf"]["atlas_path"].endswith(
            "/" + data.folder.name + "/sdf/face_sdf360.png"
        )
        assert a["morph"] == {
            "MouthOpen": state["mouth"],
            "blink.L": state["blink.L"],
            "blink.R": state["blink.R"],
        }
        on, off = np.hsplit(read(root / (name + ".png")), 2)
        if name.startswith("move"):
            # Compare the live path with the right pane of the normal motion pass.
            expected = read(motion / (name + ".png"))
            np.testing.assert_array_equal(on, expected[:, 720:])
        xyz = data.points[centers] + state["mouth"] * data.moves[0, centers]
        spec = (state["yaw"], state["pitch"], state["zoom"], 0, 0)
        screen = camera(np.vstack([*bounds, xyz]), spec, 720)[2:, :2]
        box = np.rint(screen).astype(int)
        rows[name] = [
            {"center": pos.tolist(), **inspect_band(on, off, *pos)} for pos in box
        ]
        spans[name] = lower_span(on, off, *box[:, 0])
    outer = np.array([[s["outer"] for s in shot] for shot in rows.values()])
    assert (outer.sum(0) > 5000).all(), "Missing visible outline control"
    assert sum(r["outer"] for r in spans.values()) > len(rows) * 50
    return {
        "sha256": data.sha256,
        "frames": len(rows),
        "outline_pixels": outer.sum(0).tolist(),
        "frames_with_inner_ink": sum(
            any(s["pixels"] for s in row) for row in rows.values()
        ),
        "interior_pixels": sum(s["pixels"] for row in rows.values() for s in row),
        "peak_depth": max(s["depth"] for row in rows.values() for s in row),
        "lower_span": {
            "inside_px": sum(s["pixels"] for s in spans.values()),
            "frames": [name for name, s in spans.items() if s["pixels"]],
            "outer_px": sum(s["outer"] for s in spans.values()),
            "peak_depth": max(s["depth"] for s in spans.values()),
        },
        "samples": rows,
    }


def compare(old, new):
    """Keep the original framing and both exterior strokes as positive controls."""
    assert old["sha256"] != new["sha256"]
    assert old["samples"].keys() == new["samples"].keys()
    assert old["frames"] == new["frames"] == len(new["samples"])
    for name, pair in old["samples"].items():
        for before, after in zip(pair, new["samples"][name], strict=True):
            assert before["center"] == after["center"], name
            assert after["pixels"] == 0, (name, after)
    for side in range(2):
        assert max(row[side]["pixels"] for row in old["samples"].values()) > 20
        prior = old["outline_pixels"][side]
        assert prior > 0 and 0.9 * prior < new["outline_pixels"][side] < 1.1 * prior
    assert not new["interior_pixels"] and not new["frames_with_inner_ink"]
    assert not new["lower_span"]["inside_px"], new["lower_span"]["frames"]


def plate(old, new, baseline, root, output):
    panels = []
    # Include the strongest baseline artifact on each side, not just
    # the three motion frames that led to the original diagnosis.
    cases = [("move092", 0), ("move267", 0)]
    for i in range(2):
        worst = max(old["samples"], key=lambda name: old["samples"][name][i]["pixels"])
        cases.append((worst, i))
    for name, i in cases:
        for note, d, src in (("优化前", old, baseline), ("优化后", new, root)):
            side = d["samples"][name][i]
            x, y = side["center"]
            left = x - (27 if i else 45)
            image = read(src / (name + ".png"))[y - 43 : y + 29, left : left + 72]
            enlarged = Image.fromarray(image).resize(
                (432, 432), Image.Resampling.NEAREST
            )
            panels.append((f"{note}　{name}　内线 {side['pixels']} 像素", enlarged))
    sheet(
        panels,
        2,
        "张嘴时的侧颌轮廓　/　原描边同机位",
        "原始帧局部放大 6 倍。计数来自同一模型一对有、无描边的诊断帧。",
    ).save(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("report", "model", "root", "motion", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument(
        "--compare", nargs=2, type=Path, metavar=("OLD_JSON", "OLD_FRAMES")
    )
    args = parser.parse_args()
    result = audit(load_sparse(args.report, args.model), args.root, args.motion)
    if args.compare:
        path, root = args.compare
        old = json.loads(path.read_bytes())
        compare(old, result)
        plate(old, result, root, args.root, args.output.with_suffix(".png"))
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    print("JAW_OUTLINE", {k: v for k, v in result.items() if k != "samples"})


if __name__ == "__main__":
    main()
