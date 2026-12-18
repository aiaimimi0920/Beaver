"""Blender background: -- SPAN_DIR FORK_DIR OUTPUT.json; check the saved cage AND GLB."""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from field_intersections import check
from verify_crown_fit import assembly
from verify_oral_collar import channels, mixed_area
from verify_return_span import native, windows


def edges(row):
    return zip(row, (*row[1:], row[0]))


def cage(root, pivot):
    bpy.ops.wm.open_mainfile(
        filepath=str(root / "aster_head_editable.blend"),
        load_ui=False,
        use_scripts=False,
    )
    (mesh,) = [o.data for o in bpy.data.objects if "section_guide" in o]
    faces = [list(f.vertices) for f in mesh.polygons]
    p = np.array([list(v.co) for v in mesh.vertices])
    around = [f for f in faces if pivot in f]
    spokes = {j for row in around for i, j in edges(row) if i == pivot}
    return p, Counter(tuple(row) for row in faces), sorted(spokes)


def shape(q):
    e = np.roll(q, -1, axis=1) - q
    n = np.cross(e, np.roll(e, -1, axis=1))
    mean = n.sum(axis=1, keepdims=True)

    def unit(v):
        return v / np.linalg.norm(v, axis=-1, keepdims=True)

    cosine = (unit(n) * unit(mean)).sum(axis=-1)
    twist = np.degrees(
        np.arccos(np.clip((unit(n) * np.roll(unit(n), 2, axis=1)).sum(axis=-1), -1, 1))
    )
    return {
        "min_corner_cos": float(cosine.min()),
        "max_diagonal_deg": float(twist.max()),
        "shortest_edge_mm": float(np.linalg.norm(e, axis=2).min()),
    }


def verify_cage(old, new, plan):
    pivot = plan["pivot"]
    p, before, x = cage(old, pivot)
    q, after, y = cage(new, pivot)
    assert len(x) == 2 and len(y) == 3 and set(x) < set(y)
    assert np.flatnonzero((p != q).any(axis=1)).tolist() == [pivot]
    assert sum((before - after).values()) == sum((after - before).values()) == 2
    measured = []
    for points, faces, rows in [(p, before, plan["guide"]), (q, after, plan["cells"])]:
        cells = [f for f in faces if sorted(f) in [sorted(r) for r in rows]]
        assert len(cells) == 3
        measured.append(shape(points[np.array(cells)] * 1000))
    assert measured[0]["min_corner_cos"] < 0 < measured[1]["min_corner_cos"]
    return measured


def prior_cells(f, plan):
    # Three known coarse cells, each split into four. Infer ownership of the
    # 3 face points by exact incidence, not the order of the triangle list.
    from itertools import permutations

    pivot, mid, right, left, *centers = plan["free"]
    r = plan["ring"]
    loops = [
        [pivot, right, *r[4:9], left],
        [pivot, left, r[8], mid, r[2], r[3], r[4], right],
        [r[8], *r[9:], *r[:3], mid],
    ]
    options = []
    for order in permutations(centers):
        cells = []
        for center, loop in zip(order, loops, strict=True):
            for i in range(0, 8, 2):
                cells.append([loop[i], loop[i + 1], center, loop[i - 1]])
        if all(np.isin(f, cell).all(axis=1).sum() == 2 for cell in cells):
            options.append(cells)
    (match,) = options
    return match


