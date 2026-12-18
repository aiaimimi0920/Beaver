"""Fair three chin rows at physical scales, including their stop at the fold."""


def chin_arc_guide(panel, ids):
    """Fixed 4/8 mm windows, independent of edge count. Return half-gradients."""
    import numpy as np

    norm, dot = panel.norm, panel.dot
    rows = np.searchsorted(panel.ids, ids)
    if rows.shape != (3, 11) or not np.array_equal(panel.ids[rows], ids):
        raise ValueError("Incomplete chin rows")
    spans = np.array([4.0, 8.0])[:, None]
    count = 65
    fraction = np.linspace(0, 1, count)[None]
    offset = np.stack(
        [spans * (m - 2 * fraction) for m in (0.0, 1.0, 2.0)], axis=-1
    ).reshape(1, -1)
    phase = np.broadcast_to(fraction[:, :, None], (2, count, 3)).reshape(1, -1)
    # Lower pressure for the tighter, shorter bottom row. Limit peaks
    # separately so they cannot move to the next edge or the center fold.
    weight = np.array([3, 1, 1, 1, 1])[:, None] * [1.62, 1.0, 0.85]
    gain = (
        3.0e6 * weight.reshape(-1, 1, 1, 1) * np.array([1.75, 1.0]).reshape(1, 2, 1, 1)
    )
    target = np.array([0.110, 0.176]).reshape(1, 2, 1, 1)
    cap = np.tile(
        np.radians([[8.8, 14.4], [6.88, 12.4], [6.55, 11.38]]), (len(weight), 1)
    )
    cap[3::3] = [0.116, 0.215]
    gain[0::3] *= 2.0
    cap = cap.reshape(-1, 2, 1, 1)
    # Project into the actual 30 degree, low-angle inspection camera.
    yaw, pitch = np.radians([30, -40])
    a, b = np.cos([yaw, pitch])
    s, t = np.sin([yaw, pitch])
    screen = np.array([[a, -s * b, s * t], [0, -t, -b]])
    seam = np.tile(np.radians([5.2, 9.9, 16.3]) * 0.5, len(weight))[:, None]
    approach = np.tile(np.radians([12.0, 16.2, 23.8]) * 0.5, len(weight))[:, None]

    def unit(v):
        return v / norm(v)

    def back(force, axis, length):
        return (force - dot(axis, force) * axis) / length

    def stop_angle(vector, angle, scale):
        # The two sides of the protected fold meet by reflection, not
        # through a four-valent station. Measure the half-angle to X.
        tangent = unit(vector)
        plane = tangent * [0, 1, 1]
        over = np.maximum(norm(plane) - np.sin(angle), 0)
        return scale * np.sum(over**2), back(
            scale * over * unit(plane), tangent, norm(vector)
        )

    def guide(x, g):
        lines = x[:, rows]
        diff = np.diff(lines, axis=2).reshape(-1, 10, 3)
        lengths = norm(diff)
        axes = diff / lengths
        stop = np.cumsum(lengths[:, :, 0], axis=1)
        if stop[:, -1].min() <= 16:
            raise ValueError("Short chin row")
        at = offset + phase * stop[:, -1:]
        share = np.clip(
            (at[:, :, None] - stop[:, None, :]) / lengths[:, None, :, 0] + 1, 0.0, 1.0
        )
        pts = (share @ diff).reshape(len(axes), 2, count, 3, 3)
        a, b = np.moveaxis(np.diff(pts, axis=3), 3, 0)
        u, v = unit(a), unit(b)
        change = v - u
        turn = norm(change)
        excess = np.maximum(turn - target, 0)
        spike = np.maximum(turn - cap, 0)
        cost = np.sum(gain * (excess**2 + 13 * spike**2))
        pull = gain * (excess + 13 * spike) * unit(change)
        da = -back(pull, u, norm(a))
        db = back(pull, v, norm(b))
        for k, budget, scale in [(0, 0.026, 4e8), (1, 0.075, 3.5e8)]:
            extra, grad = stop_angle(b[:, k, -1], seam + budget, scale)
            cost += extra
            db[:, k, -1] += grad
        grad = np.stack((-da, da - db, db), axis=3).reshape(len(axes), -1, 3)
        edge = np.minimum((share >= 1.0).sum(2), 9)
        tangent = axes[np.arange(len(axes))[:, None], edge]
        # As a vertex moves, both the total arc length and every previous
        # partial length change. Include both terms at the sampled edge.
        de = share.swapaxes(1, 2) @ grad + axes * (
            (phase[:, :, None] - share).swapaxes(1, 2) @ dot(grad, tangent)
        )
        # A flatter last edge alone can displace the kink onto its neighbour.
        # Limit the approach chord as well, without sliding the crease.
        for n, angle, scale in [(1, seam, 8e9), (2, approach, 3e9)]:
            extra, tail = stop_angle(diff[:, -n:].sum(1), angle, scale)
            de[:, -n:] += tail[:, None]
            cost += extra

        # No reversal of the three screen-space slopes during speech.
        heading = axes @ screen.T
        theta = np.arctan2(heading[:, :, 1], heading[:, :, 0])
        over = np.maximum(np.diff(theta, axis=1) + 0.01, 0)
        cost += 3e8 * np.sum(over**2)
        dt = np.zeros_like(theta)
        dt[:, 1:] += 3e8 * over
        dt[:, :-1] -= 3e8 * over
        cross = heading[:, :, ::-1] * [-1.0, 1.0]
        de += (cross * dt[:, :, None] / (lengths * dot(heading, heading))) @ screen
        de = de.reshape(*lines.shape[:2], 10, 3)
        g[rows[:, 1:]] += de.sum(0)
        g[rows[:, :-1]] -= de.sum(0)

        # The two gaps should spread gradually and turn together.
        step = np.diff(lines, axis=1)
        width = norm(step)
        axis = step / width
        delta = np.diff(width, axis=2)
        loss = delta - np.clip(delta, -0.26, 0.26)
        dv = axis[:, 0] - axis[:, 1]
        high = np.maximum(norm(dv) - 0.127, 0)
        cost += 135000 * np.sum(loss**2) + 1.5e7 * np.sum(high**2)
        force = 1.5e7 * high * unit(dv)
        dp = back(np.stack([force, -force], axis=1), axis, width)
        dp[:, :, 1:] += 135000 * loss * axis[:, :, 1:]
        dp[:, :, :-1] -= 135000 * loss * axis[:, :, :-1]
        g[rows[1:]] += dp.sum(0)
        g[rows[:-1]] -= dp.sum(0)
        return cost

    return guide


