"""Identify the temple strips and split the paired sublabial wedges."""


def inset_layouts(triangles, cells, hard):
    from collections import Counter, defaultdict

    def edges(row):
        return zip(row, (*row[1:], row[0]))

    uses = defaultdict(set)
    for i, t in enumerate(triangles):
        for a, b in edges(t):
            uses[frozenset((a, b))].add(i)

    def matches(q):
        return {
            i
            for a, b in edges(q)
            for i in uses[frozenset((a, b))]
            if set(triangles[i]) <= set(q)
        }

    def panel(ids, rim, grid, blends, flip, caps=(), removed=()):
        if {v for i in ids for v in triangles[i]} != set(rim):
            raise ValueError("Unexpected inset interior")
        split = [(1, t) for t in caps]
        for j, q in enumerate(grid):
            if j in flip:
                q = q[1:] + q[:1]
            split.extend([(1, q[:3]), (1, q[2:] + q[:1])])
        return sorted(ids), rim, grid, split, blends, removed

    used = [matches(q) for q in cells]
    degree = Counter(v for q in cells for v in q)
    todo = set(range(len(triangles))).difference(*used)
    temples = []
    while todo:
        stack = [todo.pop()]
        ids = set()
        while stack:
            i = stack.pop()
            ids.add(i)
            for a, b in edges(triangles[i]):
                edge = frozenset((a, b))
                if edge <= hard:
                    continue
                nxt = todo & uses[edge]
                stack.extend(nxt)
                todo -= nxt
        if len(ids) != 22:
            continue
        border = defaultdict(set)
        for i in ids:
            for a, b in edges(triangles[i]):
                if len(ids & uses[frozenset((a, b))]) == 1:
                    border[a].add(b)
                    border[b].add(a)
        # Start where the narrow three-edge step meets the protected rail.
        (start,) = [
            v
            for v in border
            if v in hard and any(j not in hard and degree[j] == 2 for j in border[v])
        ]
        (first,) = border[start] - hard
        rim = [start, first]
        while len(rim) < 24:
            (v,) = border[rim[-1]] - set(rim)
            rim.append(v)
        if start not in border[rim[-1]] or set(rim) & hard != {start, *rim[15:]}:
            raise ValueError("Unexpected temple rail")
        # Carry three eye rows through the recessed step. Retain the
        # two original end triangles rather than claiming a flat quad.
        grid = [
            [0, 1, 4, 23],
            [23, 4, 5, 22],
            [5, 6, 7, 24],
            [24, 7, 8, 25],
            [25, 8, 9, 26],
            [26, 9, 10, 11],
            [22, 5, 24, 21],
            [21, 24, 25, 20],
            [20, 25, 26, 19],
            [19, 26, 11, 18],
            [18, 11, 12, 17],
            [17, 12, 13, 16],
            [16, 13, 14, 15],
        ]
        blends = [{i: 0.65, 28 - i: 0.35} for i in (7, 8, 9)]
        temples.append(
            panel(ids, rim, grid, blends, {1, *range(4, 13)}, [[1, 2, 4], [2, 3, 4]])
        )

    lips = []
    for i, q in enumerate(cells):
        for j, pole in enumerate(q):
            tip = q[j - 2]
            if pole not in hard or degree[pole] != 6 or degree[tip] != 3:
                continue
            (mid,) = {q[j - 1], q[(j + 1) % 4]} & hard
            (spoke,) = set(q) - {pole, mid, tip}
            (k,) = [
                k for k, t in enumerate(cells) if k != i and {spoke, pole} <= set(t)
            ]
            pair = cells[k]
            pos = pair.index(pole)
            (outer,) = set(pair) - {pole, spoke, pair[pos - 2]}
            rim = [pole, outer, pair[pos - 2], spoke, tip, mid]
            # Terminate on each side instead of carrying the long
            # diagonal into the fixed centre. No change to the midline.
            grid = [[0, 1, 6, 5], [1, 2, 3, 6], [3, 4, 5, 6]]
            blends = [{0: 0.15, 1: 0.20, 2: 0.20, 3: 0.25, 5: 0.20}]
            lips.append(
                panel(
                    used[i] | used[k],
                    rim,
                    grid,
                    blends,
                    {0, 1, 2},
                    removed=[(i, q), (k, pair)],
                )
            )
    if len(temples) != 2 or len(lips) != 2 or lips[0][1][0] != lips[1][1][0]:
        raise ValueError("Expected paired temple and sublabial insets")
    return temples + lips


