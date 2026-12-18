"""Keep the sparse forehead on its authored surface and prevent scalloped rows."""


def crown_pressure(panel, rails, brow):
    from itertools import pairwise
    from types import SimpleNamespace

    import numpy as np

    rows = np.searchsorted(panel.ids, rails)
    if not np.array_equal(panel.ids[rows], rails):
        raise ValueError("Missing forehead row")
    first = np.diff(panel.samples[0, rows[:, :2]], axis=1)[:, 0]
    phase = np.linspace(0, 1, len(rails))
    # Keep one full-width meridian by the fold at both ends; let it
    # broaden in the middle rather than forcing two narrow extra columns.
    target = np.linalg.norm(first, axis=1) * (1 + 0.44 * np.sin(np.pi * phase) ** 2)
    # Protect the brow edge AND its short return under each tip. Both
    # triangles must have a brow edge, not necessarily the same edge.
    # A corner made of three fixed rim vertices is absent from the solve.
    on_brow = np.isin(panel.pairs, brow)
    join = (on_brow.sum(2) == 2).all(1)[None, :, None]
    twin = np.any(panel.pairs[:, 0, :, None] == panel.pairs[:, 1, None, :], axis=2)
    shared = (on_brow[:, 0] & twin).sum(1) == 2
    support = {
        frozenset(f[mask]) for f, mask in zip(panel.pairs[shared, 0], twin[shared])
    }
    expected = {frozenset(pair) for pair in pairwise(brow)}
    if not support <= expected or any(
        not edge.intersection(brow[[0, -1]]) for edge in expected - support
    ):
        raise ValueError("Incomplete brow hinge support")

    def guide(x, g):
        # Both endpoints are stationary. A turn in 3D alone cannot tell
        # an intended horizontal dome from an upward V at the centerline.
        edge = np.diff(x[0, rows], axis=1)
        size = np.linalg.norm(edge, axis=2)
        slope = edge[:, :, 2] / size
        up = np.maximum(edge[:, :, 2], 0)
        back = np.maximum(np.diff(slope, axis=1) - 0.012, 0)
        start = slope[:, 0] + 0.018
        width = size[:, 0] - target
        cost = (
            3.2e6 * np.sum(up**2)
            + 3.5e6 * np.sum(back**2)
            + 4e6 * np.sum(start**2)
            + 3.5e4 * np.sum(width**2)
        )
        ds = np.zeros_like(slope)
        ds[:, 1:] += 3.5e6 * back
        ds[:, :-1] -= 3.5e6 * back
        ds[:, 0] += 4e6 * start
        tangent = edge / size[:, :, None]
        force = (ds / size)[:, :, None] * (
            [0.0, 0.0, 1.0] - tangent * slope[:, :, None]
        )
        force[:, :, 2] += 3.2e6 * up
        force[:, 0] += 3.5e4 * width[:, None] * tangent[:, 0]
        g[rows[:, 1:]] += force
        g[rows[:, :-1]] -= force
        return cost

    def stations(turn, pitch):
        high = np.maximum(turn - 0.09, 0)
        sharp = np.maximum(turn - 0.195, 0)
        uneven = pitch - np.clip(pitch, -0.32, 0.32)
        cost = 1.4 * np.sum(2e4 * turn**2 + 1.6e6 * high**2 + 1.6e7 * sharp**2)
        cost += 1.1 * np.sum(27000 * pitch**2 + 3e5 * uneven**2)
        return (
            cost,
            1.4 * (2e4 * turn + 1.6e6 * high + 1.6e7 * sharp),
            1.1 * (27000 * pitch + 3e5 * uneven),
        )

    def corners(sine, length):
        cost, stretch = panel.aspect(length, np.log(2.45), np.log(3.7), 15500, 30000)
        low = np.minimum(sine - 0.8, 0)
        skew = np.minimum(sine - 0.925, 0)
        return (
            cost + np.sum(1.5e7 * low**2 + 1.8e5 * skew**2),
            1.5e7 * low + 1.8e5 * skew,
            stretch,
        )

    # Normal chord lengths, not degrees. Keep the brow return around
    # 6–7 degrees while allowing the tighter lateral curve inside the dome.
    soft, hard = np.where(join, 0.105, 0.13), np.where(join, 0.123, 0.18)
    first, second = np.where(join, 2e7, 3.8e6), np.where(join, 2.2e8, 1.45e7)

    def hinges(size):
        high = np.maximum(size - soft, 0)
        sharp = np.maximum(size - hard, 0)
        cost = np.sum(35000 * size**2 + first * high**2 + second * sharp**2)
        return cost, 35000 * size + first * high + second * sharp

    return SimpleNamespace(
        stations=stations,
        corners=corners,
        hinges=hinges,
        guide=guide,
        scale=0.35,
        radius=4.0,
        drag=750,
        hold=1.1e6,
        penalty=3e5,
        steps=315,
    )


