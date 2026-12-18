"""Couple the two free upper-lid rails in the blink key, never the open cage."""


def upper_lid_rows(orbit, paths, hard):
    """Walk back around the eye, stopping short of the medial pole."""
    import numpy as np

    follow = {}
    for i, j, k in paths:
        for a, b in ((i, k), (k, i)):
            if follow.setdefault((a, j), b) != b:
                raise ValueError("Ambiguous upper lid continuation")
    seed = np.asarray(orbit["strip"])[1::-1, :3]
    if seed.shape != (2, 3):
        raise ValueError("Missing upper lid seed")
    rows = seed.tolist()
    for _ in range(25):
        pairs = list(zip(*rows[-2:]))
        if not all(edge in follow for edge in pairs):
            raise ValueError("Broken upper lid continuation")
        rows.append([follow[edge] for edge in pairs])
    if any(follow.get((i, j)) != k for i, j, k in rows):
        raise ValueError("Lost crossing upper lid rail")
    table = np.asarray(rows)
    if np.unique(table).size != table.size or hard.intersection(table.flat):
        raise ValueError("Overlapping or protected upper lid")
    return table


def lid_frames(q):
    """A diagonal basis spans the bilinear center. Also keep every corner."""
    import numpy as np

    a, b, c, d = np.moveaxis(q, 1, 0)
    center = np.stack((a - c, b - d), -1)
    edges = np.stack((np.roll(q, -1, 1) - q, np.roll(q, 1, 1) - q), -1)
    return np.concatenate((center[:, None], edges), 1)


def lid_end(points, motion, free, goals, paths, cells, pairs, step, descent):
    """Fit one end including its fixed neighbours, in mm in the shape key."""
    import numpy as np

    def norm(v):
        return np.linalg.norm(v, axis=-1)

    def angle(a, b):
        return np.degrees(np.arctan2(norm(np.cross(a, b)), (a * b).sum(-1)))

    # At partial closure the maximum strain can switch to another cell.
    phase = np.array([0.0625, 0.25, 0.375, 0.4375, 0.5, 0.625, 0.75, 1.0])
    inverse = np.linalg.inv(np.linalg.qr(lid_frames(points[cells]))[1])
    lengths = norm(np.diff(points[paths], axis=1))
    index = {
        (a, j, b): i for i, (l, j, r) in enumerate(paths) for a, b in ((l, r), (r, l))
    }
    if not all(tuple(row) in index for row in goals):
        raise ValueError("Missing upper lid turn")
    focus = [index[tuple(row)] for row in goals]

    def measure(x):
        field = motion.copy()
        field[free] += x.reshape(-1, 3)
        p = points + phase[:, None, None] * field
        left, right = np.moveaxis(np.diff(p[:, paths], axis=2), 2, 0)
        gap = np.stack([norm(left), norm(right)], 2)
        a, b, c = np.moveaxis(p[:, pairs], 3, 0)
        fold = angle(*np.moveaxis(np.cross(b - a, c - a), 2, 0))
        q = p[:, cells].reshape(-1, 4, 3)
        frames = lid_frames(q).reshape(len(phase), len(cells), 5, 3, 2)
        sigma = np.linalg.svd(frames @ inverse, compute_uv=False)
        u, v = np.moveaxis(frames[:, :, 1:], -1, 0)
        cross = np.cross(u, v)
        mean = cross.sum(2, keepdims=True)
        sine = (cross * (mean / norm(mean)[..., None])).sum(-1) / (norm(u) * norm(v))
        # One convention for all bounds: smaller is better.
        return (
            angle(left, right),
            abs(np.log(gap[..., 0] / gap[..., 1])),
            fold,
            -sine,
            -sigma[:, :, 0, 1],
            sigma[:, :, 0, 0],
            -sigma[:, :, 1:, 1],
            sigma[:, :, 1:, 0],
            -gap / lengths,
        )

    def peak(v):
        return v.max(tuple(range(1, v.ndim)), keepdims=True)

    size = 3 * len(free)
    prior = measure(np.zeros(size))
    turn = prior[0]
    t = phase[:, None]
    limit = turn + t * np.where(turn >= 24, 0.22, 0.71)
    aim = [9.0] if len(focus) == 1 else [3.6, 6.6]
    limit[:, focus] = turn[:, focus] - t * aim
    strain = (0.024, 0.45, 0.016, 0.0055, 0.013, 0.007425, 0.015, 0.016)
    bounds = [np.minimum(limit, peak(turn) - t * 0.25)]
    for v, margin in zip(prior[1:], strain, strict=True):
        bounds.append(v + (t if v.ndim == 2 else t[..., None]) * margin)
    steer = np.where(np.isin(np.arange(turn.shape[1]), focus), 1.2, 10)
    weights = (steer, 88, 2.1, 120, 181, 108, 124, 70, 100)
    # Guard the worst station independently of the per-vertex allowances.
    slack = (0.15, 0.003, 0.18, 0.002, 0.0016, 0.002, 0.002, 0.0016, 0.002)
    guards = (1.5, 260, 3, 265, 356, 575, 330, 610, 260)

    def residual(x):
        result = []
        for i, (v, base) in enumerate(zip(measure(x), prior, strict=True)):
            w = t if v.ndim == 2 else t[..., None]
            result.append(((v - bounds[i]) / w * weights[i]).ravel())
            target = peak(base) - w * slack[i]
            result.append(((v - target) / w * guards[i] * 4).ravel())
            if i in (4, 5, 6, 7):
                avg = (v - base).reshape(len(t), -1).mean(1)
                result.append(7000 * (avg / phase + 0.00012))
            if i == 2:
                rms = np.sqrt((v**2).mean(1)) - np.sqrt((base**2).mean(1))
                result.append((rms / phase + 0.012) * 60)
        z = x.reshape(-1, 3)
        result.append((norm(z) - 0.125) * 185)
        result.append((motion[free, 2] + z[:, 2]) * 100)
        result.append(abs(x) * 0.97)
        return np.concatenate(result)

    closed = points[free] + motion[free]
    proposal = closed + step(residual, size, descent).reshape(-1, 3)
    fit = (proposal / 1000).astype(np.float32).astype(float) * 1000
    delta = fit - closed
    result = measure(delta)
    if (
        not all(np.isfinite(v).all() for v in result)
        or norm(delta).max() >= 0.14
        or (fit[:, 2] >= points[free, 2]).any()
        or (result[0][:, focus] >= turn[:, focus]).any()
        or any((peak(v) > peak(base)).any() for v, base in zip(result, prior))
        or result[3].max() >= 0
    ):
        raise ValueError("Unstable upper lid relief")
    return delta, [v[-1, focus].tolist() for v in (turn, result[0])]


