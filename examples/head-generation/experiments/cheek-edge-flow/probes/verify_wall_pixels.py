"""Audit UV-only variants against a capture_field_npr.gd --turntable pair."""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image


def main():
    old, new, out = map(Path, sys.argv[1:])

    def manifest(root):
        data = json.loads((root / "frames.json").read_text(encoding="utf-8"))
        assert data["renderer"] == "forward_plus" and len(data["frames"]) == 295
        return {f["name"]: f["state"] for f in data["frames"]}

    shots = manifest(old)
    assert shots == manifest(new) and len(shots) == 295
    result = {}
    for name in shots:
        images = []
        for root in (old, new):
            with Image.open(root / (name + ".png")) as im:
                assert im.size == (1440, 720)
                images.append(np.asarray(im.convert("RGB"), dtype=np.int16))
        a, b = images
        assert np.array_equal(a[:, :720], b[:, :720]), "Baseline render changed"
        a, b = a[:, 720:], b[:, 720:]
        diff = abs(a - b).max(axis=-1)
        if not diff.any():
            continue
        p, q = a.mean(axis=-1), b.mean(axis=-1)
        # Eye ink should not turn into a skin/plate sample or vice versa.
        lifted = (p < 80) & (q > 100)
        darkened = (p > 100) & (q < 80)
        y, x = np.where(diff > 0)
        result[name] = {
            "peak": int(diff.max()),
            "count": len(y),
            "over_3": int((diff > 3).sum()),
            "lifted": int(lifted.sum()),
            "darkened": int(darkened.sum()),
            "bounds": [int(x.min()), int(y.min()), int(x.max()), int(y.max())],
        }
    stats = {
        "different": len(result),
        "identical": len(shots) - len(result),
        "peak": max((r["peak"] for r in result.values()), default=0),
        "lifted": sum(r["lifted"] for r in result.values()),
        "darkened": sum(r["darkened"] for r in result.values()),
        "max_over_3": max((r["over_3"] for r in result.values()), default=0),
    }
    out.write_text(
        json.dumps({"stats": stats, "shots": result}, indent=2), encoding="utf-8"
    )
    print("WALL_PIXELS", stats)
    assert not stats["lifted"] and not stats["darkened"], (
        "Changed high-contrast ink coverage"
    )


if __name__ == "__main__":
    main()
