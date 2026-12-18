"""Blender background: -- PREVIOUS_DIR SPAN_DIR OUT_JSON. Read exported arc windows."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from field_intersections import check
from ribbon_glb import rim, turns
from verify_crown_fit import assembly, hits
from verify_oral_collar import channels, mixed_area


def native(data):
    xyz, tri, f, r, moves, _ = data
    v = np.empty((f.max() + 1, 3))
    d = np.empty_like(v)
    v[f] = xyz[tri]
    d[f] = moves[0, tri]
    assert np.array_equal(v[f], xyz[tri]) and np.array_equal(d[f], moves[0, tri])
    return v * 1000, d * 1000, f[np.isin(r, [1, 2])]


def windows(a, b):
    # The global ~2 mm grid rescales when the perimeter length changes.
    # Also compare every overlapping fixed-x window so resampling alone
    # cannot be mistaken for an improvement at the chin.
    av, ad, af = native(a)
    bv, bd, bf = native(b)
    rows = []
    for t in np.linspace(0, 1, 17):
        for side in (-1, 1):
            old = turns(rim(av + t * ad, af, side))
            new = turns(rim(bv + t * bd, bf, side))
            row = {"side": side, "open": float(t)}
            for key in ["4", "8"]:
                name = "windows_" + key
                x, y = old[name], new[name]
                changes = {s: (np.array(y[s]) - pair).tolist() for s, pair in x.items()}
                row[key] = {
                    "grid": [old[key], new[key]],
                    "changes": changes,
                    "max_window_delta": max(max(v) for v in changes.values()),
                }
            rows.append(row)
    return rows


def patch(data, ids):
    xyz, tri, _, r, moves, _ = data
    assert np.all(r[ids] == 2)
    sub = tri[ids]
    floor, area = mixed_area(xyz[sub], moves[:, sub])
    quality = []
    for t in np.linspace(0, 1, 17):
        a, b, c = np.moveaxis((xyz + t * moves[0])[sub], 1, 0)
        q = (
            2
            * np.sqrt(3)
            * np.linalg.norm(np.cross(a - b, a - c), axis=1)
            / np.sum((a - b) ** 2 + (b - c) ** 2 + (c - a) ** 2, axis=1)
        )
        quality.append(float(q.min()))
    return {"quality": quality, "floor": float(min(floor)), "min_mm2": float(min(area))}


def main():
    old, new, out = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    a, ka, na, la, sa = channels(old)
    b, kb, nb, lb, sb = channels(new)
    x, y = assembly(old), assembly(new)
    assert x[:2] == y[:2] and sa == sb and la == lb
    for name in ("ear_silhouette.py", "face_base.png", "face_map.png", "face_ilm.png"):
        assert (old / name).read_bytes() == (new / name).read_bytes(), name
    manifest = json.loads((new / "input-manifest.json").read_text(encoding="utf-8"))
    # The input manifest hashes the recipe snapshot on disk (Windows CRLF),
    # while the compiled and retained module is read as universal-newline text.
    # The output bytes themselves must match the unpacked control above.
    source = (new / "ear_silhouette.py").read_bytes()
    previous = json.loads((old / "input-manifest.json").read_text(encoding="utf-8"))
    assert previous["ear_silhouette.py"] == manifest["ear_silhouette.py"]
    assert manifest["ear_silhouette.py"] in {
        hashlib.sha256(text).hexdigest()
        for text in (source, source.replace(b"\n", b"\r\n"))
    }
    left, right = [
        {tuple(face): i for i, face in enumerate(data[2])} for data in (a, b)
    ]
    common = sorted(left.keys() & right.keys())
    i, j = [np.array([index[f] for f in common]) for index in (left, right)]
    assert np.array_equal(a[3][i], b[3][j])
    assert np.array_equal(ka[i], kb[j])
    p, q = [
        np.setdiff1d(np.arange(len(data[2])), stable)
        for data, stable in [(a, i), (b, j)]
    ]
    assert (len(p), len(q)) == (4, 6)
    outside = ~np.isin(a[2][i], a[2][p])

    # The upper endpoint feeds shade_ear_panel's coupled derivative solve.
    # Bound its change separately and require bit identity everywhere else.
    def panel(root):
        report = json.loads(
            (root / "generation_report.json").read_text(encoding="utf-8")
        )
        return sorted(
            k for row in report["ear_panel"] for k in row["rim"] + row["free"]
        )

    nodes = panel(old)
    assert nodes == panel(new)
    fixed = outside & ~np.isin(a[2][i], nodes)
    assert np.array_equal(na[i][fixed], nb[j][fixed])
    error = abs(na[i][outside] - nb[j][outside])
    panel_delta = float(error.max())
    assert panel_delta < 0.002 and error[:, 3:].max() < 0.0002
    uv = kb[:, :, 3:5].astype(float)
    assert min(abs(np.linalg.det(uv[:, 1:] - uv[:, :1]))) > 1e-12
    before, after = patch(a, p), patch(b, q)
    crossings = []
    for prior, current in zip(check(a, b), check(b, a), strict=True):
        assert not current["field"] and not prior["field"]
        assert {tuple(a[2][v].flat) for v in prior["pairs"]} == {
            tuple(b[2][v].flat) for v in current["pairs"]
        }
        crossings.append(current["total"])
    for w in [(0, 0, 0), (1, 1, 1), (1, 0.35, 0.85), (1, 0.85, 0.35)]:
        points = b[0] + np.tensordot(w, b[4], axes=1)
        assert not hits(points * 1000, b[1], y[2])["overlap"]
    rows = windows(a, b)
    result = {
        "common_geometry": len(common),
        "panel_normal_delta": panel_delta,
        "before": before,
        "after": after,
        "crossings": crossings,
        "arcs": rows,
    }
    out.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print("RETURN_SPAN", before, after)
    print(
        "MAX_WINDOW_CHANGE",
        max(row[k]["max_window_delta"] for row in rows for k in ("4", "8")),
    )
    assert min(after["quality"]) > min(before["quality"]) and after["floor"] > 0
    assert not any(
        row[k]["max_window_delta"] > 0 for row in rows[:2] for k in ("4", "8")
    )
    assert max(row[k]["max_window_delta"] for row in rows for k in ("4", "8")) < 1e-9
    print("RETURN_SPAN_PASS")


if __name__ == "__main__":
    main()
