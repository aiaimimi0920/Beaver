"""Ease the transition to fixed malar skin without exporting a second blink."""


def halo_support(orbit, paths, hard, nodes):
    """Continue lower and outer rails, keeping the upper pair at its original key."""
    import numpy as np

    follow = {(a, b): c for l, b, r in paths for a, c in ((l, r), (r, l))}

    def extend(edges):
        if any(tuple(pair) not in follow for pair in edges):
            raise ValueError("Broken malar extension")
        return [follow[tuple(pair)] for pair in edges]

    upper = np.asarray(orbit["strip"])[-6, 2:]
    lower = extend(nodes[-2:].T)
    block = np.vstack((nodes, lower))
    outer = extend(block[:, 1:])
    if not np.array_equal(extend(block[1::-1, 1:].T), upper):
        raise ValueError("Detached upper malar support")
    # Do not trace down the outer column: its middle meets two poles.
    # It is a set of radial endpoints, not nine through-stations.
    active = np.r_[nodes.ravel(), lower, outer]
    if (
        len(active) != 36
        or len(np.unique(np.r_[active, upper])) != 38
        or (hard | set(orbit["locked"])).intersection(active)
    ):
        raise ValueError("Overlapping or protected malar support")
    return active


def corner_stretch(rest, grid, norm, *, extension=False):
    """Corner compression, optionally paired with peak stretch at all five sites."""
    import numpy as np

    def basis(local):
        q = local[:, grid]
        x, y = np.roll(q, -1, 2) - q, np.roll(q, 1, 2) - q
        if not extension:
            return x, y
        a, b, c, d = np.moveaxis(q, 2, 0)
        return (
            np.concatenate(((b - a + c - d)[:, :, None], x), axis=2),
            np.concatenate(((d - a + c - b)[:, :, None], y), axis=2),
        )

    a, b = basis(rest[None])
    width = norm(a)
    shear = (a * b).sum(-1) / width**2
    height = norm(b - shear[..., None] * a)

    def evaluate(x):
        # Remove the rest shear before computing the smaller eigenvalue
        # of the 2x2 metric. No choice of a diagonal is involved.
        a, b = basis(x)
        u = a / width[..., None]
        v = (b - shear[..., None] * a) / height[..., None]
        s, t, cross = (u * u).sum(-1), (v * v).sum(-1), (u * v).sum(-1)
        gap = np.sqrt((s - t) ** 2 + 4 * cross**2 + 1e-16)
        low = np.sqrt(0.5 * (s + t - gap))
        if not extension:
            return low
        # measure() negates this block: contractions and extensions must
        # both increase their own cost rather than cancel one another.
        high = np.sqrt(0.5 * (s + t + gap))
        return np.hstack((low[:, :, 1:].reshape(len(x), -1), -high.reshape(len(x), -1)))

    return evaluate


def halo_targets(patch, nodes, start, prior):
    """All changes measured from the coupled key; guard the fitted buffer as well."""
    import numpy as np

    phase, core, focus = patch.phase, patch.core, patch.focus
    turn, _, squeeze, edge, _ = np.split(start, patch.counts, axis=1)
    nt, nf, nc, ne = patch.counts
    turns, folds = slice(0, nt), slice(nt, nf)
    cells, edges, tips = slice(nf, nc), slice(nc, ne), slice(ne, None)
    middle = np.flatnonzero(focus) + nf
    touching = np.isin(patch.local, nodes).any(1)
    shoulder = np.flatnonzero(touching & ~focus) + nf
    fringe = np.flatnonzero(~touching) + nf
    weak = np.flatnonzero((squeeze[-1] > -0.85) & focus) + nf
    short = (edge > -0.905) & patch.ring
    crossings = np.flatnonzero(core)

    # Gentle targets for each sample; the second, steeper bound protects
    # individual corners even when the average over the strip is good.
    aim = prior.copy()
    bend = np.deg2rad(0.205) * (1 + 2 * np.clip((turn - 0.20) / 0.30, 0, 1))
    aim[:, turns] += np.where(core, -bend, 0.005) * phase
    aim[:, folds] += 0.006 * phase
    aim[:, cells] += np.where(focus, -0.0024, -0.00035) * phase
    aim[:, edges] += np.where(short, -0.002, 0.002) * phase
    aim[:, tips] = np.minimum(aim[:, tips] + 0.00045 * phase, 0.00010 * phase)
    weight = np.empty_like(aim)
    weight[:, turns] = np.where(core, 373, 6.4)
    weight[:, folds] = 5
    weight[:, cells] = np.where(focus, 1600, 295)
    weight[:, edges] = np.where(patch.ring, 21, 2)
    weight[:, tips] = 110
    weight /= phase**1.65

    bound = np.empty_like(prior)
    bound[:, :nf] = np.minimum(
        phase * np.deg2rad(0.744), prior[:, :nf] + phase * np.deg2rad(0.75)
    )
    bound[:, crossings] = prior[:, crossings] - np.deg2rad(0.058) * phase
    bound[:, cells] = np.minimum(phase * 0.00052, prior[:, cells] + phase * 0.00075)
    bound[:, middle] = prior[:, middle] - phase * 0.00047
    bound[:, weak] = prior[:, weak] - phase * 0.00062 * (0.4 + phase)
    bound[:, middle] -= phase * 0.00042 * (1 - phase) ** 3
    bound[:, edges] = np.where(short, prior[:, edges] - phase * 0.0007, np.inf)
    bound[:, tips] = np.minimum(phase * 0.003, prior[:, tips] + phase * 0.0026)
    high = np.empty_like(bound)
    high[:, turns], high[:, folds] = 0.28, 0.20
    high[:, cells], high[:, edges], high[:, tips] = 1.6, 0.55, 0.173
    high[:, middle] = 5.6
    high[:, crossings] = 1.7

    # A corner only sees its two incident edges, not the diagonally
    # opposite point. Keep the weakest corner at EACH sample in the loss.
    moved = np.isin(patch.grid, patch.moved)
    live = moved | np.roll(moved, 1, 1) | np.roll(moved, -1, 1)
    old = start + prior
    edge_zone = np.flatnonzero((old[-1, cells] > -0.82) & ~focus) + nf
    bound[:, edge_zone] = prior[:, edge_zone] - 0.00024 * phase
    high[:, edge_zone] = 2.1
    acute = np.flatnonzero((old[-1, tips] > -0.82) & live.ravel()) + ne
    bound[:, acute] = np.minimum(bound[:, acute], prior[:, acute] + 0.00045 * phase)
    high[:, acute] = 0.45
    corners = np.flatnonzero((live & focus[:, None]).ravel()) + ne
    worst = old[:, corners].max(1, keepdims=True)
    bound[:, corners] = np.minimum(
        prior[:, corners] - phase * 0.00012,
        worst - start[:, corners] - 0.00029 * phase,
    )
    high[:, corners] = 14
    high[np.arange(len(phase)), corners[old[:, corners].argmax(1)]] = 30
    high *= 26000 / phase**1.8
    groups = [
        (fringe, 0.00035, 2),
        (shoulder, 0.00025, 2),
        (middle, 0.00285, 1),
        (np.flatnonzero(~focus) + nf, 0.00025, 1),
        (np.flatnonzero((live & ~touching[:, None]).ravel()) + ne, 0.00020, 1.2),
    ]
    return aim, weight, bound, high, groups


