"""Steer the chin rails together in their own tangent frame, not in a reference view."""


def shoulder_pressure(nodes, samples, anchors, side):
    """Space the two rows crossing the projected jaw contour at the ear end."""
    import numpy as np

    if not np.isin(anchors, nodes).all():
        raise ValueError("Missing flank support")
    ix = np.searchsorted(nodes, anchors)
    # Local XZ handles in mm on the authored 21-edge flank. Displace
    # across the lower silhouette, not along its tangent or into the ear.
    normal = np.array([-side, 0, 1])
    target = np.array([0.58, -0.06, -0.12, -0.33, 0.16, -0.15, -0.15])

    def apply(points, gradient):
        error = (points[0, ix] - samples[0, ix]) @ normal - target
        gradient[ix] += 650 * error[:, None] * normal
        return 650 * (error @ error)

    return apply


def rail_pressure(nodes, samples, rows, envelope, *, preserve=False):
    """Bound signed curvature and across-row breathing in neutral and speech."""
    import numpy as np

    if not np.isin(rows, nodes).all() or np.unique(rows).size != 21:
        raise ValueError("Missing three-rail sector")
    grid = np.searchsorted(nodes, rows)

    def norm(x):
        return np.linalg.norm(x, axis=-1, keepdims=True)

    def diff_adjoint(x):
        zero = np.zeros_like(x[:, :, :1])
        return np.concatenate((zero, x), 2) - np.concatenate((x, zero), 2)

    patch = samples[:, grid]
    along = (patch[:, :, -1] - patch[:, :, 0]).mean(1)
    across = (patch[:, -1] - patch[:, 0]).mean(1)
    along /= norm(along)
    across -= along * (along * across).sum(1, keepdims=True)
    across = (across / norm(across))[:, None, None, :]
    # Do not let the neutral expression borrow its arc from the jaw-open
    # pose. The same displacement must serve all five phases.
    phase = np.linspace(1.7, 0.3, len(samples))[:, None, None, None]
    weight = (6800 * phase) * 60 if preserve else 17000 * phase
    width_weight = (13600 if preserve else 6800) / 450
    contour_weight = 2 if preserve else 5

    def apply(points, gradient):
        hold = np.zeros_like(gradient)
        cost = contour_weight * envelope(points, hold)
        gradient += contour_weight * hold
        place = points[:, grid]
        if preserve:
            # The exit may borrow a little space, not translate the ribbon.
            error = place[0] - patch[0]
            cost += 8 * np.sum(error**2)
            gradient[grid] += 8 * error
        edges = np.diff(place, axis=2)
        length = norm(edges)
        tangent = edges / length
        slope = (tangent * across).sum(-1, keepdims=True)
        reverse = np.maximum(np.diff(slope, axis=2) + 0.04, 0)
        cost += np.sum(weight * reverse**2)
        dt = diff_adjoint(weight * reverse) * (across - tangent * slope) / length
        gradient[grid] += diff_adjoint(dt).sum(0)

        posts = np.diff(place, axis=1)
        width = norm(posts)
        spread = np.diff(width, axis=2)
        cost += width_weight * np.sum(spread**2)
        dw = width_weight * diff_adjoint(spread) * posts / width
        gradient[grid[1:]] += dw.sum(0)
        gradient[grid[:-1]] -= dw.sum(0)
        if preserve:
            # Allow gradual taper. Push back on a step in the post lengths
            # where the last upper edge turns away from the trivalent tip.
            jump = spread - np.clip(spread, -0.32, 0.32)
            cost += 1180 * np.sum(jump**2)
            extra = 1180 * diff_adjoint(jump) * posts / width
            gradient[grid[1:]] += extra.sum(0)
            gradient[grid[:-1]] -= extra.sum(0)
        return cost

    return apply


