"""Join the three chin rails to their moving cheek support, in millimetres."""


def entry_lattice(sleeve, cells, follow, hard):
    """Trace three real through-lines and one row above, including the two poles."""
    from itertools import pairwise

    import numpy as np

    rows = np.asarray(sleeve["rails"])
    if rows.shape != (3, 11) or not set(rows[:, -1]) <= hard:
        raise ValueError("Missing chin entry rails")
    for row in rows:
        if any(follow(a, b) != c for a, b, c in zip(row, row[1:], row[2:])):
            raise ValueError("Broken chin entry rail")
    front = rows[:, 1:6]
    if any(follow(i, j) != k for i, j, k in front.T):
        raise ValueError("Broken chin entry post")
    above = [follow(j, i) for i, j, _ in front.T]
    block = np.vstack([above, front])
    inside, rim = set(sleeve["inside"]), set(sleeve["rim"])
    if (
        len(set(block.flat)) != 20
        or (hard | inside | rim).intersection(block[:, 0])
        or not set(block[:, 1]) <= rim
        or not set(block[:, 2:].flat) <= inside
        or hard.intersection(set(block.flat) | inside)
    ):
        raise ValueError("Protected chin entry")
    # At a pole the edge still bounds a real cell, but has no unique continuation.
    known = set(map(frozenset, cells))
    for upper, lower in pairwise(block):
        for i in range(4):
            if frozenset((*upper[i : i + 2], *lower[i : i + 2])) not in known:
                raise ValueError("Missing chin entry cell")
    return block


def entry_measures(points, motion, rows):
    """Evaluate the float32 relative shape, not idealized handle endpoints."""
    import numpy as np

    p, d = [(v[rows] / 1000).astype(np.float32) for v in (points, motion)]
    state = p.astype(float) + np.linspace(0, 1, 17)[:, None, None, None] * ((p + d) - p)
    delta = np.diff(state, axis=2)
    a, b = delta[:, :, :-1], delta[:, :, 1:]
    turn = np.degrees(
        np.arctan2(np.linalg.norm(np.cross(a, b), axis=-1), (a * b).sum(-1))
    )
    gap = np.linalg.norm(np.diff(state, axis=1), axis=-1) * 1000
    return turn, abs(np.diff(gap, axis=2)).max()


def ease_chin_entry(
    points, motion, skin, cells, paths, bands, blink, weights, routes, shape
):
    """A rest cage and two speech drivers; the disk interior stays harmonic."""
    import numpy as np

    # Relative edits on the three rails in order, then on the cheek row above.
    # Only the two perimeter points on the same post drive the expression.
    rest = np.array(
        [
            [-0.0343103, -0.0022371, 0.0128111],
            [0.0304045, -0.0145393, 0.0654268],
            [-0.0987849, -0.0343329, 0.0792248],
            [-0.0263505, -0.0250484, 0.0145445],
            [0.0002282, -0.0017782, 0.0083980],
            [-0.0305556, -0.0032481, 0.0110300],
            [-0.0367938, 0.0027758, 0.0315860],
            [-0.0379455, -0.0160406, 0.0071966],
            [0.0672993, -0.0434195, -0.0560859],
            [-0.0224625, -0.0161852, 0.0133866],
            [-0.0312686, 0.0235318, 0.0009787],
            [-0.0328244, 0.0176643, 0.0076905],
            [-0.0012886, -0.0025075, -0.0425613],
            [0.0989940, -0.0287480, -0.0891554],
            [0.0358043, -0.0204683, -0.0421159],
            [-0.0054522, 0.0228728, 0.0060668],
            [0.0284562, -0.0209996, 0.0738695],
            [-0.0530318, -0.0171037, 0.0558942],
            [-0.0676194, 0.0201569, -0.0468613],
            [-0.0370393, 0.0250361, -0.0350144],
        ]
    )
    speech = np.array(
        [
            [-0.085642, 0.085236, -0.092800],
            [-0.049140, 0.082866, -0.147599],
        ]
    )
    follow = routes(paths)
    hard = set(bands["hard"])
    trial, delta = points.copy(), motion.copy()
    moved, keyed, reports = set(), set(), []
    for side in (-1, 1):
        (sleeve,) = [row for row in bands["sleeves"] if row["side"] == side]
        rows = np.asarray(sleeve["rails"])
        grid = entry_lattice(sleeve, cells, follow, hard)
        base = grid[[1, 2, 3, 0]].ravel()
        drivers = grid[[1, 0], 1]
        inside = np.asarray(sleeve["inside"])
        rim, w = weights(np.asarray(sleeve["cells"]), inside)
        if set(rim) != set(sleeve["rim"]) or not set(drivers) <= set(rim):
            raise ValueError("Unexpected chin entry boundary")
        active = np.union1d(base, inside)
        if np.any(points[active, 0] * side <= 0):
            raise ValueError("Chin entry crossed the midline")
        local = cells[np.isin(cells, active).any(1)]
        touched = skin[np.isin(skin, active).any(1)]
        owners = list(map(set, local))
        if any(sum(set(t) <= q for q in owners) != 1 for t in touched):
            raise ValueError("Unpaired chin entry triangle")
        sign = [-side, 1, 1]
        trial[base] = shape(points[base], motion[base], rest * sign)
        if any(abs(blink(x)) > 1e-8 for p in (points, trial) for x in p[active]):
            raise ValueError("Chin entry reached the blink field")
        # Lift the *change* from the rim. Do not copy a donor key, recalculate
        # lip motion, or replace the asymmetric rest shape with a reflection.
        keys = np.r_[drivers, inside]
        offsets = speech * sign
        handles = np.vstack([offsets, w[:, np.searchsorted(rim, drivers)] @ offsets])
        raw, step = [(v[keys] / 1000).astype(np.float32) for v in (points, motion)]
        delta[keys] = ((raw + step) - raw).astype(float) * 1000 + handles
        (a, old_gap), (b, new_gap) = (
            entry_measures(p, m, rows) for p, m in ((points, motion), (trial, delta))
        )
        start, end = b[[0, -1], 0, 1]
        if not (
            start < a[0, 0, 1] - 0.8
            and end > a[-1, 0, 1] + 1.9
            and (np.diff(b[:, 0, 1]) < 0).all()
            and b.max() < 8.3
            and new_gap < old_gap
            and np.linalg.norm(trial[base] - points[base], axis=1).max() < 0.16
            and np.linalg.norm(handles, axis=1).max() < 0.20
        ):
            raise ValueError("Unstable chin entry")
        reports.append(
            {
                "side": side,
                "grid": grid.tolist(),
                "drivers": drivers.tolist(),
                "speech_mm": offsets.tolist(),
                "turn_deg": [a[[0, -1], 0, 1].tolist(), [float(start), float(end)]],
                "gap_step_mm": [float(old_gap), float(new_gap)],
            }
        )
        moved.update(base.tolist())
        keyed.update(keys.tolist())
    if len(moved) != 40 or len(keyed) != 54:
        raise ValueError("Overlapping chin entries")
    i, j = sorted(moved), sorted(keyed)
    points[i], motion[j] = trial[i], delta[j]
    bands["chin_entry"] = reports
    return moved, keyed
