"""Infer candidate quad cells from triangles; no export or mesh edits.

Each triangle can be used once. Penalize departure from valence four at
interior vertices, but leave boundary valences free. Agreement under distinct
objectives is evidence of stability, not proof of the author's connectivity.
"""

from collections import defaultdict

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix


def sides(face):
    return [tuple(sorted((i, j))) for i, j in zip(face, (*face[1:], face[0]))]


def incidence(faces):
    uses = defaultdict(list)
    for i, face in enumerate(faces):
        for edge in sides(face):
            uses[edge].append(i)
    return uses


def unit(a):
    return a / np.linalg.norm(a, axis=-1, keepdims=True)


def options(points, faces, uses):
    candidates = []
    for (a, c), pair in sorted(uses.items()):
        if len(pair) != 2:
            continue
        i, j = pair
        (b,) = set(faces[i]) - {a, c}
        (d,) = set(faces[j]) - {a, c}
        if b == d or tuple(sorted((b, d))) in uses:
            continue
        candidates.append((a, b, c, d, i, j))
    table = np.array(candidates, dtype=int)
    q = points[table[:, :4]]
    e = np.roll(q, -1, axis=1) - q
    cross = np.cross(e, np.roll(e, -1, axis=1))
    axis = unit(cross.sum(axis=1))
    convex = ((cross * axis[:, None]).sum(axis=2) > 0).all(axis=1)
    # Opposite sides should be compatible, not necessarily equal in length.
    u = unit(e)
    skew = np.mean(abs((u * np.roll(u, 1, axis=1)).sum(axis=2)), axis=1)
    parallel = np.linalg.norm(u[:, :2] + u[:, 2:], axis=2).mean(axis=1)
    warp = 1 - (unit(cross[:, 0]) * unit(cross[:, 2])).sum(axis=1)
    scores = np.stack((skew, parallel, warp), axis=1)
    return table[convex], scores[convex]


def solve(faces, uses, table, costs, weight):
    n = len(table)
    degree = defaultdict(int)
    boundary = set()
    for edge, pair in uses.items():
        for v in edge:
            degree[v] += 1
        if len(pair) != 2:
            boundary.update(edge)
    interior = sorted(degree.keys() - boundary)
    index = {v: i for i, v in enumerate(interior)}
    k = len(interior)
    m = len(faces)
    # degree - removed diagonals = 4 + excess - deficit
    entries = []
    for j, (a, _, c, _, s, t) in enumerate(table):
        entries.extend([(s, j, 1), (t, j, 1)])
        for v in (a, c):
            if v in index:
                entries.append((m + index[v], j, 1))
    for i in range(k):
        entries.extend([(m + i, n + i, 1), (m + i, n + k + i, -1)])
    row, col, data = zip(*entries)
    mat = coo_matrix((data, (row, col)), shape=(m + k, n + 2 * k))
    rhs = [degree[v] - 4 for v in interior]
    objective = np.r_[costs, np.full(2 * k, weight)]
    result = milp(
        objective,
        integrality=np.r_[np.ones(n), np.zeros(2 * k)],
        bounds=Bounds(0, np.r_[np.ones(n), np.full(2 * k, np.inf)]),
        constraints=LinearConstraint(
            mat, np.r_[np.zeros(m), rhs], np.r_[np.ones(m), rhs]
        ),
        options={"mip_rel_gap": 0.000001, "time_limit": 30},
    )
    if not result.success:
        raise RuntimeError(result.message)
    return {tuple(q) for q in table[result.x[:n] > 0.5, :4]}


def ensemble(points, faces):
    uses = incidence(faces)
    table, scores = options(points, faces, uses)
    for angles, parallel, warp, reward, degree in [
        (1, 0.2, 0.7, 0.85, 0),
        (0.25, 1, 0.7, 0.85, 0),
        (0.6, 0.6, 0.7, 0.85, 0.25),
        (0.6, 0.6, 0.2, 1.0, 0.6),
        (0.6, 0.6, 2, 0.8, 0.35),
    ]:
        costs = scores @ [angles, parallel, warp] - reward
        yield solve(faces, uses, table, costs, degree)


def blind(points, cage, seed):
    # Randomly triangulate known quads, preserve any authored triangles.
    rng = np.random.default_rng(seed)
    triangles = []
    truth = set()
    for face in cage:
        if len(face) == 3:
            triangles.append(list(face))
            continue
        # A concave control face has only one admissible diagonal. In
        # particular, cutting both sides of a two-edge junction through
        # the same vertex pair produces a spurious four-use edge.
        q = points[face]
        e = np.roll(q, -1, axis=0) - q
        cross = np.cross(e, np.roll(e, -1, axis=0))
        dots = cross @ cross.sum(axis=0)
        allowed = [i for i in range(2) if min(dots[i::2]) > 0]
        a, b, c, d = np.roll(face, rng.choice(allowed))
        triangles.extend([[a, b, c], [c, d, a]])
        truth.add(tuple(sorted(face)))
    assert len(truth) == sum(len(q) == 4 for q in cage)
    assert max(map(len, incidence(triangles).values())) == 2
    rng.shuffle(triangles)
    trials = list(ensemble(points, triangles))
    results = []
    for cells in [*trials, set.intersection(*trials)]:
        proposed = {tuple(sorted(q)) for q in cells}
        results.append(
            [len(proposed & truth), len(proposed - truth), len(truth - proposed)]
        )
    return results
