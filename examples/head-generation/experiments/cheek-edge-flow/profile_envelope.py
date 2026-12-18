"""Visible lower outline across moving, overlapping skin edges (millimetres)."""


def profile_envelope(panel, strength=1070000, *, detail=False):
    """Return a cost accumulating half-derivatives of the shared rest shape."""
    import numpy as np

    # An edge can replace a different edge on the silhouette during the fit.
    # Include every triangle diagonal, not just the original visible chain.
    samples, ids = panel.samples, panel.ids
    tri = panel.triangles
    xyz = panel.points[tri]
    low = tri[
        (xyz[:, :, 2].min(1) < 1580)
        & (xyz[:, :, 0].min(1) < 0)
        & (xyz[:, :, 0].max(1) > -73)
    ]
    edge = np.vstack([low[:, :2], low[:, 1:], low[:, ::2]])
    edge = edge[np.isin(edge, ids).all(1)]
    edges = np.searchsorted(ids, np.unique(np.sort(edge, axis=1), axis=0))
    # First pass allows wide motion. The final pass keeps both near-visible
    # layers, with a much narrower transition at a change of front support.
    if detail:
        columns, step = np.arange(16.0, 61.01, 0.25), 12
        stiffness, sharpness = 220.0, 1 / 0.00055
        reach_z, reach_x = 1.0, 0.9
        low, top = 0.0016, 0.112
        back, peak, fair = 1.0, 0.055, 0.001
    else:
        columns, step = np.arange(2.0, 62.01, 0.5), 6
        stiffness, sharpness = 17.0, 140.0
        reach_z, reach_x = 2.5, 2.9
        low, top = 0.009, 0.103
        back, peak, fair = 7.0, 1.0, 0.028

    def support(dx, h, reach):
        # Minimize z + stiffness * (x - column)^2 along the *finite* edge.
        t = np.clip((-reach * dx - h / (2 * stiffness)) / (dx**2 + 1.0e-16), 0, 1)
        return t, reach + dx * t

    # Retain near-visible layers in any pose, plus space to move laterally.
    x, z = -samples[:, :, 0], samples[:, :, 2]
    i, j = edges.T
    dx = x[:, j] - x[:, i]
    h = z[:, j] - z[:, i]
    reach = x[:, None, i] - columns[None, :, None]
    t, d = support(dx[:, None], h[:, None], reach)
    cost = z[:, None, i] + h[:, None] * t + stiffness * d**2
    exterior = (cost <= cost.min(2, keepdims=True) + reach_z).any((0, 1))
    i, j = edges[exterior].T
    v = x[:, edges[exterior]]
    ok = (v.max((0, 2)) > columns[:, None] - reach_x) & (
        v.min((0, 2)) < columns[:, None] + reach_x
    )
    if not ok.any(1).all():
        raise ValueError("Incomplete lower silhouette")
    at, k = np.nonzero(ok)
    starts = np.cumsum(np.r_[0, ok.sum(1)[:-1]])
    x0 = columns[at]
    a, b = i[k], j[k]

    def evaluate(p, gradient):
        x, z = -p[:, :, 0], p[:, :, 2]
        dx = x[:, b] - x[:, a]
        h = z[:, b] - z[:, a]
        t, d = support(dx, h, x[:, a] - x0)
        value = z[:, a] + h * t + stiffness * d**2
        # A stabilized soft minimum passes the derivative to both layers at
        # a handoff, rather than snapping it between two unrelated vertices.
        bottom = np.minimum.reduceat(value, starts, axis=1)
        weight = np.exp(-sharpness * np.minimum(value - bottom[:, at], 1.0))
        total = np.add.reduceat(weight, starts, axis=1)
        floor = bottom - np.log(total) / sharpness
        slope = (floor[:, step:] - floor[:, :-step]) / 3.0
        phase = np.arctan(slope)
        bend = phase[:, step:] - phase[:, :-step]
        pinch = np.minimum(bend - low, 0)
        high = np.maximum(bend - top, 0)
        smooth = bend - 0.037
        score = strength * (back * pinch + peak * high + fair * smooth)
        cost = (
            back * np.sum(pinch**2) + peak * np.sum(high**2) + fair * np.sum(smooth**2)
        )
        ds = np.zeros_like(slope)
        ds[:, step:] += score
        ds[:, :-step] -= score
        ds /= 3.0 * (1 + slope**2)
        dz = np.zeros_like(floor)
        dz[:, step:] += ds
        dz[:, :-step] -= ds
        pull = weight * (dz / total)[:, at]
        # At a minimizing t its own derivative vanishes (or t is clamped).
        for vertex, force in [(a, (1 - t) * pull), (b, t * pull)]:
            gradient[:, 0] += np.bincount(
                vertex, (-2 * stiffness * d * force).sum(0), minlength=len(gradient)
            )
            gradient[:, 2] += np.bincount(vertex, force.sum(0), minlength=len(gradient))
        return strength * cost

    return evaluate
