"""Front return, chin fork and cheek volume for the experimental section lattice."""


def rim_arcs(points, triangles, side, stops):
    """Trace the one-layer skin up to, but never through, the lower ear root."""
    from collections import Counter, defaultdict

    import numpy as np

    edges = Counter(
        tuple(sorted((i, j))) for t in triangles for i, j in zip(t, (*t[1:], t[0]))
    )
    rim = defaultdict(set)
    for (i, j), n in edges.items():
        if n == 1:
            rim[i].add(j)
            rim[j].add(i)
    start = min(
        (i for i in rim if abs(points[i, 0]) < 0.01), key=lambda i: points[i, 2]
    )
    (first,) = [i for i in rim[start] if side * points[i, 0] > 0.01]
    span = 2 * np.linalg.norm(points[first] - points[start])
    path = [start, first]
    while path[-1] not in stops:
        (nxt,) = rim[path[-1]] - {path[-2]}
        delta = points[nxt] - points[path[-1]]
        if side * delta[0] <= 0:
            raise ValueError("Reversing front boundary")
        path.append(nxt)
    lengths = np.linalg.norm(np.diff(points[path], axis=0), axis=1)
    if len(path) != 17 or not lengths[7] > span or (lengths[:7] > span).any():
        raise ValueError("Unexpected underside sampling")
    return np.asarray(path[:10]), np.asarray(path[-5:])


def bridge_profile(line):
    """Re-space the last two skin samples before the pinned ear bridge."""
    import numpy as np

    before, start, _, _, end = line
    along = start - before
    span = end - start
    tangent = along * (np.linalg.norm(span) / np.linalg.norm(along))
    # Use the incoming secant to ease the turn. Keep a little more width
    # at the jaw end, without leaving a sliver at the root.
    t = np.array([[0.49], [0.80]])
    weight = np.array([[1.55], [1.91]])
    fit = start + t * span + weight * t * (1 - t) * (tangent - span)
    stations = np.vstack((start, fit, end))
    if (
        np.min(np.diff(stations[:, 1])) <= 0
        or np.max(np.linalg.norm(fit - line[2:4], axis=1)) > 1.8
    ):
        raise ValueError("Unstable jaw to ear transition")
    return fit


def return_profile(line, side):
    """Local mm handles on the eight stations between two fixed ends."""
    import numpy as np

    # Fit height and depth together: a smooth space curve can still notch
    # under the chin if the first three depth steps outrun their rise.
    # The last handle eases into the first long interval on this recipe.
    inward = np.array(
        [
            [0.925262, 0.294684, 0.178581],
            [0.797977, 0.741041, 0.374270],
            [0.105498, 1.200125, 0.436142],
            [0.832353, 0.939180, -0.066398],
            [0.939745, 0.720566, -0.298851],
            [0.475194, 0.638235, -0.093989],
            [0.139207, 0.442263, 0.054895],
            [0.003116, 0.131752, 0.050189],
        ]
    )
    fit = line.copy()
    fit[1:-1] += inward * [-side, 1, 1]
    return fit


def fork_rails(cells, paths, plan):
    """Three neighbouring two-cell-wide tracks ending at the trivalent fork."""
    import numpy as np

    follow = {(a, b): c for i, b, j in paths for a, c in ((i, j), (j, i))}
    rim = plan["ring"]
    # Find the fourth corner of the sector across the outgoing spoke.
    (top,) = [
        i
        for q in cells
        if {rim[7], rim[8], rim[9]} <= set(q)
        for i in q
        if i not in rim[7:10]
    ]
    rows = []
    for a, b in [(rim[9], top), (rim[8], rim[7]), (plan["free"][3], plan["free"][5])]:
        path = [a, b]
        while len(path) < 7:
            path.append(follow[tuple(path[-2:])])
        rows.append(path)
    return np.asarray(rows)


def cheek_target(points):
    import numpy as np

    def ease(t):
        u = np.clip(t, 0, 1)
        return u * u * (3 - 2 * u)

    x, y, z = points.T
    x = abs(x)
    # A shallow broad plane, not a local dent: ease out the transverse ridge
    # and support its two shoulders. Taper before the lip, socket and silhouette.
    focus = ease((x - 5) / 17) * ease((66 - x) / 14) * ease((-y - 52) / 11)
    dz = z - (1576.25 + 1.5 * ease((x - 25) / 22))
    lens = np.exp(-0.5 * (dz / 8.1) ** 2)
    lens -= 0.74 * np.exp(-0.5 * ((dz + 14) / 6) ** 2) + 0.74 * np.exp(
        -0.5 * ((dz - 14) / 5.6) ** 2
    )
    target = np.zeros_like(points)
    target[:, 1] = 2.3 * focus * lens * ease((z - 1552) / 8) * ease((1602 - z) / 9)
    return target


