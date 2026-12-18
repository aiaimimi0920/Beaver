"""Blender background: -- CROWN_DIR PANEL_DIR OUT_JSON. Inspect the exported ears."""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from field_intersections import check
from verify_crown_fit import assembly, hits
from verify_oral_collar import channels
from verify_ribbon_export import mixed_area


def chart(data, keys, panel):
    xyz, tri, f, r, moves, _ = data
    selected = np.isin(f, panel["rim"] + panel["free"]).all(axis=1)
    assert selected.sum() == 17 and (r[selected] == 1).all()
    assert not moves[1:, tri[selected]].any()
    floor, area = mixed_area(xyz[tri[selected]], moves[:, tri[selected]])
    uv = keys[selected, :, 3:5].astype(float)
    uvdet = np.linalg.det(uv[:, 1:] - uv[:, :1])
    assert (abs(uvdet) > 1e-12).all() and (np.sign(uvdet) == np.sign(uvdet[0])).all()
    adj = defaultdict(list)
    for i, face in enumerate(f):
        if r[i] != 1:
            continue
        for a, b in zip(face, np.roll(face, -1)):
            adj[tuple(sorted((a, b)))].append(i)
    pairs = [l for l in adj.values() if len(l) == 2 and selected[l].any()]
    left, right = np.array(pairs).T
    rows = []
    for weight in np.linspace(0, 1, 17):
        points = (xyz + weight * moves[0])[tri] * 1000
        a, b, c = np.moveaxis(points, 1, 0)
        n = np.cross(b - a, c - a)
        size = np.linalg.norm(n, axis=1)
        n /= size[:, None]
        assert (n[selected, 0] * (1 if panel["tag"] == 148 else -1) > 0).all()
        shape = (
            2
            * np.sqrt(3)
            * size[selected]
            / np.sum(
                (points[selected] - np.roll(points[selected], 1, axis=1)) ** 2,
                axis=(1, 2),
            )
        )
        angle = np.degrees(
            np.arccos(np.clip(np.sum(n[left] * n[right], axis=1), -1, 1))
        )
        rows.append(
            [
                weight,
                *np.percentile(angle, [50, 90, 100]),
                *np.percentile(shape, [0, 10, 50]),
            ]
        )
    return {
        "hinges": len(pairs),
        "floor": float(min(floor)),
        "area_mm2": float(min(area)),
        "uv_sign": int(np.sign(uvdet[0])),
        "weights": rows,
    }


def outside(data, key, light, patch):
    _, _, f, r, _, _ = data
    outside = ~np.isin(f, patch).all(axis=1)
    # A changed incident face can change shading at its boundary. All other
    # positions, UVs and weights, including those of the border, are fixed.
    attrib = Counter()
    normals = Counter()
    for i in np.flatnonzero(outside):
        attrib[(r[i], tuple(f[i]), key[i].tobytes())] += 1
        for j, v in enumerate(f[i]):
            if v not in patch:
                normals[(r[i], v, light[i, j].tobytes())] += 1
    return attrib, normals


def main():
    old, new, out = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    x, y = assembly(old), assembly(new)
    assert x[:2] == y[:2]
    a, ka, na, la, sa = channels(old)
    b, kb, nb, lb, sb = channels(new)
    assert la == lb and sa == sb and len(a[1]) == len(b[1])
    panels = json.loads((new / "generation_report.json").read_text(encoding="utf-8"))[
        "ear_panel"
    ]
    assert [s["tag"] for s in panels] == [147, 148]
    patch = [i for s in panels for i in s["rim"] + s["free"]]
    pa, qa = outside(a, ka, na, patch)
    pb, qb = outside(b, kb, nb, patch)
    print(
        "outside",
        sum(pa.values()),
        sum((pa - pb).values()),
        sum((qa - qb).values()),
        flush=True,
    )
    stats = []
    for panel in panels:
        h = chart(a, ka, panel)
        k = chart(b, kb, panel)
        assert h["hinges"] == k["hinges"] and h["uv_sign"] == k["uv_sign"]
        stats.append({"tag": panel["tag"], "before": h, "after": k})
        print(panel["tag"], h["weights"][0], k["weights"][0], flush=True)
    overlaps = []
    for p, q in zip(check(a, b), check(b, a), strict=True):

        def pairs(data, row):
            return Counter(
                tuple(sorted((data[-1][i], data[-1][j]))) for i, j in row["pairs"]
            )

        assert pairs(a, p) == pairs(b, q) and not q["field"]
        overlaps.append(q["total"])
    hair = [
        hits((b[0] + np.tensordot(w, b[4], axes=1)) * 1000, b[1], y[2])
        for w in [(0, 0, 0), (1, 1, 1), (1, 0.35, 0.85), (0.5, 0.5, 0.5)]
    ]
    assert not any(row["overlap"] for row in hair)
    result = {
        "panels": stats,
        "outside_faces": sum(pa.values()),
        "outside_changes": sum((pa - pb).values()),
        "outside_normal_changes": sum((qa - qb).values()),
        "unchanged_crossings": overlaps,
        "hair": hair,
        "neck_gap_lower_bound_mm": float(b[0][:, 2].min() * 1000 - y[-1]),
    }
    out.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    assert pa == pb and qa == qb
    for s in stats:
        before, after = [np.array(s[k]["weights"]) for k in ("before", "after")]
        assert np.all(after[:, 2:4] < before[:, 2:4])
        assert (after[:, 4] >= before[:, 4]).all()
    print("EAR_PANEL_PASS")


if __name__ == "__main__":
    main()