def temple_fan(paths, pairs, incoming, bend):
    """Follow opposite quad edges inwards from the upper end of the inset."""
    import numpy as np

    start = (paths[:, 1] == bend) & np.isin(paths[:, [0, 2]], incoming).any(1)
    if start.sum() != 1:
        raise ValueError("Missing temple exit")
    strip = [int(start.argmax())]
    # The outward neighbour is a crease. Each subsequent station must
    # have a unique continuation across the same two faces, not a pole.
    for _ in range(2):
        adjacent = {
            k for i, j, _ in pairs if strip[-1] in (i, j) for k in (i, j)
        }.difference(strip)
        if len(adjacent) != 1:
            raise ValueError("Broken temple fan")
        strip.append(adjacent.pop())
    return paths[strip]


def fair_inset(
    points, motion, triangles, cells, paths, plan, hard, polish, *, pairs, movable
):
    """Fit the completed strip together with its actual triangle neighbours."""
    import numpy as np

    nodes = np.asarray(plan["nodes"])
    lip = bool(plan["removed"])
    # Never move the centre seam, the outer crease or the narrow end caps.
    active = nodes[[1, 2, 3, 4, 6] if lip else [*range(5, 15), 24, 25, 26]]
    args = points, motion, triangles, cells, paths, hard, polish
    plan["fit"] = _fit_inset(*args, active, nodes, lip)
    if lip:
        return active.tolist()

    # The exit is still a regular crossing. Spread the bend over three
    # rails and their one-ring, respecting the original padded eye mask.
    rows = temple_fan(paths, pairs, nodes[13], nodes[14])
    ring = cells[np.isin(cells, rows).any(1)]
    # The inset itself is not in the caller's free list until we return.
    free = np.intersect1d(np.union1d(movable, active), ring)
    if not np.isin(rows[:, 1], free).all():
        raise ValueError("Temple fan reaches a locked centre")
    fit = _fit_inset(*args, free, nodes, False, fan=True)
    plan["fan"] = {"rows": rows.tolist(), **fit}
    return np.union1d(active, free).tolist()


def _fit_inset(
    points, motion, triangles, cells, paths, hard, polish, active, nodes, lip, fan=False
):
    import numpy as np

    if hard.intersection(active):
        raise ValueError("Inset would move protected vertices")
    touched = triangles[np.isin(triangles, active).any(1)]
    local = triangles[np.isin(triangles, touched).any(1)]
    grid = cells[np.isin(cells, active).any(1)]
    routes = paths[np.isin(paths, active).any(1)]
    # Each active centre was either uncovered or had its spoke replaced.
    # The crossing through the two original side neighbours survives.
    if lip:
        target = (routes == nodes[-1]).any(1)
    else:
        target = np.isin(routes[:, 1], active)
    inside = np.isin(local, touched if fan else nodes).all(1)
    rim = np.isin(routes[:, 1], nodes[11:15])[:, None] if fan else None
    index = np.unique(np.concatenate([a.ravel() for a in (local, grid, routes)]))

    def remap(array):
        return np.searchsorted(index, array)

    p = points[index]
    shift, cost, steps = polish(
        p,
        p,
        p,
        motion[index],
        remap(grid),
        remap(routes),
        remap(active),
        remap(local),
        set(remap(list(hard.intersection(index)))),
        finish=True,
        inset=(inside, target[:, None], lip),
        fan=rim,
    )
    travel = np.linalg.norm(shift, axis=1).max()
    if not np.isfinite(travel) or travel > 0.8:
        raise ValueError("Excessive inset displacement")
    points[active] += shift
    return {
        "free": active.tolist(),
        "max_mm": float(travel),
        "cost": cost,
        "steps": steps,
    }
