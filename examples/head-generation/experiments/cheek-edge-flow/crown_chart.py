"""Trace the static forehead between the actual fold, brow rail and open crown."""


def crown_domain(points, skin, cells, paths, hard, incidence, side):
    from collections import defaultdict
    from itertools import pairwise
    from types import SimpleNamespace

    import numpy as np

    ids = set(skin.flat)
    anchors = sorted(
        (i for i in hard if i in ids and points[i, 2] > 1660),
        key=lambda i: points[i, 2],
    )
    center = [i for i in anchors if abs(points[i, 0]) < 0.01]
    outer = [i for i in anchors if side * points[i, 0] > 0.01]
    if len(center) != 11 or len(outer) != 11:
        raise ValueError("Missing forehead creases")
    edge = defaultdict(set)
    for pair, uses in incidence.items():
        if len(uses) == 1:
            a, b = pair
            edge[a].add(b)
            edge[b].add(a)

    # Do not infer the lower border from Z. Follow the actual opposite
    # edge at every four-way station, stopping at the lateral fold.
    start = center[0]
    neighbors = set()
    for q in cells:
        if start in q:
            j = q.index(start)
            neighbors.update((q[j - 1], q[(j + 1) % 4]))
    follow = {(a, b): c for x, b, y in paths for a, c in ((x, y), (y, x))}
    (first,) = [i for i in neighbors if points[i, 0] * side > 0.01]
    base = [start, first]
    (first,) = [i for i in edge[center[-1]] if points[i, 0] * side > 0.01]
    top = [center[-1], first]
    for _ in range(21):
        (nxt,) = edge[top[-1]] - set(top)
        top.append(nxt)
        base.append(follow[tuple(base[-2:])])
    rim = base[:-1] + outer[:-1] + top[:0:-1] + center[:0:-1]
    if base[-1] != outer[0] or top[-1] != outer[-1] or len(set(rim)) != 64:
        raise ValueError("Broken forehead perimeter")

    # Start on the open border. One corner triangle consists solely of
    # rim points, so testing membership in the interior is insufficient.
    border = {frozenset(e) for e in pairwise([*rim, rim[0]])}
    (seed,) = incidence[frozenset(top[:2])]
    todo, used = [seed], set()
    while todo:
        k = todo.pop()
        if k in used:
            continue
        used.add(k)
        face = skin[k]
        for a, b in zip(face, (*face[1:], face[0])):
            key = frozenset((a, b))
            if key not in border:
                todo.extend(incidence[key] - used)
    source = skin[sorted(used)]
    body = np.setdiff1d(source, rim)
    remove = np.flatnonzero(np.isin(cells, body).any(1))
    if (
        len(source) != 434
        or len(body) != 186
        or len(remove) != 201
        or hard.intersection(body)
        or not np.isin(np.asarray(cells)[remove], source).all()
        or points[source, 2].min() <= 1660
    ):
        raise ValueError("Unexpected crown footprint")
    return SimpleNamespace(
        side=side,
        center=np.array(center),
        outer=np.array(outer),
        base=np.array(base),
        top=np.array(top),
        rim=np.array(rim),
        body=body,
        source=source,
        removed=remove,
    )


def crown_grid(chart):
    """Four symmetric 4:2 transitions at each end. No tips in the nine inner rows."""
    import numpy as np

    rows = np.column_stack(
        (chart.center[1:-1], chart.body[:117].reshape(9, 13), chart.outer[1:-1])
    )
    cells, tips = [], []
    for dense, row, sign in ((chart.base, rows[0], 1), (chart.top, rows[-1], -1)):
        a = b = 0
        for size in (1, 4, 4, 4, 4, 1, 1, 1, 1, 1):
            cells.append([dense[a], dense[a + 1], row[b + 1], row[b]][::sign])
            if size == 4:
                # The two center triangles have distinct edges. Never
                # label their collinear outer boundary as a fourth corner.
                for j in (1, 2):
                    tips.append([dense[a + j], dense[a + j + 1], row[b + 1]][::sign])
                cells.append(
                    [dense[a + 3], dense[a + 4], row[b + 2], row[b + 1]][::sign]
                )
                b += 1
            a += size
            b += 1
    a, b = rows[:-1], rows[1:]
    inside = np.stack((a[:, :-1], a[:, 1:], b[:, 1:], b[:, :-1]), -1)
    return rows, np.vstack((cells, inside.reshape(-1, 4))), np.asarray(tips)


def crown_project(points, triangles, samples):
    """Exact center-ray/triangle intersection. Never fit a reference face."""
    import numpy as np

    origin = np.array([0.0, 10.0, 1650.0])
    basis = points[triangles] - origin
    det = np.linalg.det(basis)
    if not np.all(det * np.sign(det[0]) > 1e-6):
        raise ValueError("Folded crown source")
    rays = np.einsum("ni,tij->ntj", samples - origin, np.linalg.inv(basis))
    hit = rays.min(-1).argmax(1)
    w = rays[np.arange(len(samples)), hit]
    if not np.all(w.min(1) >= -1e-8) or not np.all(w.sum(1) > 0):
        raise ValueError("Crown sample outside original skin")
    return triangles[hit], w / w.sum(1, keepdims=True)


def crown_seed(points, chart):
    """Transfinite interpolation of the four frozen rails, before radial projection."""
    import numpy as np

    u = np.r_[1:18:2, 18:22] / 22
    v = np.arange(1, 10) / 10
    x, y = np.meshgrid(u, v)
    u, v = x.reshape(-1, 1), y.reshape(-1, 1)

    def sample(ids, t):
        grid = np.linspace(0, 1, len(ids))
        return np.hstack([np.interp(t, grid, values) for values in points[ids].T])

    def offset(ids):
        a, b = points[ids[[0, -1]]]
        return sample(ids, v) - ((1 - v) * a + v * b)

    return (
        (1 - u) * offset(chart.center)
        + u * offset(chart.outer)
        + (1 - v) * sample(chart.base, u)
        + v * sample(chart.top, u)
    )
