"""Blender background: -- BEFORE_DIR AFTER_DIR OUT_JSON. Check exported liner solids."""

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from field_intersections import check
from verify_crown_fit import assembly, hits
from verify_oral_collar import channels
from verify_ribbon_export import mixed_area


def sections(data):
    xyz, tri, f, reg, moves, _ = data
    liner = np.isin(reg % 1000, [25, 42])
    zones = reg[liner] // 1000
    faces = f[liner]
    # Check every directed edge of the two closed solids including the caps.
    edges = Counter((a, b) for row in faces for a, b in zip(row, np.roll(row, 1)))
    assert all(n == edges[b, a] == 1 for (a, b), n in edges.items())
    idx = tri[liner]
    floor, area = mixed_area(xyz[idx], moves[:, idx])
    assert not moves[0, idx].any() and not moves[1:, idx, :2].any()
    # Pure height morph: each projected determinant is affine in blink.
    # Check the whole interval at the two endpoints, not just a mean normal.
    exposed = np.isin(zones, [2, 3, 5, 6])
    sign = np.where(zones[exposed] < 4, -1, 1)
    pairs = []
    for p in (xyz, xyz + moves[1:].sum(axis=0)):
        a, b, c = np.moveaxis(p[idx[exposed]] * 1000, 1, 0)
        det = np.cross(b - a, c - a)[:, 1] * sign
        pairs.append({"inverted": int(sum(det <= 0)), "min_mm2": float(det.min())})
    roots = []
    for t in np.linspace(0, 1, 17):
        p = (xyz + t * moves[1:].sum(axis=0)) * 1000
        # Expand seams only after checking split indices share the same position.
        verts = np.empty((f.max() + 1, 3))
        verts[f] = p[tri]
        assert np.array_equal(verts[f], p[tri])
        row = {"blink": float(t), "wing": 0, "leaf": 0}
        for parent, first in [(25, 49), (42, 51)]:

            def part(tag):
                return f[reg % 1000 == tag]

            def sample(tag, child, indices, verts=verts):
                tree = BVHTree.FromPolygons(
                    verts.tolist(), part(tag).tolist(), all_triangles=True
                )
                vs = np.unique(part(child))[indices]
                return max(tree.find_nearest(verts[i])[3] for i in vs)

            row["wing"] = max(row["wing"], sample(parent - 1, parent, np.arange(6)))
            for leaf in [first, first + 1]:
                row["leaf"] = max(
                    row["leaf"], sample(parent, leaf, [0, 1, 2, 7, 8, 13, 14, 19])
                )
        roots.append(row)
    return {
        "triangles": len(idx),
        "projected": pairs,
        "roots_mm": roots,
        "min_area_mm2": float(min(area)),
        "mixed_floor": float(min(floor)),
    }


def intersections(data, other):
    tags = data[3] % 1000
    rows = []
    for case in check(data, other):
        stable = set()
        groups = Counter()
        for i, j in case["pairs"]:
            a, b = map(int, tags[[i, j]])
            if {a, b}.isdisjoint({25, 42}):
                stable.add((i, j))
            else:
                groups[tuple(sorted([a, b]))] += 1
        rows.append(
            (
                stable,
                {
                    "weights": case["weights"],
                    "self": sum(n for (a, b), n in groups.items() if a == b),
                    "pairs": {str(k): v for k, v in sorted(groups.items())},
                },
            )
        )
    return rows


def main():
    old, new, out = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    a, ka, na, la, sa = channels(old)
    b, kb, nb, lb, sb = channels(new)
    x, y = assembly(old), assembly(new)
    assert x[:2] == y[:2] and sa == sb and la == lb
    assert np.array_equal(a[2], b[2]) and np.array_equal(a[3], b[3])
    fixed = ~np.isin(b[3] % 1000, [25, 42])
    assert np.array_equal(ka[fixed], kb[fixed]) and np.array_equal(na[fixed], nb[fixed])
    for name in ("face_base.png", "face_map.png", "face_ilm.png"):
        assert (old / name).read_bytes() == (new / name).read_bytes()
    uv = kb[:, :, 3:5].astype(float)
    assert (
        np.all((uv >= 0) & (uv <= 1))
        and min(abs(np.linalg.det(uv[:, 1:] - uv[:, :1]))) > 1e-12
    )
    before, after = sections(a), sections(b)
    prior, current = intersections(a, b), intersections(b, a)
    for (p, s), (q, t) in zip(prior, current, strict=True):
        assert p == q and s["weights"] == t["weights"]
    report = {
        "unchanged": int(fixed.sum()),
        "before": before,
        "after": after,
        "old_pairs": [r for _, r in prior],
        "new_pairs": [r for _, r in current],
    }
    out.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print("LINER", before["projected"], after["projected"])
    for items in (prior, current):
        print("SELF", [row["self"] for _, row in items])
    for group in (before, after):
        print("ROOTS", [max(r[k] for r in group["roots_mm"]) for k in ("wing", "leaf")])
    assert all(not r["inverted"] for r in after["projected"])
    assert all(not row["self"] for _, row in current)
    assert min(after["mixed_floor"], after["min_area_mm2"]) > 0
    assert all(max(r["wing"], r["leaf"]) < 0.8 for r in after["roots_mm"])
    for weights in [(0, 0, 0), (1, 1, 1), (1, 0.35, 0.85), (1, 0.85, 0.35)]:
        points = b[0] + np.tensordot(weights, b[4], axes=1)
        assert hits(points * 1000, b[1], y[2])["overlap"] == 0
    print("LINER_PASS")


if __name__ == "__main__":
    main()
