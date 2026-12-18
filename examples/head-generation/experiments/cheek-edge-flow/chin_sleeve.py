"""A three-rail turn between the cheek and the fixed chin center seam."""


def sleeve_chart(cells, incoming, hard):
    """Grow a rectangular disk across a known strip; stop on the center seam."""
    from collections import defaultdict
    from itertools import pairwise

    import numpy as np

    across = defaultdict(list)
    for face in cells:
        for i, a in enumerate(face):
            b, c, d = (face[(i + j) % 4] for j in (1, 2, 3))
            across[a, b].append((d, c))
            across[b, a].append((c, d))

    def adjacent(first, second):
        result = []
        for i, (a, b) in enumerate(pairwise(first)):
            hits = across[a, b]
            pair = tuple(second[i : i + 2])
            if len(hits) != 2 or pair not in hits:
                raise ValueError("Missing or split chin sector")
            ((x, y),) = [edge for edge in hits if edge != pair]
            if result and result[-1] != x:
                raise ValueError("Discontinuous chin sector")
            if not result:
                result.append(x)
            result.append(y)
        return result

    # incoming is ordered cheek -> fork, not nearest-neighbour by position.
    top, mid, low = incoming[:, 2:].tolist()
    columns = [top, mid, low, adjacent(low, mid)]
    for _ in range(5):
        columns.insert(0, adjacent(*columns[:2]))
    field = np.array(columns, dtype=int).T
    roof = adjacent(field[0, 3:5], field[1, 3:5])[::-1]
    if (
        field.shape != (5, 9)
        or len(set(field.flat) | set(roof)) != 47
        or (set(field.flat) | set(roof)) & hard != set(field[:, 0])
    ):
        raise ValueError("Unexpected chin seam or protected sleeve")
    return field, roof


def sleeve_layout(field, roof, incoming, added):
    """Redirect the three rails without turning through a pole or splitting a UV ridge."""
    import numpy as np

    def tiles(g):
        return np.stack((g[:-1, :-1], g[:-1, 1:], g[1:, 1:], g[1:, :-1]), -1).reshape(
            -1, 4
        )

    # Reuse the eighteen old interior slots. They now have new geometric
    # identities. Only the boundary, including the ridge, survives as-is.
    inside = np.r_[field[1:4, 2:8].ravel(), added]
    a, b = roof
    before = np.vstack((tiles(field[:, 1:]), [field[0, 4], a, b, field[0, 3]]))
    strip = np.empty((5, 8), dtype=int)
    strip[:, 0] = field[0, 4:9]
    strip[:, -1] = field[:, 1]
    strip[0, 1:5] = inside[:4]
    strip[0, 5:7] = field[0, [3, 2]]
    strip[1:4, 1:7] = inside[4:22].reshape(3, 6)
    strip[4, 1:3] = [field[1, 8], inside[22]]
    strip[4, 3:7] = field[4, 5:1:-1]
    u, v, w, x, y, z = strip[0, :6]
    g, h, k, l, m = strip[4, 1:4].tolist() + inside[-2:].tolist()
    p, q, r, s, t = [*field[4, 6:], field[3, 8], field[2, 8]]
    # The upper and lower caps absorb the difference in station count.
    # Neither contains a continuation of one of the three internal rails.
    after = np.vstack(
        (
            tiles(strip),
            [
                [u, a, w, v],
                [a, b, z, w],
                [z, y, x, w],
                [g, h, s, t],
                [h, k, p, l],
                [h, l, m, s],
                [l, p, q, m],
                [m, q, r, s],
            ],
        )
    )
    rails = np.hstack((incoming[:, :2], strip[1:4], field[1:4, :1]))
    return before, after, inside, rails


def sleeve_weights(cells, inside, *, dimensions=(25, 24), tips=()):
    """Discrete harmonic extension from a disk's fixed perimeter."""
    import numpy as np

    faces = (cells, tips) if len(tips) else (cells,)
    rim = np.setdiff1d(np.concatenate([rows.ravel() for rows in faces]), inside)
    order = np.r_[inside, rim]
    if (len(inside), len(rim)) != dimensions or len(np.unique(order)) != len(order):
        raise ValueError("Unexpected sleeve dimensions")
    lap = np.zeros((len(order), len(order)))
    for rows in faces:
        local = np.argsort(order)[np.searchsorted(np.sort(order), rows)]
        lap[local, np.roll(local, 1, 1)] = -1
        lap[local, np.roll(local, -1, 1)] = -1
    lap -= np.diag(lap.sum(1))
    n = len(inside)
    weights = np.linalg.solve(lap[:n, :n], -lap[:n, n:])
    if weights.min() < -1e-10 or not np.allclose(
        weights.sum(1), 1.0, atol=1e-10, rtol=0
    ):
        raise ValueError("Non-convex sleeve coordinates")
    return rim, weights