def relax_malar(orbit, paths, hard, nodes, initial, stencil, descent, balance):
    import numpy as np

    active = halo_support(orbit, paths, hard, nodes)
    patch = stencil(active)
    outer = active[-9:]
    last = np.r_[nodes[:, -1], active[nodes.size + 2]]
    joins = {
        frozenset((a, b, c, d)) for a, b, c, d in zip(last, last[1:], outer, outer[1:])
    }
    if len(patch.local) != 48 or not joins <= set(map(frozenset, patch.local)):
        raise ValueError("Incomplete malar corner stencil")
    phase, norm = patch.phase, patch.norm
    corners = corner_stretch(patch.rest, patch.grid, norm)

    def evaluate(x):
        return patch.measure(x, corners)

    shift = np.zeros(3 * len(active))
    start = evaluate(shift)
    shift[: initial.size] = initial.ravel()
    prior = evaluate(shift) - start
    # A compressed cell with only one free vertex cannot redistribute
    # strain. Preserve its first-pass solution instead of levering against
    # the fixed contact ring to improve either the center or one corner.
    tight = (start + prior)[-1, slice(*patch.counts[1:3])] > -0.80
    lone = np.isin(patch.grid, patch.moved).sum(1) == 1
    frozen = np.repeat(np.isin(active, patch.local[tight & lone]), 3)
    aim, weight, bound, high, groups = halo_targets(patch, nodes, start, prior)

    def loss(x):
        y = np.einsum("ijk,i->jk", jac, x) + intercept
        above = np.maximum(y - bound, 0.0)
        desire = np.maximum(y - aim, 0.0)
        g = high * above + weight * desire
        cost = np.sum(high * above**2 + weight * desire**2)
        for group, mean, factor in groups:
            avg = np.maximum(y[:, group].mean(1, keepdims=True) + mean * phase, 0.0)
            pull = factor * 234000 / phase**1.7 * avg
            cost += np.sum(avg * pull)
            g[:, group] += pull / len(group)
        grad = np.einsum("ijk,jk->i", jac, g)
        step = x - shift
        size = norm(x.reshape(-1, 3))
        over = np.maximum(size - 0.095, 0.0)
        down = np.minimum(patch.lift + x[2::3] - 0.002, 0.0)
        cost += (
            0.12 * (step @ step)
            + 0.002 * (x @ x)
            + 5000 * (over @ over)
            + 2700 * (down @ down)
        )
        grad += 0.12 * step + 0.002 * x + 5000 * np.repeat(over / size, 3) * x
        grad[2::3] += 2700 * down
        return cost * 0.025, 0.05 * grad

    for _ in range(23):
        jac = np.stack(
            [
                (evaluate(shift + d) - evaluate(shift - d)) / 2e-5
                for d in np.eye(shift.size) * 1e-5
            ]
        )
        jac[frozen] = 0
        intercept = evaluate(shift) - start - np.einsum("ijk,i->jk", jac, shift)
        trial = descent(loss, shift.shape, 550)[0]
        trial[frozen] = shift[frozen]
        shift += 0.22 * (trial - shift)
    stretch = corner_stretch(patch.rest, patch.grid, norm, extension=True)
    shift = balance(patch, nodes, shift, initial, frozen, stretch, descent)
    improvement = evaluate(shift) - start - prior
    turn, fold, squeeze, _, tips = np.split(improvement, patch.counts, axis=1)
    shift = shift.reshape(-1, 3)
    if (
        not np.isfinite(improvement).all()
        or norm(shift).max() > 0.1
        or (patch.lift + shift[:, 2]).min() < 0
        or turn[:, patch.core].max() >= 0
        or squeeze[:, patch.focus].max() >= 0
        or squeeze[:, ~patch.focus].max() >= 0.0015
        or any(improvement[:, g].mean(1).max() >= 0 for g, _, _ in groups)
        or max(turn.max(), fold.max()) > 0.017
        or tips.max() > 0.0035
    ):
        raise ValueError("Unstable malar corner correction")
    return active, shift
