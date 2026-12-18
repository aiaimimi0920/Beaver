"""Two-pose cheek fitting, in millimetres. No SciPy dependency in Blender."""


def course_directions(free, domains, counts):
    """Batch independent finite differences: no residual sees two vertices of a colour."""
    import numpy as np

    cols = [
        (free[:, None, None] == rows.reshape(len(rows), -1)).any(2) for rows in domains
    ]
    support = np.column_stack(cols)
    adjacent = (support.astype(np.float32) @ support.T) > 0
    size = len(free)
    color = np.full(size, -1)
    for i in np.argsort(-adjacent.sum(1), kind="stable"):
        taken = set(color[adjacent[i]])
        color[i] = next(j for j in range(size) if j not in taken)
    label = 6 * color[None, :, None] + np.arange(6).reshape(2, 1, 3)
    directions = (np.arange(6 * (color.max() + 1))[:, None, None, None] == label) * 1e-5
    # Residuals are grouped by their actual support, in repeated blocks
    # with station or face varying fastest. Expand only structural nonzeros.
    repeated = []
    for col, n in zip(cols, counts, strict=True):
        repeats, extra = divmod(n, col.shape[1])
        if extra:
            raise ValueError("Nonlocal term in sparse cheek fit")
        repeated.append(np.tile(col, (1, repeats)))
    vertex, row = np.where(np.column_stack(repeated))
    hues = (color[vertex, None] * 6 + np.arange(6)).ravel()
    owner = (3 * vertex[:, None] + np.r_[0:3, size * 3 : size * 3 + 3]).ravel()
    return directions, hues, owner, np.repeat(row, 6)


