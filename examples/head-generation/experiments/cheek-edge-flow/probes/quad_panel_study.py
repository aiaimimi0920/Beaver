"""Offline panel test. See QUAD-PANEL.zh-CN.md for the two local commands."""

import itertools
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np


def capture(fbx, blend, out):
    import bpy
    from io_scene_fbx import parse_fbx

    root, _ = parse_fbx.parse(str(fbx))
    objects = next(t for t in root.elems if t.id == b"Objects")
    (mesh,) = [t for t in objects.elems if t.id == b"Geometry"]
    raw = {t.id: t.props[0] for t in mesh.elems if t.props}
    indices = np.array(raw[b"PolygonVertexIndex"])
    assert np.array_equal(np.where(indices < 0)[0], np.arange(2, 12630, 3))
    indices[indices < 0] = ~indices[indices < 0]
    points = np.array(raw[b"Vertices"]).reshape(-1, 3)
    assert points.shape == (3748, 3)
    bpy.ops.wm.open_mainfile(filepath=str(blend), load_ui=False, use_scripts=False)
    m = bpy.data.objects["Face shell editable half"].data
    data = {
        "reference": points.tolist(),
        "faces": indices.reshape(-1, 3).tolist(),
        "control": [list(v.co) for v in m.vertices],
        "cage": [list(f.vertices) for f in m.polygons],
    }
    with out.open("x", encoding="utf-8") as file:
        json.dump(data, file)


if __name__ == "__main__" and "--" in sys.argv:
    capture(*map(Path, sys.argv[sys.argv.index("--") + 1 :]))
else:
    from quad_hypotheses import blind, ensemble, incidence, unit


def components(faces, cuts=()):
    adj = defaultdict(set)
    for edge, group in incidence(faces).items():
        if edge not in cuts:
            for i in group:
                adj[i].update(group)
    seen = set()
    for i in range(len(faces)):
        if i not in seen:
            pending = {i}
            part = set()
            while pending:
                j = pending.pop()
                part.add(j)
                pending.update(adj[j] - part)
            seen.update(part)
            yield sorted(part)


def topology(quads):
    uses = incidence(quads)
    boundary = {v for edge, g in uses.items() if len(g) == 1 for v in edge}
    valence = Counter(v for edge in uses for v in edge)
    return uses, boundary, valence


def neighbors(uses):
    adj = defaultdict(set)
    for a, b in uses:
        adj[a].add(b)
        adj[b].add(a)
    return adj


def opposite(quads, uses, adj, i, j):
    a, b = [set(quads[k]) for k in uses[tuple(sorted((i, j)))]]
    (n,) = adj[j] - a - b
    return n


def spokes(quads, pole):
    uses, boundary, valence = topology(quads)
    adj = neighbors(uses)
    paths = []
    for first in sorted(adj[pole]):
        path = [pole, first]
        while path[-1] not in boundary and valence[path[-1]] == 4:
            n = opposite(quads, uses, adj, *path[-2:])
            assert n not in path
            path.append(n)
        paths.append(path)
    return paths


def edges(path):
    return {tuple(sorted(e)) for e in itertools.pairwise(path)}


def sectors(quads, paths):
    for group in components(quads, set.union(*(edges(h) for h in paths))):
        vertices = {v for k in group for v in quads[k]}
        a, b = [len(h) - 1 for h in paths if set(h) <= vertices]
        assert a * b == len(group) and (a + 1) * (b + 1) == len(vertices)
        yield group, sorted([a, b])


def boundary_paths(quads):
    uses, _, val = topology(quads)
    corners = {v for v in val if val[v] == 2}
    adj = neighbors([e for e, g in uses.items() if len(g) == 1])
    for a in sorted(corners):
        for b in sorted(adj[a]):
            path = [a, b]
            while path[-1] not in corners:
                (n,) = adj[path[-1]] - {path[-2]}
                assert n not in path
                path.append(n)
            if a < path[-1]:
                yield path


def advance(quads, line):
    uses = incidence(quads)
    result = []
    cells = []
    for i, j in itertools.pairwise(line):
        (k,) = uses[tuple(sorted((i, j)))]
        q = quads[k]
        pos = q.index(i)
        step = 1 if q[(pos + 1) % 4] == j else -1
        left, right = q[(pos - step) % 4], q[(pos + 2 * step) % 4]
        if result:
            assert result[-1] == left
        else:
            result.append(left)
        result.append(right)
        cells.append(q)
    return result, cells


def coarse(quads, pole):
    uses, bdr, val = topology(quads)
    adj = neighbors(uses)
    seeds = {pole}
    pending = {pole}
    while pending:
        a = pending.pop()
        for j in adj[a] - bdr:
            b = opposite(quads, uses, adj, a, j)
            if b not in seeds:
                pending.add(b)
                seeds.add(b)
    seeds.update(i for i in bdr if val[i] == 2)
    mids = {j for i in seeds for j in adj[i]}
    centers = set(val) - seeds - mids
    assert not (seeds & mids) and not centers & bdr
    assert all(len(set(q) & seeds) == len(set(q) & centers) == 1 for q in quads)
    corners = {
        j: sorted(set().union(*(q for q in quads if j in q)) & seeds) for j in centers
    }
    assert all(len(row) == 4 for row in corners.values())
    assert all(len(adj[j] & seeds) == 2 for j in mids)
    return seeds, mids, corners


