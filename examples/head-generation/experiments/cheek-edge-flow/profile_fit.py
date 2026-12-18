"""Coupled transverse/longitudinal correction for the authored face, in mm."""


def fair_profile(
    points,
    motion,
    paths,
    pairs,
    active,
    target,
    descent,
    *,
    rails=None,
    turns=None,
    contour=None,
    gate=None,
    stage=None,
):
    """Match the broad cheek volume or a fork ribbon without straightening the pole."""
    import numpy as np

    # Do not let a narrow corner pay for the turn of an adjacent rail.
    steer = stage == "steer"
    underside = stage == "underside"
    exit_turn = stage == "exit"
    finish = stage in ("settle", "underside", "exit")
    count = len(paths)
    if rails is not None:
        weight, slack, guard, steep, pt, lights = 4200, 0.002, 80, 0.021, 0.16, 2
        if contour or underside:
            weight, slack, guard, steep, pt, lights = 4800, 0.0017, 1300, 0.013, 0.40, 3
        paths = np.vstack((paths, turns))
    else:
        weight, slack, guard, steep, pt, lights = 1950, 0.004, 180, 0.026, 0.40, 6
    # Condense the local graph once, never change the indices of the actual mesh.
    nodes = np.unique(np.concatenate([paths.ravel(), pairs.ravel()]))
    keep = np.searchsorted(nodes, active)
    if not np.isin(active, nodes).all():
        raise ValueError("Isolated profile station")
    a, b, c = np.searchsorted(nodes, paths).T
    tri, links = np.unique(pairs.reshape(-1, 3), axis=0, return_inverse=True)
    links = links.reshape(-1, 2)
    u, v, w = np.searchsorted(nodes, tri).T
    i, j = links.T
    samples = points[nodes] + np.linspace(0, 1, 5)[:, None, None] * motion[nodes]
    projected = contour(nodes, samples) if contour else None

    def dot(x, y):
        return np.sum(x * y, axis=-1, keepdims=True)

    def norm(x):
        return np.sqrt(dot(x, x) + 1.0e-16)

    def scatter(k, x):
        return np.stack(
            [np.bincount(k, row, minlength=len(nodes)) for row in x.sum(0).T], axis=-1
        )

    def chords(p):
        return p[:, b] - p[:, a], p[:, c] - p[:, b]

    def normal(p):
        h, g = p[:, v] - p[:, u], p[:, w] - p[:, u]
        d = np.cross(h, g)
        return h, g, d, d / norm(d)

    left, right = chords(samples)
    base = norm(left / norm(left) - right / norm(right))
    # Hold the outside ring of each new solve to the shape at its entrance.
    # Small existing bends have very little room for a direction change.
    scale, steps = 1, 580 if projected else 340
    bounds = (0.488, 1.93)
    spacing_limit = 0.042
    if finish:
        # The silhouette is already fitted. Do not trade its rail bends for
        # a smoother triangle fan. Scale the steep barrier for the line search.
        stiffness, margin, scale, steps = 350000, 0.00001, 0.03, 340
        if underside:
            stiffness = 500000 * np.where(base < 0.075, 10, 1)
            margin, scale, steps = 0.00005, 0.002, 520
            bounds, spacing_limit = (0.69, 1.865), 0.065
        if exit_turn:
            stiffness, scale, steps = 12000000, 0.0007, 620
            # The outgoing chord is twice the cosine of half the internal
            # angle. A straight run is not an excuse for a nearly flat quad.
            bounds = (0.915, 1.76)
            # Slide stations along the skin, not through the profile. Use
            # each pose's own tangent plane and only adjacent skin triangles.
            directions = np.zeros_like(samples)
            for frame, normals in zip(directions, normal(samples)[-1], strict=True):
                for indices in (u, v, w):
                    np.add.at(frame, indices, normals)
            directions = directions[:, keep]
            directions /= norm(directions)
    elif steer:
        bounds, weight = (0.73, 1.88), 960
        margin = 0.001
        # Also protect the medium bends of the cross-runs behind the pole.
        # Otherwise a sharper exit can borrow its turn from the next row.
        stiffness = 64000 * np.where(base < 0.13, 12, np.where(base < 0.43, 7, 1))
        takeoff = 23000 * (base > 1.3) + 540 * ((base > 0.245) & (base < 1.3))
    elif gate is not None:
        margin = 0.0004
        at_gate = np.isin(paths, gate).any(1)
        stiffness = np.where(at_gate, 64000, 4400)[None, :, None]
    pitch = np.log(norm(left) / norm(right))
    *_, axis = normal(samples[[0, -1]])
    rise = norm(axis[:, i] - axis[:, j])
    safe = 1 / (1 + (rise / 0.42) ** 6)
    if finish:
        pt, light, low, fall = 4, 5000, 0.125, 0.028
        if underside:
            pt, light, low, fall = 6, 3200, 0.14, 0.018
        if exit_turn:
            pt, light, low = 5, 4400, 0.14
        lights = light / (1 + (rise / 0.17) ** 6)
        floor = np.maximum(low, rise - fall)
    else:
        floor = np.maximum(0.135, rise - 0.035)
    if rails is None:
        level = np.maximum(base - 0.065, 0.265)
        strength = 3 / (1 + (base / 1.9) ** 4)
    elif underside or exit_turn:
        # Only pull on already steep continuation paths; the quad's
        # internal corners have their own bounds and are never straightened.
        threshold, gain, peak, boost, drop = (
            (0.29, 1060, 1.10, 2, 0.36) if underside else (0.66, 300, 1.3, 485, 0.30)
        )
        strength = gain * np.clip((base - threshold) / 0.28, 0, 1)
        strength[:, count:] = 0
        strength[base > peak] *= boost
        level = np.maximum(threshold, base - drop)
    else:
        # A tangent chord of .122 corresponds to a seven degree turn.
        level = 0.122
        strength = np.zeros((len(paths), 1))
        strength[:count, 0] = 650 * rails
        if projected and not finish:
            # Take pressure off the steep turn immediately after the fork,
            # but keep it in the same station set as the transverse rails.
            steep_turn = base > 1
            level = np.where(steep_turn, np.maximum(0.84, base - 0.17), level)
            strength = np.where(steep_turn, 90, strength)
            strength[:, count:] = 0

    # The displacement is shared by every pose. The motion keys are not variables.
    shape = np.zeros_like(points[nodes])

    def objective(x):
        shape[keep] = x
        err = x - target
        cost = pt * np.sum(err**2)
        p = samples + shape
        left, right = chords(p)
        dl, dr = norm(left), norm(right)
        left, right = left / dl, right / dr
        d = left - right
        size = norm(d)
        exceed = np.maximum(size - base - slack / (1 + (base / 0.35) ** 4), 0)
        # For corner triples this bounds INTERNAL angles instead of rail bends.
        exceed[:, count:] = size[:, count:] - np.clip(size[:, count:], *bounds)
        extra = np.maximum(size - level, 0)
        ratio = np.log(dl / dr)
        dp = ratio - pitch
        cost += (
            weight * np.sum(exceed**2)
            + np.sum(strength * extra**2)
            + 0.5 * np.sum(dp**2)
        )
        if projected or underside:
            spacing = dp - np.clip(dp, -spacing_limit, spacing_limit)
            cost += 90 * np.sum(spacing**2)
            dp = dp + 180 * spacing
        if exit_turn:
            # Bound actual along-rail spacing, not just its change. Adjacent
            # sides of a single cell need not have the same lengths.
            crowded = ratio - np.clip(ratio, -np.log(2), np.log(2))
            crowded[:, count:] = 0
            cost += 9000 * np.sum(crowded**2)
            dp += 18000 * crowded
        bend = weight * exceed + strength * extra
        if finish or steer or gate is not None:
            over = np.maximum(size - base - margin, 0)
            over[:, count:] = 0
            cost += np.sum(stiffness * over**2)
            bend += stiffness * over
        if steer:
            # The next edge after the last upper station dives under the
            # chin. Share a small part of that turn, never straighten the pole.
            over = np.maximum(size - base + 0.087, 0)
            over[:, count:] = 0
            cost += np.sum(takeoff * over**2)
            bend += takeoff * over
        gb = bend * d / size
        gl = (gb + left * (0.5 * dp - dot(left, gb))) / dl
        gr = (-gb + right * (dot(right, gb) - 0.5 * dp)) / dr
        g = scatter(a, -gl) + scatter(b, gl - gr) + scatter(c, gr)

        # Check both sides of each real triangulation hinge, including exits
        # at the support boundary. Never smooth through an authored crease.
        h, k, d, axis = normal(p[[0, -1]])
        jump = axis[:, i] - axis[:, j]
        size = norm(jump)
        surge = np.maximum(size - rise - steep * safe - 0.001, 0)
        short = np.maximum(size - floor, 0)
        cost += (
            0.065 * np.sum(safe * jump**2)
            + guard * np.sum(surge**2)
            + (np.sum(lights * short**2) if finish else lights * np.sum(short**2))
        )
        dj = (0.065 * safe + (guard * surge + lights * short) / size) * jump
        da = np.zeros_like(axis)
        for t in (0, 1):
            np.add.at(da[t], i, dj[t])
            np.add.at(da[t], j, -dj[t])
        dn = (da - axis * dot(da, axis)) / norm(d)
        gh, gk = np.cross(k, dn), np.cross(dn, h)
        g += scatter(v, gh) + scatter(w, gk) - scatter(u, gh + gk)
        if stage == "settle":
            hold = np.zeros_like(g)
            cost += 7.5 * projected(p, hold)
            g += 7.5 * hold
        elif projected:
            cost += projected(p, g)
        if exit_turn:
            depth = dot(directions, x)
            cost += 4300 * np.sum(depth**2)
            g[keep] += 4300 * (depth * directions).sum(0)
        if steer or underside or exit_turn:
            cap, penalty = (1.91, 450) if steer else (2, 1800)
            if exit_turn:
                cap, penalty = 1.72, 27500
            distance = norm(x)
            spill = np.maximum(distance - cap, 0)
            cost += penalty * np.sum(spill**2)
            g[keep] += penalty * spill * x / distance
        return scale * cost, 2 * scale * (g[keep] + pt * err)

    return descent(objective, target.shape, steps)
