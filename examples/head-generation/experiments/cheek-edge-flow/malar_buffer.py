"""Spread the lower-lid correction through the two ends and the outer rail."""


def buffer_nodes(orbit, paths, hard):
    """Continue *all* three rails. Never jump a contact, pole or crease."""
    import numpy as np

    follow = {(a, b): c for l, b, r in paths for a, c in ((l, r), (r, l))}
    rows = np.asarray(orbit["strip"])[-5:, 1:].tolist()
    for _ in range(3):
        pairs = list(zip(*rows[-2:]))
        if any(edge not in follow for edge in pairs):
            raise ValueError("Broken malar buffer")
        rows.append([follow[pair] for pair in pairs])
    nodes = np.asarray(rows)
    if (
        nodes.shape != (8, 3)
        or np.unique(nodes).size != 24
        or (hard | set(orbit["locked"])).intersection(nodes.flat)
        or not np.array_equal(nodes[2:6, :2], orbit["blink"]["lanes"])
        or any(follow.get((a, b)) != c for a, b, c in rows)
    ):
        raise ValueError("Protected or disconnected malar buffer")
    return nodes


def buffer_stencil(points, blink, corrections, lanes, active, paths, cells, pairs):
    """Rebuild the complete incident skin for each support, including outer hinges."""
    from types import SimpleNamespace

    import numpy as np

    local = cells[np.isin(cells, active).any(1)]
    paths = paths[np.isin(paths, active).any(1)]
    pairs = pairs[np.isin(pairs, active).any((1, 2))]
    edges = np.stack((local, np.roll(local, 1, 1)), axis=-1).reshape(-1, 2)
    edges = np.unique(np.sort(edges, axis=1), axis=0)
    edges = edges[np.isin(edges, active).any(1)]
    core = np.isin(paths, lanes).all(1) | (
        np.isin(paths, lanes[:, 0]).any(1) & np.isin(paths, lanes[:, 1]).any(1)
    )
    focus = np.isin(local, lanes).any(1)
    ring = np.isin(edges, lanes).any(1)
    if core.sum() != 12 or focus.sum() != 15:
        raise ValueError("Incomplete malar buffer stencil")

    ids = np.unique(np.r_[local.ravel(), paths.ravel(), pairs.ravel()])
    grid, rails, smooth, edges, moved, inner = (
        np.searchsorted(ids, part)
        for part in (local, paths, pairs, edges, active, lanes)
    )
    rest = points[ids]
    motion = np.zeros_like(rest)
    motion[:, 2] = [blink(i) for i in ids]
    motion[inner] += corrections * 1000
    phase = np.array([1 / 16, 0.25, 0.5, 0.75, 1])[:, None]
    base = rest + phase[:, :, None] * motion

    def norm(x):
        return np.sqrt((x * x).sum(-1) + 1.0e-14)

    def unit(x):
        return x / norm(x)[..., None]

    def axes(x):
        a, b, c, d = np.moveaxis(x[:, grid], 2, 0)
        return np.stack((c - a, d - b), -1)

    inverse = np.linalg.pinv(axes(rest[None]))
    i, j = edges.T
    length = norm(rest[i] - rest[j])

    # The smaller singular value measures planar compression, not the
    # area change. Negate both lengths so every constraint is an upper bound.
    def measure(x, corners=None):
        y = base.copy()
        y[:, moved] += phase[:, :, None] * x.reshape(-1, 3)
        a, b, c = np.moveaxis(y[:, rails], 2, 0)
        turn = norm(unit(a - b) + unit(c - b))
        stretch = np.linalg.svd(axes(y) @ inverse, compute_uv=False)[:, :, 1]
        a, b, c = np.moveaxis(y[:, smooth], 3, 0)
        n = unit(np.cross(b - a, c - a))
        fold = norm(n[:, :, 0] - n[:, :, 1])
        ratio = norm(y[:, i] - y[:, j]) / length
        parts = (turn, fold, -stretch, -ratio)
        if corners is not None:
            parts += (-corners(y).reshape(len(phase), -1),)
        return np.hstack(parts)

    return SimpleNamespace(
        local=local,
        core=core,
        focus=focus,
        ring=ring,
        grid=grid,
        moved=moved,
        rest=rest,
        counts=np.cumsum([len(rails), len(smooth), len(local), len(edges)]),
        phase=phase,
        lift=motion[moved, 2],
        norm=norm,
        measure=measure,
    )


