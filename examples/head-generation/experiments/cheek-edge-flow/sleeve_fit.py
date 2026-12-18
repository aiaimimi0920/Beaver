"""One differentiable skin stencil for the chin, mouth and their surroundings."""


def fit_panel(
    points,
    motion,
    triangles,
    cells,
    paths,
    active,
    hard,
    links,
    descent,
    visible,
    outline,
    pressure,
    *inputs,
    paired=False,
):
    """Fit five poses with either one shared offset or two coupled endpoints."""
    from types import SimpleNamespace

    import numpy as np

    local = paths[np.isin(paths, active).any(1)]
    grid = cells[np.isin(cells, active).any(1)]
    pairs = triangles[links(triangles, hard).T]
    pairs = pairs[np.isin(pairs, active).any((1, 2))]
    ids = np.unique(np.r_[local.ravel(), grid.ravel(), pairs.ravel()])
    take = np.searchsorted(ids, active)
    a, b, c = np.searchsorted(ids, local).T
    corners = np.searchsorted(ids, grid)
    faces, indices = np.unique(pairs.reshape(-1, 3), axis=0, return_inverse=True)
    i, j = indices.reshape(-1, 2).T
    u, v, w = np.searchsorted(ids, faces).T
    phases = np.linspace(0, 1, 5)
    samples = points[ids] + phases[:, None, None] * motion[ids]

    def dot(l, r):
        return (l * r).sum(-1, keepdims=True)

    def norm(x):
        return np.sqrt(dot(x, x) + 1.0e-16)

    def unit(x):
        return x / norm(x)

    def aspect(length, soft, hard, gain, wall):
        # A regular run can still contain slivers. Compare edge lengths
        # across each quad, counting just the longer/shorter ordering.
        logs = np.log(length)
        ratio = logs - logs.swapaxes(2, 3)
        shift = np.maximum(ratio - soft, 0)
        narrow = np.maximum(ratio - hard, 0)
        cost = gain * np.sum(shift**2) + wall * np.sum(narrow**2)
        tension = gain * shift + wall * narrow
        pull = tension.sum(3, keepdims=True) - tension.sum(2, keepdims=True).swapaxes(
            2, 3
        )
        return cost, pull / length

    phase = phases[:, None, None]

    def scatter(ix, x):
        def collect(v):
            return np.stack(
                [np.bincount(ix, row, minlength=len(ids)) for row in v.T], axis=-1
            )

        if not paired:
            return collect(x.sum(0))
        # A hinge contributes only to its own endpoint. Intermediate pose
        # derivatives are pulled back through linear morph interpolation.
        if len(x) == 2:
            return np.stack([collect(v) for v in x])
        return np.stack([collect((x * weight).sum(0)) for weight in (1 - phase, phase)])

    def edges(p):
        return p[:, b] - p[:, a], p[:, c] - p[:, b]

    def normal(p):
        h, k = p[:, v] - p[:, u], p[:, w] - p[:, u]
        d = np.cross(h, k)
        return h, k, d, unit(d)

    # Never straighten a cell corner as if it were a station. Measure the
    # four signed sines against each pose's own initial tangent plane.
    left, right = edges(samples)
    source = samples[:, corners]
    spans = np.roll(source, -1, 2) - source
    length = norm(spans)
    # Keep all steps relative to local spacing, including short oral spokes.
    width = np.full(len(points), np.inf)
    for indices in (grid, np.roll(grid, -1, 1)):
        np.minimum.at(width, indices.ravel(), length[0].ravel())
    if not np.isfinite(width[active]).all():
        raise ValueError("Unsupported lower-face station")
    plane = unit(np.cross(np.roll(spans, 1, 2), spans).mean(2, keepdims=True))
    axes = unit(spans)
    sine = dot(np.cross(np.roll(axes, 1, 2), axes), plane)

    if visible is not None:
        chain = []
        for frame, t in enumerate(phases):
            triples = visible(points + t * motion, triangles, -1)
            use = np.isin(triples, ids).all(1) & np.isin(triples, active).any(1)
            chain.extend((frame, *triple) for triple in triples[use])
        contour = outline(ids, samples, np.array(chain).T, -1)
    source_axes = normal(samples)[-1]
    end = source_axes[[0, -1]]
    panel = SimpleNamespace(
        points=points,
        triangles=triangles,
        active=active,
        stations=local,
        cells=grid,
        pairs=pairs,
        ids=ids,
        phases=phases,
        samples=samples,
        norm=norm,
        dot=dot,
        aspect=aspect,
        length=length,
        width=width[active, None],
        sine=sine,
        turn=norm(unit(left) - unit(right)),
        pitch=np.log(norm(left) / norm(right)),
        jump=norm(end[:, i] - end[:, j]),
    )
    rules = pressure(panel, *inputs)
    normals = np.zeros_like(samples)
    for indices in (u, v, w):
        for frame, axes in zip(normals, source_axes, strict=True):
            np.add.at(frame, indices, axes)
    axes = unit(normals[:, take])
    shape = np.zeros_like(samples if paired else points[ids])
    if paired:
        axes = axes[[0, -1]]

    def objective(y):
        x = y * rules.scale
        if paired:
            shape[:, take] = x[0] + phase * (x[1] - x[0])
        else:
            shape[take] = x
        p = samples + shape
        left, right = edges(p)
        dl, dr = norm(left), norm(right)
        left, right = left / dl, right / dr
        d = left - right
        cost, force, pull = rules.stations(norm(d), np.log(dl / dr))
        bend = force * unit(d)
        gl = (bend + left * (pull - dot(left, bend))) / dl
        gr = (-bend - right * (pull - dot(right, bend))) / dr
        g = scatter(a, -gl) + scatter(b, gl - gr) + scatter(c, gr)

        q = p[:, corners]
        edge = np.roll(q, -1, 2) - q
        heading = unit(edge)
        prev = np.roll(heading, 1, 2)
        sine = dot(np.cross(prev, heading), plane)
        value, bound, stretch = rules.corners(sine, norm(edge))
        cost += value
        de = bound * np.cross(plane, prev) + np.roll(
            bound * np.cross(heading, plane), -1, 2
        )
        de = (de - heading * dot(heading, de)) / norm(edge) + stretch * heading
        g += scatter(corners.ravel(), (np.roll(de, 1, 2) - de).reshape(len(p), -1, 3))

        # Hinge regularity uses real triangle diagonals at both endpoints.
        h, k, d, axis = normal(p[[0, -1]])
        jump = axis[:, i] - axis[:, j]
        size = norm(jump)
        value, pull = rules.hinges(size)
        cost += value
        dj = pull * jump / size
        da = np.zeros_like(axis)
        for t in (0, 1):
            np.add.at(da[t], i, dj[t])
            np.add.at(da[t], j, -dj[t])
        dn = (da - axis * dot(da, axis)) / norm(d)
        gh, gk = np.cross(k, dn), np.cross(dn, h)
        g += scatter(v, gh) + scatter(w, gk) - scatter(u, gh + gk)
        if rules.guide:
            cost += rules.guide(p, g)
        if visible is not None:
            tmp = np.zeros_like(g)
            cost += rules.contour * contour(p, tmp)
            g += rules.contour * tmp
        dep = dot(axes, x)
        off = np.maximum(norm(x) - rules.radius, 0)
        cost += (
            np.sum(rules.drag * x**2)
            + np.sum(rules.hold * dep**2)
            + rules.penalty * np.sum(off**2)
        )
        pull = rules.hold * axes * dep
        grad = rules.drag * x + (pull if paired else pull.sum(0))
        grad += rules.penalty * off * unit(x)
        if paired:
            delta = x[1] - x[0]
            excess = np.maximum(norm(delta) - rules.motion, 0)
            cost += rules.joint * np.sum(excess**2) + rules.diff * np.sum(delta**2)
            force = rules.joint * excess * unit(delta) + rules.diff * delta
            grad[0] -= force
            grad[1] += force
        grad += g[..., take, :]
        return cost * 1e-5, 2e-5 * grad * rules.scale

    dims = points[active].shape
    shift, cost, steps = descent(objective, (2, *dims) if paired else dims, rules.steps)
    return shift * rules.scale, cost, steps
