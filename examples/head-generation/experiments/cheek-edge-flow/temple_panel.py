"""Bridge the temporal fan between the orbital crease and the upper ear seam."""


def temple_domain(tris, hard, inset):
    """Orient the side cap by the existing orbital collar, crease and ear seam."""
    from collections import defaultdict

    import numpy as np

    opposed = defaultdict(set)
    neighbors = defaultdict(set)
    for i, j, k in tris:
        for a, b, c in ((i, j, k), (j, k, i), (k, i, j)):
            opposed[min(a, b), max(a, b)].add(c)
            neighbors[a].add(b)
            neighbors[b].add(a)

    def shared(a, b):
        return opposed[min(a, b), max(a, b)]

    def only(values):
        if len(values) != 1:
            raise ValueError("Missing or ambiguous temporal seam")
        return next(iter(values))

    # Walk from the known upper half of the orbital inset along the crease.
    front = list(reversed(inset["nodes"][15:24]))
    while len(front) < 17:
        front.append(only((neighbors[front[-1]] & hard) - set(front)))
    front.reverse()
    # Find the vertices at either end of the old line of fans.
    head = only(shared(*front[:2]) & neighbors[front[2]])
    top = only(shared(front[0], head) - {front[1]})
    start = only(shared(head, top) - {front[0]})

    def edge(v):
        return {j for j in neighbors[v] if len(shared(v, j)) == 1}

    after = only(edge(start) & neighbors[top])
    rear = [start, after]
    while len(rear) < 4:
        rear.append(only(edge(rear[-1]) - set(rear)))
    rear.reverse()
    while len(rear) < 20:
        rear.append(only(edge(rear[-1]) - set(rear)))
    outer = set(inset["nodes"])
    a = only(shared(front[-1], front[-2]) - outer)
    foot = only(shared(front[-3], front[-4]) - outer)
    b = only(shared(foot, a) - {front[-3]})
    c = only(shared(foot, b) - {a})
    d = only(shared(foot, c) - {b})
    rim = np.array(front + [a, b, c, d] + rear[::-1] + [top])
    spine = [head]
    while len(spine) < 6:
        spine.append(only(neighbors[spine[-1]] - set(rim) - set(spine)))
    if (
        spine[-1] != foot
        or len(set(rim) | set(spine)) != 48
        or set(rim) & hard != set(front + rear[-3:])
        or (set(spine) & hard)
    ):
        raise ValueError("Broken temporal fan")
    return rim, np.array(spine)


def temple_grid(rim, spine, added):
    """Five bays, with staggered terminations where the superior rim turns."""
    import numpy as np

    table = np.empty((17, 6), dtype=int)
    table[:-1, 0] = rim[:16]
    table[-1, :-1] = rim[16:21]
    table[:0:-1, -1] = rim[21:37]
    table[0, :0:-1] = rim[37:]
    # Reuse the six old sample slots along the middle of the fan.
    kept = [4, 17, 25, 33, 45, 53]
    interior = np.empty(60, dtype=int)
    interior[kept] = spine
    interior[np.setdiff1d(np.arange(60), kept)] = added
    table[1:-1, 1:-1] = interior.reshape(15, 4)
    # Local table slots, not mesh IDs. A straight rectangular grid pinches
    # badly at the hairline. Terminate three lines and divert two others
    # before the twelve regular rows, rather than turning through poles.
    cap = table.ravel()[
        [
            [6, 12, 13, 7],
            [1, 7, 13, 14],
            [21, 15, 9, 8],
            [9, 15, 16, 10],
            [10, 16, 17, 11],
            [12, 18, 19, 13],
            [13, 19, 20, 14],
            [8, 14, 20, 21],
            [28, 22, 16, 15],
            [16, 22, 23, 17],
            [18, 24, 25, 19],
            [19, 25, 26, 20],
            [20, 26, 27, 21],
            [15, 21, 27, 28],
            [22, 28, 29, 23],
            [0, 6, 7, 1],
            [14, 3, 2, 1],
            [14, 8, 4, 3],
            [8, 9, 5, 4],
            [9, 10, 11, 5],
        ]
    ]
    g = table[4:]
    body = np.stack((g[:-1, :-1], g[1:, :-1], g[1:, 1:], g[:-1, 1:]), axis=-1).reshape(
        -1, 4
    )
    return np.vstack((cap, body))


def temple_project(points, source, samples):
    """The side patch is single-valued in YZ. Never extrapolate across its rim."""
    import numpy as np

    tri = points[source, 1:]
    basis = (tri[:, 1:] - tri[:, :1]).swapaxes(1, 2)
    area = np.linalg.det(basis)
    if not np.all(area * np.sign(area[0]) > 1e-8):
        raise ValueError("Folded temporal source")
    d = samples[:, None, 1:] - tri[None, :, 0]
    uv = np.einsum("tij,ntj->nti", np.linalg.inv(basis), d)
    weights = np.concatenate((1 - uv.sum(-1, keepdims=True), uv), axis=-1)
    pick = np.argmax(weights.min(2), axis=1)
    w = weights[np.arange(len(samples)), pick]
    if not np.all(w >= -1e-8):
        raise ValueError("Temporal sample outside old skin")
    return source[pick], w


def temple_pressure(panel):
    """Balance real opposing paths against corner clearance and actual split hinges."""
    from types import SimpleNamespace

    import numpy as np

    def stations(turn, pitch):
        excess = np.maximum(turn - 0.08, 0)
        gap = np.maximum(turn - 0.162, 0)
        uneven = pitch - np.clip(pitch, -0.25, 0.25)
        cost = np.sum(
            45000 * turn**2
            + 8.0e5 * excess**2
            + 6.0e6 * gap**2
            + 18000 * pitch**2
            + 8.0e5 * uneven**2
        )
        return (
            cost,
            45000 * turn + 8.0e5 * excess + 6.0e6 * gap,
            18000 * pitch + 8.0e5 * uneven,
        )

    move = np.isin(panel.cells, panel.active)
    turns = (move | np.roll(move, -1, 1))[None, :, :, None]

    def corners(sine, length):
        price, force = panel.aspect(length, np.log(2.2), np.log(3.20), 9500, 1.9e6)
        skew = np.minimum(sine - 0.86, 0.0)
        low = np.minimum(sine - 0.62, 0.0)
        size = (length - np.clip(length, 1.92, 20.0)) * turns
        price += 1350000 * np.sum(size**2)
        force = force + 1350000 * size
        return (
            price + np.sum(38000 * skew**2 + 1.25e7 * low**2),
            38000 * skew + 1.25e7 * low,
            force,
        )

    def hinge(size):
        jump = np.maximum(size - 0.078, 0.0)
        return np.sum(165000 * size**2 + 2.6e6 * jump**2), 165000 * size + 2.6e6 * jump

    return SimpleNamespace(
        stations=stations,
        corners=corners,
        hinges=hinge,
        guide=None,
        scale=0.37,
        radius=6.0,
        drag=400,
        hold=18800,
        penalty=2e4,
        steps=650,
    )
