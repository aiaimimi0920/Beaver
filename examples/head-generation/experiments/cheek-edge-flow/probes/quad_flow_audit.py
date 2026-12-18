"""Audit the marked camera patch without selecting paths by angle or by shortest path."""

import json
from itertools import pairwise

import numpy as np

from quad_hypotheses import ensemble, incidence, sides, unit
from quad_panel_study import load, neighbors, opposite, topology
from quad_projection import CHIN, camera

# Four station heads clicked on the reference above the three long strokes.
# IDs denote the original zero-based FBX indices, not welded ordinals.
REFERENCE = [
    [3131, 3129, 3125, 3122, 960, 959],
    [1016, 1013, 984, 978, 963, 962],
    [1028, 1015, 1012, 983, 977, 973],
]
FORK = [
    [1637, 2557, 1622, 6278, 1611, 2541, 1609],
    [636, 1639, 627, 1620, 623, 1610, 619],
    [1640, 6277, 1641, 2556, 1614, 2829, 1612],
]


def check_cells(faces, cells):
    graph = incidence(faces)
    used = set()
    for cell in cells:
        hits = [k for e in sides(cell) for k in graph[e] if set(faces[k]) <= set(cell)]
        if len(hits) != 4 or len(set(hits)) != 2 or used.intersection(hits):
            raise ValueError(f"Missing, overlapping or invalid triangle pair {cell}")
        i, j = sorted(set(hits))
        if set(faces[i]) | set(faces[j]) != set(cell):
            raise ValueError("Incomplete cell")
        used.update(hits)
    return len(faces) - len(used)


def rectangles(grid):
    for a, b in pairwise(grid):
        for (i, j), (k, l) in pairwise(zip(a, b, strict=True)):
            yield tuple(sorted([i, j, k, l]))


def turns(p):
    u = unit(np.diff(p, axis=0))
    return np.degrees(np.arccos(np.clip((u[1:] * u[:-1]).sum(1), -1, 1)))


def measure(points, cells, rows, heads):
    uses, boundary, val = topology(cells)
    adj = neighbors(uses)
    posts = np.column_stack([heads, np.array(rows)[:, 1:5].T]).tolist()
    expected = set(rectangles(rows)) | set(rectangles(posts))
    if not expected <= {tuple(sorted(c)) for c in cells}:
        raise ValueError("Band has a missing or mispaired cell")
    # Topological opposite across a FOUR-valent fan only. No straightest
    # edge fallback. The last fork station intentionally ends at a pole.
    for path in rows + posts:
        for i, j, k in zip(path, path[1:], path[2:]):
            if j in boundary or val[j] != 4 or opposite(cells, uses, adj, i, j) != k:
                raise ValueError(f"Invalid continuation {i}-{j}-{k}")
    screen = camera(points, CHIN, 960)

    def line(path):
        xyz = points[path]
        dx, dy = np.diff(screen[path, :2], axis=0).T
        return {
            "ids": path,
            "length_mm": np.linalg.norm(np.diff(xyz, axis=0), axis=1).tolist(),
            "heading_deg": np.degrees(np.arctan2(dy, dx)).tolist(),
            "turn_deg": turns(xyz).tolist(),
        }

    stats = {
        "rails": list(map(line, rows)),
        "posts": list(map(line, posts)),
        "gaps_mm": np.linalg.norm(np.diff(points[rows], axis=0), axis=2).tolist(),
        "checked": len(expected),
    }
    return posts, stats


def original_edges(paths, proposed, inv):
    # Highlight both sides of a split without joining unrelated layers in
    # the depth pass. Each returned segment must exist on the original mesh.
    by_position = {}
    for i, j in incidence(proposed):
        by_position.setdefault(tuple(sorted([inv[i], inv[j]])), []).append((i, j))
    return [
        edge
        for path in paths
        for pair in pairwise(path)
        for edge in by_position[tuple(sorted(pair))]
    ]


