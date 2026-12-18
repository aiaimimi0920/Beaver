"""Ease the orbital return in the final cage without subdividing the sharpest row."""


def canthus_domain(orbit, paths, hard):
    """Stop at both creases. The fifth row belongs to the moving lower lid."""
    import numpy as np

    follow = {}
    for i, j, k in paths:
        for a, b in ((i, k), (k, i)):
            if follow.setdefault((a, j), b) != b:
                raise ValueError("Ambiguous canthus continuation")

    def extend(pairs):
        if not all(tuple(edge) in follow for edge in pairs):
            raise ValueError("Broken canthus continuation")
        return [follow[i, j] for i, j in pairs]

    block = np.asarray(orbit["strip"])[:5]
    if block.shape != (5, 4):
        raise ValueError("Incomplete orbital strip")
    rows = np.column_stack((extend(block[:, 1::-1]), block))
    for _ in range(2):
        rows = np.column_stack((rows, extend(rows[:, -2:])))
    for i, j, k in zip(rows.T, rows.T[1:], rows.T[2:]):
        if not np.array_equal(extend(np.column_stack((i, j))), k):
            raise ValueError("Discontinuous canthus row")
    free = rows[:4, 2:-1].ravel()
    if (
        np.unique(rows).size != rows.size
        or not set(rows[:, [0, -1]].flat) <= hard
        or (hard | set(orbit["locked"])).intersection(free)
    ):
        raise ValueError("Protected canthus station")
    return rows, free


def canthus_arcs(rows, spans):
    """Equal-length chords at interior knots clamped to valid window centers."""
    import numpy as np

    flat = rows.reshape(-1, rows.shape[-2], 3)
    segments = np.diff(flat, axis=1)
    lengths = np.linalg.norm(segments, axis=-1)
    end = np.cumsum(lengths, axis=1)
    if lengths.min() <= 0 or end[:, -1].min() <= 2 * max(spans):
        raise ValueError("Insufficient orbital arc")
    spans = np.asarray(spans)
    center = np.clip(end[:, :-1, None], spans, end[:, -1:, None] - spans)
    start = end - lengths

    def along(x):
        j = (end[:, None, None] < x[..., None]).sum(-1).clip(max=end.shape[1] - 1)
        ix = np.arange(len(flat))[:, None, None], j
        t = (x - start[ix]) / lengths[ix]
        return flat[ix] + t[..., None] * segments[ix]

    mid = along(center)
    u, v = mid - along(center - spans), along(center + spans) - mid
    sine = np.linalg.norm(np.cross(u, v), axis=-1)
    angle = np.degrees(np.arctan2(sine, (u * v).sum(-1)))
    return angle.max(1).reshape(*rows.shape[:-2], len(spans))


def canthus_strain(q):
    """Track both principal stretches at the return's center and all four corners."""
    import numpy as np

    a, b, c, d = np.moveaxis(q, 1, 0)
    center = np.stack((c - a, d - b), -1)
    edges = np.stack((np.roll(q, -1, 1) - q, np.roll(q, 1, 1) - q), -1)
    frames = np.concatenate((center[:, None], edges), 1)
    # Moving the rest cage changes the reference metric too. Recompute it
    # per trial; the diagonal basis spans the same tangents as the midpoint.
    inverse = np.linalg.inv(np.linalg.qr(frames[0])[1])
    sizes = np.linalg.svd(frames[1:] @ inverse, compute_uv=False)
    mid, tips = sizes[:, 0], sizes[:, 1:]
    return np.column_stack(
        (mid[:, 0], -mid[:, 1], tips[:, :, 0].max(1), -tips[:, :, 1].min(1))
    )