def upper_lid_offsets(
    points, blink, mouth, orbit, paths, cells, pairs, hard, step, descent
):
    """Return additive offsets in metres, compensating for float32 key storage."""
    import numpy as np

    rows = upper_lid_rows(orbit, paths, hard)
    protected = set(orbit["locked"]) | set(rows[:, 0]) | set(orbit["canthus"]["active"])
    offsets, ends = {}, []
    for span, goals in (
        (rows[3:11], rows[3:6, 1:2].T),
        (rows[16:24], rows[19:22, 1:].T),
    ):
        free = np.asarray([i for i in span[:, 1:].flat if blink(i) < -1e-5], dtype=int)
        if len(free) != 12 or protected.intersection(free):
            raise ValueError("Missing or protected upper lid stations")
        grid = cells[np.isin(cells, free).any(1)]
        edges = paths[np.isin(paths, free).any(1)]
        folds = pairs[np.isin(pairs, free).any((1, 2))]
        ids = np.unique(np.r_[grid.ravel(), edges.ravel(), folds.ravel()])
        p = points[ids]
        neutral = (p / 1000).astype(np.float32)
        opened = ((p + mouth[ids]) / 1000).astype(np.float32)
        if np.min(p[:, 0] * p[0, 0]) <= 0 or not np.array_equal(neutral, opened):
            raise ValueError("Upper lid crosses a mouth or symmetry boundary")
        raw = np.array([blink(i) for i in ids])
        motion = np.zeros_like(p)
        closed = ((p[:, 2] + raw) / 1000).astype(np.float32)
        motion[:, 2] = closed.astype(float) * 1000 - p[:, 2]
        local = [np.searchsorted(ids, x) for x in (free, goals, edges, grid, folds)]
        delta, angles = lid_end(p, motion, *local, step, descent)
        ends.append(
            {
                "active": free.tolist(),
                "goals": goals.tolist(),
                "closed_deg": angles,
                "delta_mm": delta.tolist(),
                "max_mm": float(np.linalg.norm(delta, axis=1).max()),
            }
        )
        correction = delta.copy()
        correction[:, 2] += motion[local[0], 2] - raw[local[0]]
        offsets.update(zip(free.tolist(), (correction / 1000).tolist(), strict=True))
    orbit["blink"]["upper"] = ends
    return offsets