def reference(src):
    p, f, _, _ = load(src)
    if (
        p.shape != (3748, 3)
        or f.shape != (4210, 3)
        or not np.isfinite(p).all()
        or f.min() < 0
        or f.max() >= len(p)
    ):
        raise ValueError("Expected the reference captured by quad_panel_study")
    trials = list(ensemble(p, f))
    # Keep raw indices for the pairing and occlusion. Independently check
    # whether the very same cells survive removing exact split points.
    proposed = sorted(trials[3])
    leftover = check_cells(f, proposed)
    x, inv = np.unique(p, axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    ff = inv[f]
    common = set.intersection(*trials)
    combined = set.intersection(*ensemble(x, ff))
    stable = {tuple(sorted(inv[list(c)])) for c in common} & {
        tuple(sorted(c)) for c in combined
    }
    rows = inv[REFERENCE].tolist()
    heads = inv[[3128, 3127, 3119, 955]].tolist()
    # Check the marked intersections against the supplied 960 px panel,
    # including a few pixels of tolerance for the hand-drawn strokes.
    expected = np.array(
        [
            [190, 232],
            [273, 280],
            [361, 316],
            [459, 343],
            [132, 292],
            [228, 337],
            [337, 366],
            [447, 387],
            [95, 339],
            [202, 378],
            [318, 409],
            [436, 426],
        ]
    )
    actual = camera(x, CHIN, 960)[np.array(rows)[:, 1:5].ravel(), :2]
    if np.max(abs(actual - expected)) > 2:
        raise ValueError("Camera registration changed")
    cells = [tuple(inv[list(c)]) for c in proposed]
    posts, stats = measure(x, cells, rows, heads)
    required = set(rectangles(rows)) | set(rectangles(posts))
    for cell in required:
        other = []
        for i in cell:
            distance = np.linalg.norm(x - x[i] * [-1, 1, 1], axis=1)
            if distance.min() > 0.02:
                raise ValueError("No matching opposite landmark")
            other.append(int(distance.argmin()))
        if cell not in stable or tuple(sorted(other)) not in stable:
            raise ValueError("Unstable reference patch")
    stats.update(
        native_pairs=list(map(len, trials)),
        native_stable=len(common),
        stable=len(stable),
        chosen=len(proposed),
        unpaired=leftover,
        original_rows=REFERENCE,
    )
    confirmed = [q for q in proposed if tuple(sorted(inv[list(q)])) in stable]
    data = (
        p,
        f,
        proposed,
        original_edges(rows, proposed, inv),
        original_edges(posts, proposed, inv),
    )
    return data, confirmed, stats


def beaver(src, fork=True):
    g = json.loads(src.read_text(encoding="utf-8"))
    p = np.asarray(g["points"]) * 1000
    f = np.asarray(g["faces"])
    if (
        p.shape != (6283, 3)
        or f.shape != (11422, 3)
        or not np.isfinite(p).all()
        or f.min() < 0
        or f.max() >= len(p)
    ):
        raise ValueError("Expected the neutral replay")
    if len(g["fork"]) != (24 if fork else 0):
        raise ValueError("Wrong generation variant")
    src_cells = {}
    for k, row in zip(g["source"], f, strict=True):
        if k >= 0:
            src_cells.setdefault(k, set()).update(row)
    retained = []
    for k, cell in enumerate(g["base"]):
        ids = src_cells.get(k, set())
        if len(ids) == 4:
            mapped = {g["origin"][i]: int(i) for i in ids}
            if set(mapped) == set(cell):
                retained.append([mapped[i] for i in cell])
    cells = g["fork"] + g["chart"] + retained
    unpaired = check_cells(f, cells)
    rows = [row.copy() for row in FORK]
    if not fork:
        rows[2][-2] = 2542
    posts, stats = measure(p, cells, rows, [1635, 626, 1617, 622])
    _, bdr, val = topology(cells)
    if 619 in bdr or (val[619], val[620]) != ((3, 3) if fork else (4, 2)):
        raise ValueError("Unexpected chin junctions")
    poles = [
        i
        for i in [619, 620, 624, 625, 626, 634, 2552, 2554]
        if i not in bdr and val[i] != 4
    ]
    stats.update(
        retained=len(retained),
        quads=len(cells),
        other_triangles=unpaired,
        poles={i: val[i] for i in poles},
    )
    return (p, f, cells, rows, posts), poles, stats
