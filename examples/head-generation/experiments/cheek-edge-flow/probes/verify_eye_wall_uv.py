"""Blender background: -- PANEL_DIR WALL_DIR OUT_JSON. UV-only pair verification."""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_crown_fit import assembly
from verify_oral_collar import channels


def signed_area(uv):
    return np.linalg.det(uv[:, 1:] - uv[:, :1])


def main():
    old, new, out = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    a, ka, na, la, sa = channels(old)
    b, kb, nb, lb, sb = channels(new)
    x, y = assembly(old), assembly(new)
    assert x[:2] == y[:2] and la == lb and sa == sb
    for name in ("face_base.png", "face_map.png", "face_ilm.png"):
        assert (old / name).read_bytes() == (new / name).read_bytes(), name
    # Compare per corner: UV seams may split an exported index but never
    # change native connectivity, shading or any shape key.
    assert np.array_equal(a[2], b[2]) and np.array_equal(a[3], b[3])
    assert np.array_equal(na, nb)
    assert np.array_equal(ka[:, :, :3], kb[:, :, :3])
    assert np.array_equal(ka[:, :, 5:], kb[:, :, 5:])
    src = ka[:, :, 3:5].astype(float)
    dst = kb[:, :, 3:5].astype(float)
    before = signed_area(src)
    after = signed_area(dst)
    collapsed = abs(before) < 1e-12
    assert np.array_equal(collapsed, (src != dst).any(axis=(1, 2)))
    assert np.min(abs(after)) > 1e-12
    assert np.all((dst >= 0) & (dst <= 1))
    v = src[:, :, 1].mean(axis=1)
    groups = {
        "pocket": collapsed & (v > 0.405) & (v < 0.495),
        "ink": collapsed & (v > 0.86) & (v < 0.89),
        "flat": collapsed & (v > 0.90),
    }
    counts = {tag: int(mask.sum()) for tag, mask in groups.items()}
    assert counts == {"flat": 348, "ink": 304, "pocket": 220}
    assert set(b[3][groups["pocket"]]) == {13, 30}
    assert np.all(b[3][groups["ink"] | groups["flat"]] >= 1000)
    assert np.array_equal(src[groups["ink"], :, 0], dst[groups["ink"], :, 0])
    for key, lo, hi in [
        ("pocket", 0.405, 0.495),
        ("ink", 0.86, 0.89),
        ("flat", 0.90, 1),
    ]:
        uv = dst[groups[key]]
        assert (uv[:, :, 0] > 0.6).all() and (uv[:, :, 0] < 0.95).all()
        assert (uv[:, :, 1] > lo).all() and (uv[:, :, 1] < hi).all()
    report = json.loads((new / "generation_report.json").read_text(encoding="utf-8"))
    assert report["eye_wall_uv"] == counts
    result = {
        "before_zero": int(collapsed.sum()),
        "after_zero": int((abs(after) < 1e-12).sum()),
        "affected": counts,
        "min_new_wall_uv_det": float(min(abs(after[collapsed]))),
        "attributes_vertices": [len(a[0]), len(b[0])],
        "unchanged_corners": int((~collapsed).sum() * 3),
        "neck_gap_lower_bound_mm": float(b[0][:, 2].min() * 1000 - y[-1]),
    }
    out.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print("EYE_WALL_PASS", result)


if __name__ == "__main__":
    main()
