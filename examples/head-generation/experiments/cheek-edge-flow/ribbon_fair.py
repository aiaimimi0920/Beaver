"""Coupled course and wale fit, including the two sides of each tagged cheek rail."""


def ribbon_fair(points, grid, plans, free, project, network, descent):
    import numpy as np

    # A crease is a guide, not a break in the parameterization. Only walk
    # actual opposite edges. Do not invent a nearest continuation at a pole.
    through, pairs = network(grid.tolist())
    through = np.asarray(through)
    keep = np.isin(through, free).any(1)
    local = np.full(len(through), -1)
    local[keep] = np.arange(keep.sum())
    pairs = np.asarray(pairs)
    pairs = pairs[keep[pairs[:, :2]].all(1)]
    a, b, c = through[keep].T
    # Along each curve also penalize sudden changes of curvature.
    edges = {(i, y): k for k, (x, y, z) in enumerate(zip(a, b, c)) for i in (x, z)}
    run = [
        (k, edges[y, i])
        for k, (x, y, z) in enumerate(zip(a, b, c))
        for i in (x, z)
        if (y, i) in edges and k < edges[y, i]
    ]
    across = local[pairs[:, :2]]
    links = np.vstack((across, run))
    l, r = links.T
    weights = np.where(np.arange(len(l)) < len(across), 0.38, 0.64)[:, None]

    def scatter(indices, v, n):
        return np.stack(
            [np.bincount(indices, values, minlength=n) for values in v.T], axis=1
        )

    def norm(v):
        return np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-8)

    def dot(u, v):
        return np.sum(u * v, axis=-1, keepdims=True)

    def tangent(g, u):
        return g - dot(g, u) * u

    # A gentle spatial bend can still reverse direction when the jaw
    # rolls away from the viewer. Fit its side projection simultaneously,
    # never as a correction to the baked geometry.
    side = points[b, 2] < 1618
    x0, x1, x2 = a[side], b[side], c[side]
    side_ids = np.r_[x0, x1, x2]
    # Share the turn between successive stations AND their parallel
    # neighbours in profile. A single tight bend must not take all the roll.
    reverse = np.full(len(a), -1)
    reverse[side] = np.arange(side.sum())
    inside = side[l] & side[r]
    k1, k2 = reverse[l[inside]], reverse[r[inside]]
    spatial = weights[inside] * 1.5

    def profile(p, grad):
        yz = p[:, 1:]
        e, f = yz[x1] - yz[x0], yz[x2] - yz[x1]
        h, k = norm(e), norm(f)
        u, v = e / h, f / k
        bend = v - u
        sq = dot(bend, bend)
        force = (1 + 7.2 * sq) * bend * 6
        difference = bend[k1] - bend[k2]
        pull = spatial * difference
        force += 2 * (scatter(k1, pull, len(bend)) - scatter(k2, pull, len(bend)))
        g, j = tangent(force, u) / h, tangent(force, v) / k
        grad[:, 1:] += scatter(side_ids, np.vstack((g, -g - j, j)), len(p))
        return 6 * np.sum(sq * (0.5 + 1.8 * sq)) + np.sum(pull * difference)

    def courses(p):
        e, f = p[b] - p[a], p[c] - p[b]
        h, k = norm(e), norm(f)
        u, v = e / h, f / k
        bend = v - u
        pitch = np.log(k / h)
        sq = dot(bend, bend)
        loss = np.sum(sq * (1 + 0.22 * sq) + 0.23 * pitch**2)
        grad = bend * (2 + 0.88 * sq)
        shear = bend[l] - bend[r]
        force = weights * shear
        loss += np.sum(shear * force)
        grad += 2 * (scatter(l, force, len(a)) - scatter(r, force, len(a)))
        g = (tangent(grad, u) + 0.46 * pitch * u) / h
        j = (tangent(grad, v) + 0.46 * pitch * v) / k
        grad = scatter(np.r_[a, b, c], np.vstack((g, -g - j, j)), len(p))
        return loss + profile(p, grad), grad

    # Signed corner sine, not unsigned area or a favourable export diagonal.
    cells = grid[np.isin(grid, free).any(1)]
    e = np.roll(points[cells], -1, 1) - points[cells]
    normal = np.cross(np.roll(e, 1, 1), e).mean(1)
    normal /= norm(normal)
    corner = cells.ravel()
    left = np.roll(cells, 1, 1).ravel()
    right = np.roll(cells, -1, 1).ravel()
    plane = np.repeat(normal, 4, 0)

    def clearance(p):
        e, f = p[corner] - p[left], p[right] - p[corner]
        h, k = norm(e), norm(f)
        u, v = e / h, f / k
        sine = dot(np.cross(u, v), plane)
        slack = np.minimum(sine - 0.71, 0)
        breach = np.minimum(sine - 0.40, 0)
        cost = np.sum(0.9 * slack**2 + 18 * breach**2)
        scale = 1.8 * slack + 36 * breach
        g = tangent(scale * np.cross(v, plane), u) / h
        j = tangent(scale * np.cross(plane, u), v) / k
        return cost, scatter(
            np.r_[left, corner, right], np.vstack((-g, g - j, j)), len(p)
        )

    p = points.copy()
    # A horizontal front camera should read one quiet arch. The end of
    # each row still drops into the temporal line rather than a flat shelf.
    ridge = np.vstack(
        [np.asarray(a.rows)[:-1, 1:-1] for a in plans if a.name == "forehead"]
    )
    u = np.arange(1, 22) / 22
    levels = []
    for cap in (p for p in plans if p.name == "forehead"):
        mid, outer = points[cap.center[:-1], 2:3], points[cap.outer[:-1], 2:3]
        levels.append(mid + (outer - mid) * u**4.3 + 0.9 * np.sin(np.pi * u) ** 2)
    levels = np.vstack(levels)
    orbit = np.isin(free, [i for a in plans if a.name == "orbit" for i in a.orbit])
    wide = p[free, 2] > 1660
    hold = np.where(wide, 0.00055, np.where(orbit, 0.035, 0.0025))[:, None]
    cost = []
    for steps in (160, 110, 75):
        target, normals = project(p[free])
        weight = np.where(wide, 0.38, 1.8)[:, None]
        start = p[free].copy()

        def objective(x, start=start, target=target, normals=normals, weight=weight):
            p[free] = start + x
            value, g = courses(p)
            fee, h = clearance(p)
            step = p[free] - points[free]
            lift = dot(p[free] - target, normals)
            penalty = np.sum(hold * step**2) + np.sum(weight * lift**2)
            grad = g[free] + h[free] + 2 * (hold * step + weight * lift * normals)
            mismatch = p[ridge, 2] - levels
            penalty += 0.012 * np.sum(mismatch**2)
            grad[np.searchsorted(free, ridge), 2] += 0.024 * mismatch
            return value + fee + penalty, grad

        shift, bounds, _ = descent(objective, start.shape, steps)
        p[free] = start + shift
        cost.append(bounds)
    return p, cost