def refine_ribbon(
    points, cells, free, flank, rows, chin, jaw, smooth, side, update_contour
):
    import numpy as np

    def expand(ids):
        region = np.unique(cells[np.isin(cells, ids).any(1)])
        return np.union1d(ids, np.intersect1d(region, free))

    # The junction at index 1 was admitted only by outline_stencil; the
    # other six handles must all be ordinary interior points.
    ring = np.asarray(flank["nodes"])
    anchors = ring[[1, 4, 6, 7, 21, 22, 23]]
    active = expand(jaw["active"])
    x, y, z = points[active].T
    active = active[(side * x >= 37) & (z < 1562) & (y < -30)]
    if not np.isin(anchors, active).all():
        raise ValueError("Protected jaw shoulder")
    shoulder = smooth(
        active,
        np.zeros_like(points[active]),
        contour=lambda ids, p: shoulder_pressure(ids, p, anchors, side),
        gate=ring[3],
    )
    active = expand(np.union1d(jaw["active"], chin["active"]))
    x, y, z = points[active].T
    active = active[(side * x > 0.1) & (abs(x) < 45.3) & (z < 1556) & (y < -47)]
    envelope = update_contour(active)

    def steer(ids, p):
        return rail_pressure(ids, p, rows, envelope(ids, p))

    turn = smooth(active, np.zeros_like(points[active]), rows, steer, stage="steer")
    if shoulder["max_mm"] > 0.5 or turn["max_mm"] > 2.1:
        raise ValueError("Excessive three-rail correction")

    # The shoulders now meet the fitted malar volume. Share residual fold
    # over the intervening unmarked hinges, keeping both silhouettes in place.
    active = np.union1d(free, [ring[1]])
    x, y, z = points[active].T
    active = active[(side * x > 24) & (side * x < 66) & (z < 1571) & (y < -24)]
    settle = smooth(
        active,
        np.zeros_like(points[active]),
        contour=update_contour(active),
        stage="settle",
    )
    if settle["max_mm"] > 0.45:
        raise ValueError("Unstable lower-cheek transition")

    # Two interior junctions on the rebuilt collar complete the underside
    # fan. They are NOT released in the general surface or silhouette solve.
    extra = ring[[17, 19]]
    if [np.isin(cells, i).any(1).sum() for i in extra] != [4, 5]:
        raise ValueError("Missing underside jaw junctions")
    x, y, z = points[free].T
    active = free[(side * x > 7) & (side * x < 51) & (y > -54) & (y < -4) & (z < 1562)]
    active = np.union1d(active, extra)
    underside = smooth(active, np.zeros_like(points[active]), stage="underside")

    # Follow the upper rail through the last four-valent station past the
    # marked strip. The previous steer deliberately stopped at that point.
    x, y, z = points[free].T
    active = free[
        (side * x > 0.1) & (side * x < 48) & (y > -81) & (y < -31) & (z < 1557)
    ]
    envelope = update_contour(active)

    def preserve(ids, p):
        return rail_pressure(ids, p, rows, envelope(ids, p), preserve=True)

    exit_turn = smooth(
        active, np.zeros_like(points[active]), contour=preserve, stage="exit"
    )
    if underside["max_mm"] > 2.4 or exit_turn["max_mm"] > 2:
        raise ValueError("Excessive underside or fork exit correction")
    return {
        "shoulder": shoulder,
        "rails": turn,
        "settle": settle,
        "underside": underside,
        "exit": exit_turn,
    }


def balance_ribbon(initial, points, changes, hard):
    """Share the two solves' *increments*, retaining the original asymmetry."""
    import numpy as np

    mirror = [-1, 1, 1]
    regions = []
    for row in sorted(changes, key=lambda x: x["side"]):
        steps = row["transition"].values()
        ids = np.unique(np.concatenate([s["active"] for s in steps]))
        if hard.intersection(ids) or (initial[ids, 0] * row["side"] <= 0).any():
            raise ValueError("Protected or cross-midline ribbon")
        regions.append(ids)
    left, right = regions
    # Pair before steering. The new fork can be several stations away from
    # its old location. Refuse ambiguous, unmatched or one-sided support.
    distances = np.linalg.norm(initial[left, None] * mirror - initial[right], axis=2)
    matches = distances < 0.05
    if not (matches.sum(1) == 1).all() or not (matches.sum(0) == 1).all():
        raise ValueError("Ambiguous mirrored ribbon")
    right = right[matches.argmax(1)]
    delta = (points[right] - initial[right]) * mirror - (points[left] - initial[left])
    shift = delta * 0.5
    peak = float(np.linalg.norm(shift, axis=1).max())
    if not np.isfinite(peak) or peak > 0.5:
        raise ValueError("Incompatible ribbon displacements")
    points[left] += shift
    points[right] -= shift * mirror
    return {"pairs": len(left), "max_mm": peak}