def canthus_step(residual, size, descent):
    """Damped, one-sided linearizations. Accept only real nonlinear decrease."""
    import numpy as np

    offset = np.zeros(size)
    perturb = np.eye(size) * 1e-5

    def energy(x):
        excess = np.maximum(residual(x), 0)
        return excess @ excess + 0.85 * (x @ x)

    def objective(step):
        y = offset + step
        over = np.maximum(base + np.einsum("i,ij->j", step, jac), 0)
        cost = over @ over + 0.85 * (y @ y) + 1.2 * (step @ step)
        grad = np.einsum("ij,j->i", jac, over) + 0.85 * y + 1.2 * step
        return cost * 0.01, 0.02 * grad

    for _ in range(8):
        start = residual(offset)
        take = start > -8
        base = start[take]
        jac = np.stack([(residual(offset + dx)[take] - base) / 1e-5 for dx in perturb])
        step = descent(objective, offset.shape, 450)[0]
        prior = energy(offset)
        for _ in range(10):
            if energy(offset + step) < prior:
                offset += step
                break
            step *= 0.5
        else:
            break
    return offset


def fair_canthus(
    points, motion, triangles, cells, paths, orbit, hard, blink, links, descent
):
    """Relieve three radial bends together, including all crossing stations and folds."""
    import numpy as np

    rows, free = canthus_domain(orbit, paths, hard)

    def moving(p):
        # MouthOpenDelta has a sub-ULP tail even here. Test whether applying
        # it changes the actual shape key, both before and after the solve.
        neutral = (p / 1000).astype(np.float32)
        opened = ((p + motion[free]) / 1000).astype(np.float32)
        return not np.array_equal(neutral, opened) or any(blink(q) for q in p)

    if moving(points[free]):
        raise ValueError("Canthus reaches a moving station")
    network = paths[np.isin(paths, free).any(1)]
    quads = cells[np.isin(cells, free).any(1)]
    touching = np.unique(triangles[np.isin(triangles, free).any(1)])
    faces = triangles[np.isin(triangles, touching).any(1)]
    joints = faces[links(faces, hard).T]
    joints = joints[np.isin(joints, free).any((1, 2))]
    ids = np.unique(np.r_[rows.ravel(), network.ravel(), quads.ravel(), joints.ravel()])
    local, grid, pairs, keep, rays = [
        np.searchsorted(ids, x) for x in (network, quads, joints, free, rows)
    ]
    origin = np.repeat(points[None, ids], 5, axis=0)
    origin[:, :, 2] += np.linspace(0, 1, 5)[:, None] * [blink(p) for p in points[ids]]
    # The first moving row meets the static return on a cell with three
    # pinned corners. It must not be used as slack to straighten the rays.
    joint = rays[[4, 4, 3, 3], [1, 2, 2, 1]]
    if np.isin(grid, joint).all(1).sum() != 1:
        raise ValueError("Missing lower canthus support")

    def norm(v):
        return np.linalg.norm(v, axis=-1)

    def angle(a, b):
        return np.degrees(np.arctan2(norm(np.cross(a, b)), (a * b).sum(-1)))

    def measure(x):
        p = origin.copy()
        p[:, keep] += x.reshape(-1, 3)
        left, right = np.moveaxis(np.diff(p[:, local], axis=2), 2, 0)
        turn = angle(left, right)
        pitch = abs(np.log(norm(left) / norm(right)))
        q = p[:, grid]
        edge = np.roll(q, -1, 2) - q
        length = norm(edge)
        unit = edge / length[..., None]
        n = np.cross(np.roll(edge, 1, 2), edge).sum(2, keepdims=True)
        sine = (np.cross(np.roll(unit, 1, 2), unit) * (n / norm(n)[..., None])).sum(-1)
        a, b, c = np.moveaxis(p[:, pairs], 3, 0)
        hinge = angle(*np.moveaxis(np.cross(b - a, c - a), 2, 0))
        arc = canthus_arcs(p[:, rays[:4]], (1.5, 2, 2.5, 4, 6, 8))
        return turn, pitch, hinge, -sine, -length, canthus_strain(p[:, joint]), arc

    turn, pitch, hinge, skew, short, strain, arc = measure(np.zeros(free.size * 3))
    radial = np.zeros(len(network), int)
    for k in range(1, rows.shape[1] - 1):
        wanted = set(map(frozenset, rows[:, k - 1 : k + 2]))
        radial[[frozenset(t) in wanted for t in network]] = k
    goals = (radial == 2) & np.isin(network[:, 1], rows[1:4, 2])
    if goals.sum() != 3:
        raise ValueError("Lost outer canthus turns")
    # Columns 1 and 3 flank the sharp return. Do not trade a smaller
    # radial turn for a new crease there or on the fixed transverse rails.
    centers = network[:, 1]
    outside = (radial == 0) & ~np.isin(centers, free)
    limits = np.array([0.26, 0.097, 0.14, -0.022, 0.29, 0.23])[radial]
    limits[outside] = 0.085
    limits[(radial == 1) & (centers == rows[3, 1])] = 0.34
    limits[(radial == 0) & np.isin(centers, rows[0])] = 0.19
    limits[(radial == 3) & np.isin(centers, rows[:2, 3])] = 0.063
    bridge = (radial == 0) & (centers == rows[3, 2])
    limits[bridge] = 0.21
    upper = np.minimum(limits, np.where(turn > 29, 0.12, limits))
    for i, ease in enumerate((0.78, 1, 0.55), 1):
        upper[:, goals & (centers == rows[i, 2])] = -1.1 * ease

    def peak(q):
        return q.max(tuple(range(1, q.ndim)), keepdims=True)

    bounds = (
        turn + upper,
        np.minimum(pitch + 0.019, peak(pitch) - 0.001),
        np.minimum(hinge + 0.47, peak(hinge) - 0.605),
        np.minimum(skew + 0.0075, peak(skew) - 0.0008),
        np.minimum(short + 0.11, peak(short) + 0.005),
        strain - np.linspace(0.25, 1, 4)[:, None] * [0.00024, 0.00024, 0, 0.00015],
        arc - 0.048,
    )
    tight = outside | (radial == 1) | (radial == 3)
    steer = np.select([goals, tight, bridge], [1.15, 10, 2], 1)
    weights = (steer, 29, 0.85, 275, 18, [2000, 2000, 500, 2500], 5)

    def residual(x):
        data = measure(x)
        z = data[-1]
        loss = [((v - b) * w).ravel() for v, b, w in zip(data, bounds, weights)]
        loss.append((0.10 + z.mean(1) - arc.mean(1)).ravel() * 1.7)
        loss.append((0.08 + z.max(1) - arc.max(1)).ravel() * 1.8)
        return np.concatenate(loss)

    offset = canthus_step(residual, free.size * 3, descent)
    # Test the float32 positions Blender will actually keep, not just the proposal.
    meters = (points[free] + offset.reshape(-1, 3)) / 1000
    fit = meters.astype(np.float32).astype(float) * 1000
    travel = norm(fit - points[free]).max()
    result = measure(fit - points[free])
    if (
        not all(np.isfinite(v).all() for v in result)
        or travel > 0.1
        or moving(fit)
        or (result[0][:, goals] >= turn[:, goals]).any()
        or result[2].max() >= hinge.max()
        or result[3].max() >= min(0, skew.max())
        or (result[5][:, :2] >= strain[:, :2]).any()
        or result[5][-1, 3] >= strain[-1, 3]
        or (result[-1] >= arc).any()
    ):
        raise ValueError("Unstable canthus return")
    orbit["canthus"] = {
        "rays": rows.tolist(),
        "active": free.tolist(),
        "max_mm": float(travel),
        "peak_deg": [float(q.max()) for q in (turn, result[0])],
        "hinge_deg": [float(q.max()) for q in (hinge, result[2])],
        "closed_stretch": [abs(q[-1]).tolist() for q in (strain, result[5])],
    }
    points[free] = fit
    return free.tolist()