def crown_diagonals(points, fitted, chart, grid, alternate):
    """Keep the one-sided tangent of each authored fold, not just its edge."""
    from itertools import pairwise

    import numpy as np

    def normal(edge, offset):
        n = np.cross(edge, offset)
        length = np.linalg.norm(n, axis=-1, keepdims=True)
        if not (length > 1e-10).all():
            raise ValueError("Degenerate forehead crease")
        return n / length

    result = alternate.copy()
    for rail in (chart.center, chart.outer):
        for u, v in pairwise(rail):
            # Only the face inside this disk is the source. The opposite
            # disk at the centerline is itself being replaced.
            (face,) = chart.source[np.isin(chart.source, [u, v]).sum(1) == 2]
            (third,) = set(face) - {u, v}
            (slot,) = np.flatnonzero(np.isin(grid, [u, v]).sum(1) == 2)
            quad = grid[slot]
            (a,) = np.flatnonzero(quad == u)
            (b,) = np.flatnonzero(quad == v)
            if (a - b) % 2 != 1:
                raise ValueError("Forehead crease runs across a diagonal")
            edge = points[v] - points[u]
            target = normal(edge, points[third] - points[u])
            # Whichever endpoint is on the diagonal determines the third
            # vertex of the crease triangle. Compare with identical winding.
            opposite = quad[(np.array([a, b]) + 2) % 4]
            candidates = normal(edge, fitted[opposite] - points[u])
            error = np.linalg.norm(candidates - target, axis=1)
            prior = int(result[slot]) ^ (a % 2)
            # Leave the regular triangle-shape decision alone on near ties
            # (a unit-normal chord of .009 is just over half a degree).
            if error[prior] > error[1 - prior] + 0.009:
                result[slot] = not result[slot]
    return result


def fit_crown_grid(points, skin, cells, hard, chart, network, steps):
    """Solve only one half. Sample and shade the two sides independently."""
    import numpy as np

    layout, project, seed, split, fit, pressure, links, descent = steps
    rows, grid, tips = layout(chart)
    active = rows[:, 1:-1].ravel()
    triangles, w = project(points, chart.source, seed(points, chart))
    x = points.copy()
    x[active] = np.einsum("ni,nij->nj", w, points[triangles])
    outer = np.delete(cells, chart.removed, axis=0)
    through, _ = network(outer.tolist() + grid.tolist(), hard)
    # The first/last rows remain continuous edge chains across the terminal
    # pairs. Guide them too, but do not count them as four-way stations.
    extra = np.lib.stride_tricks.sliding_window_view(rows[[0, -1]], 3, axis=1)
    guides = {(min(a, c), b, max(a, c)) for a, b, c in extra.reshape(-1, 3)}
    guides = np.array(sorted(set(through) | guides))
    near = skin[np.isin(skin, chart.rim).any(1) & ~np.isin(skin, chart.source).all(1)]

    def faces(p):
        alt = crown_diagonals(points, p, chart, grid, split([p], grid))
        quads = grid.copy()
        quads[alt] = np.roll(quads[alt], -1, axis=1)
        return np.vstack((quads[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3), tips))

    # The fairing can change the best diagonal. Freeze that choice for
    # the final solve, retaining the original surface as its anchor.
    final = x.copy()
    costs, steps_taken = [], []
    for _ in range(2):
        triangles = faces(final)
        diff, cost, count = fit(
            x,
            np.zeros_like(x),
            np.vstack((near, triangles)),
            grid,
            guides,
            active,
            hard,
            links,
            descent,
            None,
            None,
            pressure,
            rows,
            chart.base,
        )
        final[active] = x[active] + diff
        costs.append(cost)
        steps_taken.append(count)
    return final[active], triangles, costs, steps_taken
