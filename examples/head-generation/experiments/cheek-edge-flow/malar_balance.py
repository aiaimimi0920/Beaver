"""Final two-sided strain limits on the *same* coupled blink key, in millimetres."""


def strain_limits(patch, nodes, start, support, key):
    """Keep local maxima and the average in each band; do not trade one for the other."""
    import numpy as np

    phase = patch.phase
    _, nf, nc, ne = patch.counts
    high = slice(ne + 4 * len(patch.local), None)
    middle = np.flatnonzero(patch.core)
    touching = np.isin(patch.local, nodes).any(1)
    moved = np.isin(patch.grid, patch.moved)
    live = moved | np.roll(moved, -1, 1) | np.roll(moved, 1, 1)
    limit = np.full_like(key, np.inf)
    aim = np.zeros_like(key)
    weight = np.zeros_like(key)
    wall = np.ones_like(key)
    groups = []

    def hold(indices, value):
        limit[:, indices] = np.minimum(limit[:, indices], value)

    # All limits below are differences from the fitted halo. Keep the
    # coupled and buffer passes as independent absolute guardrails.
    hold(
        slice(0, nf),
        np.minimum(start[:, :nf], support[:, :nf]) - key[:, :nf] + phase * 0.015,
    )
    hold(slice(0, nf), phase * 0.006)
    hold(middle, -0.00016 * phase)
    aim[:, middle] = -np.minimum(key[:, middle] * 0.03, 0.003) * phase
    weight[:, middle], wall[:, middle] = 0.01, 4
    hold(slice(nc, ne), phase * 0.003)
    # Protect the shortest incident edge at each phase, even when both
    # singular values improve at the cell center.
    ring = np.flatnonzero(patch.ring) + nc
    edges = key[:, ring]
    reserve = edges.max(1, keepdims=True) - edges - 0.00024 * phase
    hold(ring, reserve)
    wall[:, ring] = np.where(reserve < 0.001, 17, wall[:, ring])
    cells = slice(nf, nc)
    hold(cells, start[:, cells] - key[:, cells] + 0.0014 * phase)
    hold(cells, support[:, cells] - key[:, cells] + 0.00075 * phase)

    # A corner only responds to its two incident edges. Fixed diagonally
    # opposite corners must not dilute the average or become active targets.
    for core, zone in (
        (True, patch.focus),
        (False, touching & ~patch.focus),
        (False, ~touching),
    ):
        centers = np.flatnonzero(zone) + nf
        tips = np.flatnonzero((zone[:, None] & live).ravel()) + ne
        hold(centers, (0.0003 if core else 0.0005) * phase)
        hold(tips, (0.00045 if core else 0.0009) * phase)
        if core:
            hold(centers, support[:, centers] - key[:, centers] - 0.00032 * phase)
            hold(tips, support[:, tips] - key[:, tips] + 0.00002 * phase)
        else:
            hold(tips, support[:, tips] - key[:, tips] + 0.001 * phase)
        for group, protection in ((centers, 86), (tips, 258 if core else 86)):
            now = key[:, group]
            worst = now.max(1, keepdims=True)
            hold(group, worst - now - (0.00006 if core else 0) * phase)
            wall[:, group] = 16 if core else 2
            wall[np.arange(len(phase)), group[now.argmax(1)]] = protection
            aim[:, group], weight[:, group] = -0.0004 * phase, 0.013
            groups.append(group)

    # Control the *larger* singular value as well. A stretched edge can
    # hide severe compression of its transverse direction in an area test.
    peak = key[:, high]
    hold(
        high,
        np.minimum(0.007 * phase, peak.max(1, keepdims=True) - peak - 0.005 * phase),
    )
    wall[:, high] = 0.028
    aim[:, high] = -0.012 * phase
    weight[:, high] = 0.001 * (peak[-1] >= 0.97 * peak[-1].max())
    return limit, wall / phase**1.8, aim, weight / phase**1.65, groups


def balance_malar(patch, nodes, seed, initial, frozen, stretch, descent):
    import numpy as np

    def evaluate(x):
        return patch.measure(x, stretch)

    base = np.zeros_like(seed)
    start = evaluate(base)
    base[: initial.size] = initial.ravel()
    prior, key = evaluate(base), evaluate(seed)
    limit, wall, aim, weight, groups = strain_limits(patch, nodes, start, prior, key)
    phase = patch.phase
    shift = seed.copy()

    def loss(x):
        change = np.einsum("ijk,i->jk", jac, x) + intercept
        above = np.maximum(change - limit, 0)
        desire = np.maximum(change - aim, 0)
        g = wall * above + weight * desire
        cost = np.sum(wall * above**2 + weight * desire**2)
        for group in groups:
            avg = np.maximum(
                change[:, group].mean(1, keepdims=True) + 0.0001 * phase, 0
            )
            pull = 44 / phase**1.8 * avg
            cost += np.sum(avg * pull)
            g[:, group] += pull / len(group)
        grad = np.einsum("ijk,jk->i", jac, g)
        move = x + shift
        size = patch.norm(move.reshape(-1, 3))
        over = np.maximum(size - 0.0975, 0)
        down = np.minimum(patch.lift + move[2::3] - 0.002, 0)
        diff = move - seed
        cost += (
            0.00054 * (x @ x)
            + 0.00003 * (diff @ diff)
            + 0.28 * (over @ over)
            + 1.2 * (down @ down)
        )
        grad += 0.00054 * x + 0.00003 * diff + 0.28 * np.repeat(over / size, 3) * move
        grad[2::3] += 1.2 * down
        grad[frozen] = 0
        return cost * 50, 100 * grad

    for _ in range(9):
        jac = np.stack(
            [
                (evaluate(shift + d) - evaluate(shift - d)) / 2e-5
                for d in np.eye(shift.size) * 1e-5
            ]
        )
        jac[frozen] = 0
        intercept = evaluate(shift) - key
        shift += 0.52 * descent(loss, shift.shape, 520)[0]
    result = evaluate(shift)
    change = result - key
    peak = slice(patch.counts[-1] + 4 * len(patch.local), None)
    ring = np.flatnonzero(patch.ring) + patch.counts[2]
    if (
        not np.isfinite(result).all()
        or np.any(shift[frozen] != seed[frozen])
        or np.any(change[:, np.flatnonzero(patch.core)] >= 0)
        or any(np.any(change[:, group].mean(1) >= 0) for group in groups)
        or np.any(result[:, ring].max(1) >= key[:, ring].max(1))
        or np.any(result[:, peak].max(1) >= key[:, peak].max(1))
    ):
        raise ValueError("Unbalanced malar strain")
    return shift