def fit_surface_profile(
    points, motion, local, bands, forks, flanks, polish, links, descent, stops, steps
):
    import numpy as np

    triangles, cells, paths = local
    fit, outline, refine, fair_cheek, balance = steps
    hard = set(bands["hard"])
    free = np.unique(bands["free"])
    pairs = triangles[links(triangles, hard).T]
    initial = points.copy()
    changes = []

    def around(ids):
        for _ in range(2):
            ids = np.unique(cells[np.isin(cells, ids).any(1)])
        return np.intersect1d(ids, free)

    def smooth(active, target, rows=None, contour=None, *, gate=None, stage=None):
        sel = paths[np.isin(paths, active).any(1)]
        hinges = pairs[np.isin(pairs, active).any((1, 2))]
        args = {}
        if gate is not None or stage in ("settle", "underside", "exit"):
            grid = cells[np.isin(cells, active).any(1)]
            rails = np.zeros(len(sel), dtype=bool)
        elif rows is not None:
            keys = {
                (min(i, k), j, max(i, k))
                for row in rows
                for i, j, k in zip(row, row[1:], row[2:])
            }
            rails = np.array([tuple(t) in keys for t in sel])
            if rails.sum() != (12 if contour and stage != "steer" else 15):
                raise ValueError("Incomplete fork rails")
            grid = cells[
                np.isin(cells, rows).all(1) | np.isin(cells, rows[1, 0]).any(1)
            ]
        if gate is not None or stage or rows is not None:
            turns = np.stack([np.roll(grid, 1, 1), grid, np.roll(grid, -1, 1)], axis=-1)
            args = {"rails": rails, "turns": turns.reshape(-1, 3), "contour": contour}
        shift, cost, it = fit(
            points,
            motion,
            sel,
            hinges,
            active,
            target,
            descent,
            gate=gate,
            stage=stage,
            **args,
        )
        points[active] += shift
        return {
            "active": active.tolist(),
            "cost": cost,
            "steps": it,
            "max_mm": float(np.linalg.norm(shift, axis=1).max()),
        }

    for fork in forks:
        side = fork["side"]
        arc, bridge = rim_arcs(initial, triangles, side, stops)
        if hard.intersection(arc[1:-1]) or hard.intersection(bridge[2:4]):
            raise ValueError("Protected return station")
        points[arc[1:-1]] = return_profile(initial[arc], side)[1:-1]
        support = around(arc[1:-1])
        support = support[
            (points[support, 0] * side > 0.01) & (points[support, 1] > -68)
        ]
        patch = np.union1d(support, arc[1:-1])
        touched = np.unique(triangles[np.isin(triangles, patch).any(1)])
        shift, _, _ = polish(
            points,
            initial,
            initial,
            motion,
            cells[np.isin(cells, patch).any(1)],
            paths[np.isin(paths, patch).any(1)],
            support,
            triangles[np.isin(triangles, touched).any(1)],
            hard,
            finish=True,
        )
        points[support] += shift
        rows = fork_rails(cells, paths, fork)
        active = around(rows)
        x, y, z = initial[active].T
        active = active[(x * side > 2) & (y < -62) & (z < 1556)]
        chin = smooth(active, np.zeros_like(points[active]), rows)
        x, y, z = initial[free].T
        x = x * side
        cheek = free[
            (x > 16)
            & (x < 68)
            & (y < -50)
            & (z > 1557)
            & (z < 1604)
            & ((x > 20) | (z > 1561))
            # Keep even the outer derivative samples of the moving cheek fixed.
            & ((x < 55) | (z < 1592))
        ]
        mid = smooth(cheek, cheek_target(points[cheek]))
        mid["inner"] = fair_cheek(
            points, motion, triangles, paths, cheek, side, descent
        )
        (flank,) = [f for f in flanks if points[f["nodes"][1], 0] * side > 0]
        active, contour, update_contour = outline(
            points, motion, triangles, cells, free, hard, flank, side
        )
        jaw = smooth(active, np.zeros_like(points[active]), rows, contour)
        if jaw["max_mm"] > 0.5:
            raise ValueError("Excessive jaw projection correction")
        transition = refine(
            points, cells, free, flank, rows, chin, jaw, smooth, side, update_contour
        )
        points[bridge[2:4]] = bridge_profile(initial[bridge])
        changes.append(
            {
                "side": side,
                "arc": arc.tolist(),
                "bridge": bridge.tolist(),
                "transition": transition,
                "support": support.tolist(),
                "chin": chin,
                "outline": jaw,
                "cheek": mid,
            }
        )
    bands["balance"] = balance(initial, points, changes, hard)
    bands["profile"] = changes
    return np.flatnonzero(np.any(initial != points, axis=1)).tolist()