def chin_arc_pressure(panel, chin, quality):
    from types import SimpleNamespace

    import numpy as np

    rows = np.asarray(chin["rails"])
    triples = np.lib.stride_tricks.sliding_window_view(rows, 3, axis=1)
    lines = {tuple(sorted(t)) for t in triples.reshape(-1, 3)}
    paths = panel.stations
    along = np.array([tuple(sorted(t)) in lines for t in paths])
    inside = np.isin(paths, chin["inside"]).any(1)
    lower = np.isin(paths[:, 1], rows[2, 4:]) & np.isin(paths, rows[1]).any(1)
    old = panel.turn
    roof = old - 0.00155
    roof[:, inside] = np.minimum(old[:, inside] + 0.025, 0.645)
    roof[:, along & inside] = np.minimum(old[:, along & inside] + 0.008, 0.103)
    roof[:, along & ~inside] = old[:, along & ~inside] + 0.006
    roof[:, lower] = np.minimum(roof[:, lower], 0.697)
    weight = np.full_like(old, 4e9)
    weight[:, inside] = 5e6
    weight[:, along & inside] = 1.7e8
    weight[:, lower] = 4e7

    def stations(turn, pitch):
        excess = np.maximum(turn - roof, 0)
        high = np.maximum(turn - 0.3, 0)
        # Only the genuine through-stations crossing from row three to
        # the underside. Do not straighten the horizontal arc or a pole.
        knee = np.maximum(turn - 0.33, 0) * lower[None, :, None]
        worse = np.maximum(turn - old - 0.012, 0)
        stretch = (pitch - np.clip(pitch, -0.345, 0.345)) * along[None, :, None]
        delta = pitch - panel.pitch
        cost = np.sum(
            weight * excess**2
            + 1.2e7 * knee**2
            + 2e8 * worse**2
            + 66000 * high**2
            + 1e6 * stretch**2
            + 18000 * delta**2
        )
        return (
            cost,
            weight * excess + 1.2e7 * knee + 2e8 * worse + 66000 * high,
            1e6 * stretch + 18000 * delta,
        )

    shape, _ = quality(panel)
    between = np.isin(panel.cells, rows).all(1)
    floor = np.minimum(panel.sine - 0.004, 0.71)
    floor[:, between] = np.clip(panel.sine[:, between] - 0.01, 0.774, 0.936)

    def corners(sine, length):
        cost, g, stretch = shape(sine, length)
        low = np.minimum(sine - floor, 0.0)
        return cost + 1.8e7 * np.sum(low**2), g + 1.8e7 * low, stretch

    slope = panel.jump + np.where(panel.jump > 0.45, -0.005, 0.018)

    def hinges(size):
        excess = np.maximum(size - slope, 0)
        high = np.maximum(size - 0.22, 0)
        cost = np.sum(1.6e8 * excess**2 + 15000 * high**2)
        return cost, 1.6e8 * excess + 15000 * high

    slides = np.isin(panel.active, rows)[:, None]
    return SimpleNamespace(
        stations=stations,
        corners=corners,
        hinges=hinges,
        guide=chin_arc_guide(panel, rows),
        scale=0.48,
        hold=np.where(slides, 220000, 550000),
        drag=np.where(slides, 6300, 12000),
        penalty=2.4e7,
        radius=np.where(slides, 0.49, 0.4),
        steps=1050,
    )