def fit(points, quads, pole):
    # Test the *geometry* of one uncreased uniform Catmull-Clark step
    # independently of the 2x2 combinatorics. Ignore the unknown exterior.
    uses, bdr, val = topology(quads)
    adj = neighbors(uses)
    seeds, mids, corners = coarse(quads, pole)
    ids = sorted(seeds)
    basis = dict(zip(ids, np.eye(len(ids))))

    def mean(keys):
        return np.mean([basis[i] for i in keys], axis=0)

    for j, row in corners.items():
        basis[j] = mean(row)
    for j in mids - bdr:
        basis[j] = mean(adj[j])
    for j in seeds - bdr:
        fs = {i for i in corners if j in corners[i]}
        n = val[j]
        basis[j] = (4 * mean(adj[j]) - mean(fs) + (n - 3) * basis[j]) / n
    keys = sorted(basis)
    mat = np.stack([basis[k] for k in keys])
    target = points[keys]
    solution, _, rank, _ = np.linalg.lstsq(mat, target, rcond=None)
    assert rank == len(ids)
    err = np.linalg.norm(mat @ solution - target, axis=1)
    return {
        "control": len(ids),
        "edges": len(mids),
        "faces": len(corners),
        "samples": len(keys),
        "rms_mm": float(np.sqrt((err**2).mean())),
        "max_mm": float(max(err)),
    }


def analyze(points, faces):
    groups = sorted(components(faces), key=len, reverse=True)
    assert [len(g) for g in groups[:4]] == [974, 972, 152, 152]
    x, inv = np.unique(points, axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    for part in groups[2:4]:
        side = np.sign(points[faces[part], 0].mean())
        (main,) = [g for g in groups[:2] if side * points[faces[g], 0].mean() > 0]
        area = faces[main + part]
        sub = inv[faces[part]]
        trials = list(ensemble(x, sub))
        cells = set.intersection(*trials)
        assert len(cells) * 2 == len(sub)
        broader = set.intersection(*ensemble(x, inv[area]))
        assert cells <= broader
        for trial in ensemble(points, area):
            mapped = {tuple(sorted(inv[list(q)])) for q in trial}
            assert {tuple(sorted(q)) for q in cells} <= mapped
        quads = sorted(cells)
        _, boundary, val = topology(quads)
        (pole,) = [i for i in val if i not in boundary and val[i] != 4]
        paths = spokes(quads, pole)

        def length(h):
            return float(np.linalg.norm(np.diff(x[h], axis=0), axis=1).sum())

        line = max(boundary_paths(quads), key=length)
        if x[line[0], 2] > x[line[-1], 2]:
            line.reverse()
        inner, inside = advance(quads, line)
        deeper, _ = advance(sorted(cells - set(inside)), inner)
        outer, outside = advance(sorted(broader - cells), line)

        def normals(strip):
            p = x[np.array(strip)]
            return unit(np.cross(p, np.roll(p, -1, axis=1)).sum(axis=1))

        dots = abs((normals(inside) * normals(outside)).sum(1))
        native = incidence(sub)
        pairs = [native[tuple(sorted((a, c)))] for a, b, c, d in quads]
        adjacent = sum(abs(part[i] - part[j]) == 1 for i, j in pairs)
        assert sorted(k for pair in pairs for k in pair) == list(range(len(sub)))
        yield (
            {
                "side": int(side),
                "stable": len(cells),
                "adjacent": adjacent,
                "broader": len(broader),
                "inside": dict(Counter(val[i] for i in val if i not in boundary)),
                "blocks": sorted(dims for _, dims in sectors(quads, paths)),
                "spokes": sorted(len(h) - 1 for h in paths),
                "fit": fit(x, quads, pole),
                "lengths": list(map(length, [outer, line, inner, deeper])),
                "widths": np.linalg.norm(x[line] - x[inner], axis=1).tolist(),
                "station": deeper.index(pole),
                "turns": np.degrees(np.arccos(np.clip(dots, 0, 1))).tolist(),
            },
            (x, sub, quads, pole, paths, [outer, line, inner, deeper]),
        )


def load(path):
    obj = json.loads(path.read_text(encoding="utf-8"))
    p = np.asarray(obj["reference"])[:, [2, 1, 0]] * [1, -1, 1]
    p *= 233.4781885 / np.ptp(p[:, 2])
    p[:, 2] -= p[:, 2].min()
    return p, np.array(obj["faces"]), np.array(obj["control"]), obj["cage"]


def junctions(points, cage):
    uses, boundary, val = topology(cage)
    report = []
    for i, n in sorted(val.items()):
        if i in boundary or n != 2:
            continue
        incident = [k for k, q in enumerate(cage) if i in q]
        assert len(incident) == 2 and all(len(uses[e]) == 2 for e in uses if i in e)
        p = points[np.array([cage[k] for k in incident])]
        e = np.roll(p, -1, axis=1) - p
        normals = np.cross(e, np.roll(e, -1, axis=1))
        dots = (unit(normals) * unit(normals.sum(axis=1))[:, None]).sum(axis=2)
        report.append(
            {
                "vertex": i,
                "faces": incident,
                "min_corner_cos": dots.min(axis=1).tolist(),
            }
        )
    return report


if __name__ == "__main__" and "--" not in sys.argv:
    src, out = map(Path, sys.argv[1:])
    p, f, v, cage = load(src)
    assert np.isfinite(p).all() and np.isfinite(v).all()
    result = {
        "two_edge_junctions": junctions(v, cage),
        "panels": [row for row, _ in analyze(p, f)],
        "blind": [blind(v, cage, i) for i in range(10)],
    }
    with out.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    print("PANEL", result["panels"])
    print("BLIND", np.sum(result["blind"], axis=0))
