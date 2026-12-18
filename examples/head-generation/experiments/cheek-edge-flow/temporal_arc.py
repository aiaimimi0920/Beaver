"""Couple the moving upper eyelid and the static temple without moving the lash line."""


def temporal_chart(orbit, index, follow, hard, lower, step):
    """Walk back from the old four-ray canthus. No vertex numbers in the plan."""
    import numpy as np

    rays = index[orbit["canthus"]["rays"]]
    if rays.shape != (5, 7) or rays.min() < 0:
        raise ValueError("Missing canthus rays")
    # Use the original strip as a second, independent orientation witness.
    rows = rays[3::-1, 1:5].tolist()
    if not np.array_equal(rows[-1:-3:-1], index[orbit["strip"][:2]]):
        raise ValueError("Reversed temporal crossing")
    for _ in range(10):
        rows.append([follow(a, b) for a, b in zip(*rows[-2:], strict=True)])
    extended = []
    for a, b, c, d in rows:
        if (follow(a, b), follow(b, c)) != (c, d):
            raise ValueError("Broken temple ray")
        e = follow(c, d)
        extended.append([follow(b, a), a, b, c, d, e, follow(d, e)])
    table = np.array(extended)
    for line in table[:, 1:6].T:
        if any(follow(a, b) != c for a, b, c in zip(line, line[1:], line[2:])):
            raise ValueError("Broken temporal arc")
    grid = table[4:11, 2:6]
    old, medial = orbit["blink"]["upper"]
    upper = index[old["active"]]
    expected = np.r_[table[6:8, 2], table[8:13, 2:4].ravel()]
    protected = np.r_[
        index[orbit["locked"]], index[medial["active"]], lower, np.ravel(step)
    ]
    if (
        not np.array_equal(table[:4], rays[3::-1])
        or not np.array_equal(np.sort(upper), np.sort(expected))
        or not np.array_equal(
            np.sort(index[orbit["canthus"]["active"]]), np.sort(table[:4, 2:6].ravel())
        )
        or np.unique(table).size != table.size
        or hard.intersection(table.flat) != set(np.r_[table[:, 0], table[:7, 6]])
        or np.isin(grid, protected).any()
    ):
        raise ValueError("Overlapping or unprotected temporal ports")
    return grid, table, upper


def fit_temporal_arc(points, motion, skin, cells, paths, banks, tools):
    """Four horizontal strips and seven crossing rays, jointly at both key endpoints."""
    import numpy as np

    stencil, links, profile, terms, windows, solve, descent, directions = tools
    grid, table, _ = banks
    ids = grid.ravel()
    moving = np.linalg.norm(motion[ids], axis=1) > 0.001
    if moving.sum() != 11 or (motion[ids[moving], 2] >= 0).any():
        raise ValueError("Unexpected upper blink handles")
    groups, domains, sample = stencil(
        points,
        motion,
        skin,
        cells,
        paths,
        ids,
        links,
        lambda *a, **kw: profile(*a, gauge=True, **kw),
        (0, 1 / 64, 0.125, 0.17, 0.245, 0.32, 0.39, 0.5, 0.63, 0.72, 0.83, 1),
    )
    t, measure, support, norm = sample
    old = measure(np.zeros((2, len(ids), 3)))
    bounds, zones, exits = terms(sample, groups, banks, old, points, motion, paths)
    index = np.full(len(points), -1)
    index[ids] = domains[-1]
    h = np.array([0, 0.25, 0.5, 0.75, 1])[:, None, None]
    rows = table[1:13, 2:6].T
    seq, arc = windows(points, motion, h, ids, (rows, table[4:11]), spans=(2, 4, 6, 8))
    before = arc(np.zeros((len(h), len(ids), 3)))
    horizontal = np.arange(len(seq)) < len(rows)

    # The old canthus shares only part of its support with this solve.
    # Constrain the sum of squares on the affected stations. Its single
    # sparse domain must contain every variable in either mean.
    def rms(values, mask):
        a = np.degrees(2 * np.arcsin(np.radians(values[:, mask]) / 2))
        return np.sqrt(np.mean(a * a, axis=1))

    corner = np.unique(np.r_[groups[0][exits[0]].ravel(), groups[3][exits[3]].ravel()])
    turn = rms(old[0], exits[0])
    fold = rms(old[1], exits[3])

    def residual(x, polish):
        x = x.copy()
        x[1, ~moving] = 0
        values = measure(x)
        out = [[] for _ in range(5)]
        soft = 0.27 if polish else 1
        for j, k in enumerate(zones):
            for bound, cost, late in bounds[j]:
                gain = (1 if polish else 0.12) if late else soft
                out[k].append(((values[j] - bound) * cost * gain).ravel())
        delta = x[0] + t * x[1]
        rates, blink = norm(delta), norm(x[1])
        out[4] = [
            ((abs((support * delta).sum(-1)) - 0.019) * 11200).ravel(),
            ((rates - 0.63) * 900).ravel(),
            (blink - 0.24) * 1840,
            (rates * 15).ravel(),
            blink * 40,
            (motion[ids, 2] + x[1, :, 2] + 0.018) * 2990,
        ]
        change = arc(x[0] + h * x[1]) - before
        target = (change + np.where(horizontal, 5.5, 1.15)) * np.where(
            horizontal, 170, 152
        )
        limit = (change + np.where(horizontal, 2, 0.29)) * np.where(
            horizontal, 770, 2450
        )
        old_corner = np.r_[
            rms(values[0], exits[0]) - turn + 0.03,
            rms(values[1], exits[3]) - fold + 0.03,
        ]
        return [np.concatenate(r) for r in out] + [
            np.r_[target.ravel() * soft, limit.ravel()],
            old_corner * 9900,
        ]

    x = solve(
        residual,
        domains[-1],
        (*domains, index[seq], index[corner][None]),
        descent,
        directions,
        22,
        moving=moving,
    )
    x[1, ~moving] = 0
    if (
        not np.isfinite(x).all()
        or not (arc(x[0] + h * x[1]) < before).all()
        or any(
            (a.max(1) > b.max(1) + 1e-7).any()
            for a, b in zip(measure(x)[:5], old[:5], strict=True)
        )
    ):
        raise ValueError("Unstable temporal redistribution")
    return x
