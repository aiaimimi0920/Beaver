"""Coupled longitudinal / transverse energies on the cheek-to-chin elbow."""


def sleeve_guides(samples, rows, fold, edge, norm, dot):
    """Return energy and accumulate half-gradients in local point order (mm)."""
    import numpy as np

    def unit(v):
        return v / norm(v)

    def adj(v):
        # Adjoint of the forward difference along each row.
        zero = np.zeros_like(v[:, :, :1])
        return np.concatenate((zero, v), 2) - np.concatenate((v, zero), 2)

    def average(v):
        return 0.25 * (v[:, :, :-2] + v[:, :, 2:]) + 0.5 * v[:, :, 1:-1]

    def spread(v):
        # Adjoint of the three-station window, including the two endpoints.
        out = np.zeros((*v.shape[:2], v.shape[2] + 2, v.shape[-1]))
        out[:, :, :-2] += 0.25 * v
        out[:, :, 1:-1] += 0.5 * v
        out[:, :, 2:] += 0.25 * v
        return out

    origin = samples[:, rows]
    along = unit((origin[:, :, -1] - origin[:, :, 0]).mean(1))
    across = (origin[:, -1] - origin[:, 0]).mean(1)
    across = unit(across - along * dot(along, across))[:, None, None]
    toe, spacing, transverse = 12150000, 286000, 48500
    curvature = np.full((1, 3, rows.shape[1] - 2, 1), 4080000.0)
    curvature[:, :1, :4] *= 1.65
    rolling = 37000000 * np.array([1.5, 1.0, 1.0])[None, :, None, None]
    per_mm, rolling_per_mm = 0.022, 0.025
    ridge = samples[0, fold]
    tangents = np.diff(ridge, axis=0)
    minimum = norm(tangents) * 0.65
    tangent = unit(tangents)
    # The seven intervals along the outside of the bend, from cheek to seam.
    reach = 1.215 * np.array([6.7, 8.0, 6.5, 6.1, 3.8, 2.8, 2.4])[:, None]

    def evaluate(p, g):
        strip = p[:, rows]
        steps = np.diff(strip, axis=2)
        lengths = norm(steps)
        heading = steps / lengths
        # The negative-X solve reaches the center normally, without reversing
        # its turn in the common rail plane. The other side mirrors the shift.
        end = heading[:, :, -1:] - [1.0, 0.0, 0.0]
        ratio = np.diff(np.log(lengths), axis=2)
        peak = ratio - np.clip(ratio, -0.218, 0.218)
        slope = dot(heading, across)
        overshoot = np.maximum(across[..., :1] - slope - 0.028, 0)
        reverse = np.maximum(np.diff(slope, axis=2) + 0.023, 0)
        # A small bend at a very short edge is still a visible kink. Bound
        # turning per unit arc length, including the derivative of the span.
        change = np.diff(heading, axis=2)
        span = 0.5 * (lengths[:, :, 1:] + lengths[:, :, :-1])
        kink = np.maximum(norm(change) - per_mm * span, 0)
        # Avoid concentrating several individually acceptable bends in a
        # short run on the front rail. Average vectors before taking norms.
        accel = average(change)
        clump = np.maximum(norm(accel) - rolling_per_mm * average(span), 0)
        squeeze = np.minimum(lengths[:, :1] - 3.85, 0)
        cost = (
            toe * np.sum(end**2)
            + spacing * np.sum(peak**2)
            + 169000000 * np.sum(reverse**2)
            + np.sum(curvature * kink**2)
            + np.sum(rolling * clump**2)
            + 147000 * np.sum(squeeze**2)
            + 600000 * np.sum(overshoot**2)
        )
        shrink = 0.5 * per_mm * curvature * kink
        shrink += 0.5 * rolling_per_mm * spread(rolling * clump)
        dl = np.zeros_like(lengths)
        dl[:, :, 1:] -= shrink
        dl[:, :, :-1] -= shrink
        dl[:, :1] += 147000 * squeeze
        d = (adj(169000000 * reverse) - 600000 * overshoot) * across
        d += adj(curvature * kink * unit(change))
        d += adj(spread(rolling * clump * unit(accel)))
        d[:, :, -1:] += toe * end
        d += heading * (adj(spacing * peak) - dot(heading, d))
        g[rows] += adj(d / lengths + dl * heading).sum(0)

        # Both intervals of a cross-section should point in the same
        # direction, but can change width independently as the chin narrows.
        posts = np.diff(strip, axis=1)
        widths = norm(posts)
        axis = posts / widths
        turn = axis[:, 0] - axis[:, 1]
        change = np.diff(widths, axis=2)
        abrupt = change - np.clip(change, -0.24, 0.24)
        cost += transverse * (np.sum(turn**2) + np.sum(abrupt**2))
        d = np.stack((turn, -turn), axis=1)
        dp = transverse * ((d - axis * dot(axis, d)) / widths + adj(abrupt) * axis)
        g[rows[1:]] += dp.sum(0)
        g[rows[:-1]] -= dp.sum(0)

        # Preserve the order and local direction of the split-normal ridge.
        offset = p[0, fold] - ridge
        far = np.maximum(norm(offset) - 1.1, 0)
        step = np.diff(p[0, fold], axis=0)
        span = dot(step, tangent)
        short = np.minimum(span - minimum, 0)
        drift = step - span * tangent
        interval = np.diff(np.log(norm(step)), axis=0)
        warp = interval - np.clip(interval, -0.48, 0.48)
        cost += (
            3000 * np.sum(warp**2)
            + 5500 * np.sum(far**2)
            + 30000 * np.sum(short**2)
            + 3400 * np.sum(drift**2)
        )
        ds = np.zeros_like(span)
        ds[1:] += 3000 * warp
        ds[:-1] -= 3000 * warp
        dg = 30000 * short * tangent + 3400 * drift + ds * unit(step) / norm(step)
        g[fold] += 5500 * unit(offset) * far
        g[fold[:-1]] -= dg
        g[fold[1:]] += dg
        lip = np.diff(p[0, edge], axis=0)
        over = np.maximum(norm(lip) - reach, 0)
        stretch = 500 * unit(lip) * over
        g[edge[1:]] += stretch
        g[edge[:-1]] -= stretch
        return cost + 500 * np.sum(over**2)

    return evaluate