def course_descent(
    measure, free, domains, descent, directions, steps=32, *, moving=None
):
    """Damped, one-sided Gauss-Newton on the rest and speech control together."""
    import numpy as np

    x = np.zeros((2, len(free), 3))
    dirs, hues, owner, row = directions(
        free, domains, [r.size for r in measure(x, False)]
    )
    if moving is not None:
        # A stationary eyelid control still has three free rest coordinates.
        # Drop only colours with no live blink perturbation, preserving the
        # sparse row order and every mixed colour's original direction.
        dirs[:, 1, ~moving] = 0
        active = dirs.any(axis=(1, 2, 3))
        keep = active[hues]
        dirs = dirs[active]
        hues = (np.cumsum(active) - 1)[hues[keep]]
        owner, row = owner[keep], row[keep]

    def energy(q):
        active = np.maximum(q, 0)
        return active @ active

    def linearize(x, residual, r, damping):
        use = r > -19
        base = r[use]
        pick = use[row]
        a = owner[pick]
        b = (np.cumsum(use) - 1)[row[pick]]
        values = np.stack([residual(x + delta)[use] for delta in dirs])
        jac = (values[hues[pick], b] - base[b]) / 1e-5
        keep = abs(jac) > 1e-9
        a, b, jac = a[keep], b[keep], jac[keep]
        scale = 1 / np.sqrt(
            0.003 * np.bincount(a, jac * jac, minlength=x.size) + damping
        )
        scaled = jac * scale[a]

        def objective(y):
            over = np.maximum(
                0, base + np.bincount(b, scaled * y[a], minlength=len(base))
            )
            grad = (
                np.bincount(a, scaled * over[b], minlength=x.size)
                + damping * y * scale**2
            )
            return 0.01 * (
                over @ over + damping * np.sum((y * scale) ** 2)
            ), 0.02 * grad

        y = descent(objective, (x.size,), 96)[0]
        return (scale * y).reshape(x.shape)

    damping = 130.0
    for i in range(steps):
        if i == steps // 2:
            damping = 80.0

        def residual(q, polish=i >= steps // 2):
            return np.concatenate(measure(q, polish))

        r = residual(x)
        prior = energy(r)
        step = linearize(x, residual, r, damping)
        # Re-evaluate the *whole* nonlinear problem, including the constraints
        # that were far from active when the Jacobian was assembled.
        for k in range(10):
            if energy(residual(x + step)) < prior:
                x += step
                factor = 0.63 if k == 0 else (1.0 if k == 1 else 3.2)
                damping = np.clip(damping * factor, 0.9, 3e5)
                break
            step *= 0.5
        else:
            damping *= 4
    return x


def course_measure(
    points,
    motion,
    free,
    paths,
    cells,
    faces,
    pairs,
    old,
    weights,
    *,
    extended=False,
    gauge=None,
):
    """Use the real split for shading, bilinear frames for strain and both rails for turns."""
    import numpy as np

    t = np.asarray(weights, float)[:, None, None]

    def norm(a):
        return np.sqrt((a * a).sum(-1) + 1e-20)

    def unit(a):
        return a / norm(a)[..., None]

    def chord(x, y):
        return np.degrees(norm(unit(x) - unit(y)))

    def tangents(q):
        a, b, c, d = np.moveaxis(q, 2, 0)
        x = np.roll(q, -1, 2) - q
        y = np.roll(q, 1, 2) - q
        return np.concatenate(((c - a)[:, :, None], x), 2), np.concatenate(
            ((d - b)[:, :, None], y), 2
        )

    poses = points + t * motion

    def normals(q):
        out = np.zeros_like(q)
        a, b, c = np.moveaxis(q[old], 1, 0)
        np.add.at(out, old, np.cross(b - a, c - a)[:, None])
        return unit(out[free])

    support = np.stack([normals(v) for v in poses])
    if gauge is not None:
        # The lid meter measures edges incident on the crossing, not the
        # fixed opposite edge of a whole row. True includes the entire cell.
        incident = True
        if gauge is not True:
            live = np.isin(cells, free[gauge])
            incident = live | np.roll(live, -1, 1)

    def measure(x):
        p = poses.copy()
        p[:, free] += x[0] + t * x[1]
        left, right = np.moveaxis(np.diff(p[:, paths], axis=2), 2, 0)
        gap = abs(np.log(norm(left) / norm(right)))
        u, v, w = np.moveaxis(p[:, pairs], 3, 0)
        hinge = chord(*np.moveaxis(np.cross(v - u, w - u), 2, 0))
        q = p[:, cells]
        first, r = tangents(q)
        # Refit the reference metric too. Apply the inverse triangular
        # factor of each rest frame to the same pair of deformed tangents.
        width = norm(first[:1])
        shear = (first[:1] * r[:1]).sum(-1) / width**2
        height = norm(r[:1] - shear[..., None] * first[:1])
        s = first[1:] / width[..., None]
        u = (r[1:] - shear[..., None] * first[1:]) / height[..., None]
        a = (s * s).sum(-1)
        b = (u * u).sum(-1)
        c = (s * u).sum(-1)
        h = np.sqrt((a - b) ** 2 + 4 * c * c + 1e-16)
        lo = np.sqrt((a + b - h) * 0.5)
        hi = np.sqrt((a + b + h) * 0.5)
        cross = np.cross(first[:, :, 1:], r[:, :, 1:])
        length = norm(first[:, :, 1:])
        ratio = np.log(length.max(-1) / length.min(-1))
        sine = (cross * unit(cross.sum(2, keepdims=True))).sum(-1) / (
            length * norm(r[:, :, 1:])
        )
        edge = np.roll(p[:, faces], -1, 2) - p[:, faces]
        tri = chord(edge, -np.roll(edge, 1, 2))
        values = (
            chord(left, right),
            hinge,
            gap,
            ratio,
            -sine.min(-1),
            -lo[:, :, 0],
            -lo[:, :, 1:].min(-1),
            hi.max(-1),
            -tri.min(-1),
            tri.max(-1),
        )
        if extended:
            values += (-length.min(-1), hi[:, :, 0])
        if gauge is not None:
            corners = lo[:, :, 1:]
            relative = np.where(incident, length[1:] / length[:1], 10.0)
            values += (
                -corners.mean(-1),
                -relative.min(-1),
                -corners.transpose(0, 2, 1),
            )
        return values

    return t, measure, support, norm


def course_fit(
    points,
    motion,
    free,
    paths,
    cells,
    faces,
    pairs,
    old,
    inner,
    rim,
    masks,
    core,
    descent,
    solver,
    profile,
):
    import numpy as np

    t, measure, support, norm = profile(
        points, motion, free, paths, cells, faces, pairs, old, (0, 1 / 3, 2 / 3, 1)
    )
    # Scaled tangent / hinge chords, log pitch and aspect, negative signed
    # clearance, center and corner compression, peak extension, and the two
    # triangle angle chords. Relative limits apply only at shared stations.
    prior = measure(np.zeros((2, len(free), 3)))
    zones = (0, 3, 0, 1, 1, 1, 1, 1, 2, 2)
    area = np.isin(free, inner)
    flex = np.isin(free, rim)
    bounds = np.where(area, 2.42, np.where(flex, 1.45, 0.76))
    keybounds = np.where(area, 1.98, np.where(flex, 1.15, 0.62))
    guard = (
        np.where(prior[0] > 17, -0.24, np.where(prior[0] < 4, 0.55, 0.87)),
        0.77,
        0.046,
        0.054,
        0.03,
        0.021,
        0.028,
        0.060,
        1.35,
        2.5,
    )
    weights = (12.0, 10.0, 120, 112, 210, 208, 186, 96, 5, 4.1)
    margin = (4.1, 0.91, 0.164, 0.252, 0.098, 0.015, 0.022, 0.092, 2.0, 2.0)
    cost = (13, 26, 278, 240, 435, 265, 215, 145, 9, 7)
    target = (14.2, 3.28, 0.405, 0.878, -0.8, -0.88, -0.75, 2.0, -19, 94)
    severe = (16.95, 4.05, 0.47, 0.957, -0.80, -0.852, -0.697, 2.22, -18, 99)
    gain = (45, 30, 474, 244, 227, 188, 140, 93, 9, 7)

    # The first stage brings the 10 new turns into the target range.
    # Increase exit guards in the second so their neighbours cannot take
    # over the old kink. Each bucket depends on only one primitive type.
    def residual(x, polish):
        r = [[] for _ in range(5)]
        vals = measure(x)
        for i, (v, z) in enumerate(zip(vals, prior, strict=True)):
            change = v - z
            rail = core[zones[i]]
            kept = ~masks[zones[i]]
            bucket = r[zones[i]]
            severity = 1 if not polish else (2 if i in (0, 1) else 1.35)
            guardrail = (change - guard[i]) * weights[i] * severity
            bucket.append(np.where(kept, guardrail, -100))
            bucket.append((v - z[:, kept].max(1, keepdims=True) + margin[i]) * cost[i])
            bucket.append(np.where(rail, (v - target[i]) * gain[i] * 0.29, -100))
            bucket.append(np.where(rail, (v - severe[i]) * gain[i], -100))
            if i == 0:
                bucket.append((v - 10) * 2.1)
                bucket.append(
                    np.where(kept, (change - 1.15) * (107 if polish else 24), -100)
                )
                bucket.append((v - 18) * 2.4)
            if i == 1:
                bucket.append((v - 1) * 3.0)
                bucket.append(
                    np.where(kept, (change - np.where(z > 7, -0.12, 0.8)) * 8.0, -100)
                )
            if i in (2, 3):
                bucket.append((v - (0.31 if i == 2 else 0.65)) * (44 if i == 2 else 46))
            if i == 4:
                bucket.append((v + 0.845) * 59)
            if i == 6:
                bucket.append((v + 0.72) * 41)
            if i == 7:
                bucket.append((v - 1.6) * 11)
            if i == 8:
                bucket.append((v + 18) * 1.8)
        w = x[0] + t * x[1]
        r[4] += [
            (norm(w) - bounds) * 157,
            (norm(x[1]) - keybounds) * 195,
            (abs((support * w).sum(-1)) - 0.035) * 695,
            norm(w) * 4,
            norm(x[1]) * 10,
        ]
        return [np.concatenate([a.ravel() for a in b]) for b in r]

    return solver(residual, free, (paths, cells, faces, pairs, free), descent)