def inspect_patch(data, keys, plan, rebuilt):
    free, ring, cells = (plan[k] for k in ("free", "ring", "cells"))
    p, d, _ = native(data)
    f = data[2]
    selected = np.isin(f, free + ring).all(axis=1)
    assert selected.sum() == 24 and set(f[selected].flat) == set(free + ring)
    uv = keys[selected, :, 3:5].astype(float)
    uv_area = np.linalg.det(uv[:, 1:] - uv[:, :1])
    signs = np.where(data[3][selected] == 1, 1, -1) * plan["side"]
    assert np.all(uv_area * signs > 1e-12)
    if not rebuilt:
        cells = prior_cells(f[selected], plan)
    assert len(cells) == 12
    used = Counter()
    links = defaultdict(set)
    for cell in cells:
        pair = f[np.isin(f, cell).all(axis=1)]
        assert len(pair) == 2 and set(pair.flat) == set(cell)
        if rebuilt:
            assert set(pair[0]) & set(pair[1]) == {cell[0], cell[2]}
        used.update(map(tuple, pair))
        for i, j in edges(cell):
            links[i].add(j)
            links[j].add(i)
    assert used == Counter(map(tuple, f[selected]))
    assert [len(links[v]) for v in free] == [3 if rebuilt else 2, 4, 4, 4, 4, 4, 4]
    adj = defaultdict(list)
    for k, row in enumerate(f):
        for i, j in edges(row):
            adj[min(i, j), max(i, j)].append((k, i < j))
    pairs = []
    for uses in adj.values():
        if any(selected[k] for k, _ in uses):
            (i, a), (j, b) = uses
            assert a != b
            pairs.append((i, j))
    left, right = np.array(pairs).T
    assert len(left) == 42
    rows = []
    for t in np.linspace(0, 1, 17):
        xyz = p + t * d
        a, b, c = np.moveaxis(xyz[f], 1, 0)
        n = np.cross(b - a, c - a)
        u, v = n[left], n[right]
        angle = np.degrees(
            np.arctan2(np.linalg.norm(np.cross(u, v), axis=1), (u * v).sum(axis=1))
        )
        quality = (
            2
            * np.sqrt(3)
            * np.linalg.norm(n[selected], axis=1)
            / np.sum(((a - b) ** 2 + (b - c) ** 2 + (c - a) ** 2)[selected], axis=1)
        )
        row = {
            "open": float(t),
            "p90": float(np.percentile(angle, 90)),
            "peak": float(max(angle)),
            "quality": float(quality.min()),
        }
        row.update(shape(xyz[np.array(cells)]))
        rows.append(row)
    return rows


def outside(data, keys, normals, plans):
    keep = np.ones(len(data[2]), dtype=bool)
    for plan in plans:
        keep &= ~np.isin(data[2], plan["free"] + plan["ring"]).all(axis=1)
    ids = np.flatnonzero(keep)
    ids = ids[np.lexsort(data[2][ids].T)]
    return data[2][ids], data[3][ids], keys[ids], normals[ids]


def main():
    old, new, out = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    report = json.loads((new / "generation_report.json").read_text(encoding="utf-8"))
    coarse = verify_cage(old, new, report["chin_fork"])
    plans = report["chin_fork_transfer"]
    assert sorted(p["side"] for p in plans) == [-1, 1]
    print("CAGE", coarse, flush=True)
    a, ka, na, la, sa = channels(old)
    b, kb, nb, lb, sb = channels(new)
    assert la == lb and sa == sb and assembly(old)[:2] == assembly(new)[:2]
    for name in ("face_base.png", "face_map.png", "face_ilm.png"):
        assert (old / name).read_bytes() == (new / name).read_bytes()
    fa, ra, xa, ya = outside(a, ka, na, plans)
    fb, rb, xb, yb = outside(b, kb, nb, plans)
    assert np.array_equal(fa, fb) and np.array_equal(ra, rb)
    assert np.array_equal(xa, xb), np.max(abs(xa - xb), axis=(0, 1))
    protected = ~np.isin(fa, [i for plan in plans for i in plan["ring"]])
    assert np.array_equal(ya[protected], yb[protected]), np.max(
        abs(ya[protected] - yb[protected]), axis=0
    )
    rows = []
    for plan in plans:
        prev = inspect_patch(a, ka, plan, False)
        test = inspect_patch(b, kb, plan, True)
        rows.append({"side": plan["side"], "before": prev, "after": test})
        print("PATCH", plan["side"], prev[0], test[0], prev[-1], test[-1], flush=True)
    arcs = windows(a, b)
    floors, _ = mixed_area(b[0][b[1]], b[4][:, b[1]])
    contacts = []
    for u, v in zip(check(a, b), check(b, a), strict=True):
        assert not u["field"] and not v["field"]

        def pairs(data, row):
            return {
                tuple(sorted(tuple(data[2][j]) for j in pair)) for pair in row["pairs"]
            }

        assert pairs(a, u) == pairs(b, v)
        contacts.append(v["total"])
    result = {
        "coarse": coarse,
        "sides": rows,
        "outside": len(fa),
        "arcs": arcs,
        "floor": float(min(floors)),
        "contacts": contacts,
    }
    out.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    assert min(floors) > 0
    assert all(
        arc[k]["grid"][0] == arc[k]["grid"][1]
        and not np.any(list(arc[k]["changes"].values()))
        for arc in arcs
        for k in ("4", "8")
    )
    for side in rows:
        for x, y in zip(side["before"], side["after"], strict=True):
            assert y["p90"] < x["p90"] and y["peak"] < x["peak"]
            assert y["quality"] > x["quality"] and y["min_corner_cos"] > 0
            assert y["max_diagonal_deg"] < x["max_diagonal_deg"]
            assert y["shortest_edge_mm"] >= x["shortest_edge_mm"]
    print("CHIN_FORK_PASS", len(fa), min(floors), len(contacts))


if __name__ == "__main__":
    main()