def buffer_malar(
    points, blink, corrections, orbit, paths, cells, pairs, hard, descent, relax
):
    """One local solve in mm. Only the resulting shape key runs in the viewer."""
    import numpy as np

    fit = orbit["blink"]
    lanes = np.asarray(fit["lanes"])
    nodes = buffer_nodes(orbit, paths, hard)

    def stencil(active):
        return buffer_stencil(
            points, blink, corrections, lanes, active, paths, cells, pairs
        )

    active = nodes.ravel()
    patch = stencil(active)
    if len(patch.local) != 36:
        raise ValueError("Incomplete malar buffer")
    core, focus, ring = patch.core, patch.focus, patch.ring
    phase, norm, measure = patch.phase, patch.norm, patch.measure

    shift = np.zeros(3 * len(active))
    start = measure(shift)
    counts = patch.counts[:3]
    turn, fold, squeeze, short = np.split(start, counts, axis=1)
    steep = np.clip((turn - 0.20) / 0.30, 0, 1)
    power = np.deg2rad(0.22) * (1 + 2.3 * steep)
    limit = np.deg2rad(0.52)
    bend = np.where(core, -power, limit)
    hinge = np.where(fold > 0.41, -0.003, limit)
    # Identify the pinched outer corner once, at full closure. Three of
    # its four corners are contact anchors. Carry a modest target through
    # the whole blink, not a last-frame tug at the only movable corner.
    pinched = squeeze[-1] > -0.75
    strain = np.where(
        focus,
        -0.0018 * (1 + 2.5 * np.clip((squeeze[-1] + 0.90) / 0.065, 0, 1)),
        np.where(pinched, -0.0035, np.where(squeeze > -0.875, -0.001, 0)),
    )
    edge = np.where(
        ring, np.minimum(-0.91 - short, -0.001), np.maximum(-0.91 - short, 0.002)
    )
    edge = np.where(short < -0.94, 0.003, np.where(short < -0.91, -0.001, edge))
    bound = np.hstack((bend, hinge, strain, edge)) * phase
    weight = (
        np.hstack(
            (
                np.broadcast_to(np.where(core, 220, 10), turn.shape),
                np.where(fold > 0.41, 9, 8),
                np.where(
                    focus,
                    140,
                    np.where(pinched, 440, np.where(squeeze > -0.875, 380, 215)),
                ),
                np.broadcast_to(np.where(ring, 3, 1), short.shape),
            )
        )
        / phase**1.65
    )
    outer = np.flatnonzero(~focus) + counts[1]
    center = np.flatnonzero(focus) + counts[1]
    # A mean alone lets a nearly stationary support absorb the strain.
    # Add a second, steeper cost where a local budget is exhausted. For
    # the weakest cells the requested relief grows toward full closure.
    shoulder = np.flatnonzero(squeeze[-1] > -0.87) + counts[1]
    weak = np.flatnonzero((squeeze[-1] > -0.85) & focus) + counts[1]
    budget = np.empty_like(bound)
    budget[:, : counts[1]] = np.deg2rad(0.70) * phase
    budget[:, np.flatnonzero(core)] = -np.deg2rad(0.153 + 0.40 * steep[:, core]) * phase
    budget[:, outer] = 0.00090 * phase
    budget[:, center] = -0.00054 * phase
    budget[:, shoulder] = np.minimum(budget[:, shoulder], 0.00025 * phase)
    budget[:, weak] = -(0.00054 + 0.00236 * phase) * phase
    budget[:, np.flatnonzero(pinched) + counts[1]] = (
        -(0.00077 + 0.00094 * phase) * phase
    )
    budget[:, counts[2] :] = np.where((short > -0.905) & ring, -0.003, np.inf) * phase
    barrier = 3250 / phase**1.8
    avg_weight = 21800 / phase**1.65

    # Re-linearize the moving tangent maps. A damped step avoids swapping
    # singular directions on the nearly stationary outer cheek. Penalize
    # a loss in the *mean* of the 21 support cells as well as local losses.
    def loss(x):
        change = np.einsum("i,ijk->jk", x, jac) + intercept
        residual = np.maximum(change - bound, 0)
        excess = np.maximum(change - budget, 0)
        avg = np.maximum(change[:, outer].mean(1, keepdims=True) + 0.00025 * phase, 0)
        middle = np.maximum(
            change[:, center].mean(1, keepdims=True) + 0.00210 * phase, 0
        )
        step = x - shift
        size = norm(x.reshape(-1, 3))
        over = np.maximum(size - 0.095, 0)
        down = np.minimum(patch.lift + x[2::3] - 0.002, 0)
        cost = (
            np.sum(weight * residual**2)
            + np.sum(avg_weight * avg**2)
            + np.sum(0.14 * avg_weight * middle**2)
            + np.sum(barrier * excess**2)
            + 0.42 * (step @ step)
            + 350 * (over @ over)
            + 0.001 * (x @ x)
            + 170 * (down @ down)
        )
        grad = weight * residual + barrier * excess
        grad[:, outer] += avg_weight * avg / len(outer)
        grad[:, center] += 0.14 * avg_weight * middle / len(center)
        dx = np.einsum("ijk,jk->i", jac, grad) + 0.001 * x
        dx += 0.42 * step + 350 * np.repeat(over / size, 3) * x
        dx[2::3] += 170 * down
        return cost, 2 * dx

    for _ in range(17):
        jac = np.stack(
            [
                (measure(shift + d) - measure(shift - d)) / 2e-5
                for d in np.eye(shift.size) * 1e-5
            ]
        )
        intercept = measure(shift) - start - np.einsum("i,ijk->jk", shift, jac)
        trial = descent(loss, shift.shape, 470)[0]
        shift += 0.21 * (trial - shift)
    delta = measure(shift) - start
    angle, hinge, strain, _ = np.split(delta, counts, axis=1)
    shift = shift.reshape(*nodes.shape, 3)
    if (
        not np.isfinite(delta).all()
        or norm(shift).max() > 0.1
        or angle[:, core].max() >= 0
        or strain[:, focus].max() >= 0
        or strain[:, ~focus].mean(1).max() >= 0
        or strain[:, ~focus].max() >= 0.0015
        or (pinched.any() and strain[:, pinched].max() >= 0)
        or max(angle.max(), hinge.max()) > 0.017
        or (patch.lift + shift[:, :, 2].ravel()).min() < 0
    ):
        raise ValueError("Unstable malar buffer")
    full, delta = relax(orbit, paths, hard, nodes, shift, stencil, descent)
    middle = delta[: nodes.size].reshape(shift.shape)
    fit["buffer"] = {"nodes": nodes.tolist(), "delta_mm": middle.tolist()}
    fit["halo"] = {
        "nodes": full[nodes.size :].tolist(),
        "delta_mm": delta[nodes.size :].tolist(),
        "prior_mm": shift.tolist(),
    }
    middle[2:6, :2] += corrections * 1000
    return full, delta / 1000
