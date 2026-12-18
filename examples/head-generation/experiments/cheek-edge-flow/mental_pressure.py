"""Directional fairness and signed corner clearance for the lower facial courses."""


def mental_pressure(rest, grid, free, interior, source, skin, network, sample, ops):
    import numpy as np

    dot, norm, scatter = ops(len(rest))
    through, pairs = network(grid.tolist())
    through = np.asarray(through)
    keep = np.isin(through, free).any(1)
    local = np.full(len(through), -1)
    local[keep] = np.arange(keep.sum())
    pairs = np.asarray(pairs)[:, :2]
    across = local[pairs[keep[pairs].all(1)]]
    a, b, c = through[keep].T
    edges = {(i, y): k for k, (x, y, z) in enumerate(zip(a, b, c)) for i in (x, z)}
    along = [
        (k, edges[y, i])
        for (i, y), k in edges.items()
        if (y, i) in edges and k < edges[y, i]
    ]
    first, last = np.vstack((across, along)).T
    weights = np.where(np.arange(len(first)) < len(across), 1.1, 2.4)[:, None]
    _, _, gather = ops(len(b))
    posts = np.r_[a, b, c]

    def tangent(g, u):
        return g - dot(g, u) * u

    # More columns alone can reduce the turn per edge while leaving a
    # peaked cross-section. Also constrain chords two and three bays long
    # across the underside, stopping before a junction or open perimeter.
    x, y, z = rest[b].T
    link = {(i, j): k for l, j, r in through for i, k in ((l, r), (r, l))}
    center = (y > -69) & (y < -37) & (z < 1541) & (abs(x) < 8)
    span = []
    for i, j, k in through[keep][center & (abs(rest[a, 0] - rest[c, 0]) > 3)]:
        u, v = j, j
        for cap in (0.0285, 0.060, 0.1185):
            span.append((i, j, k, cap))
            if (u, i) not in link or (v, k) not in link:
                break
            u, i, v, k = i, link[u, i], k, link[v, k]
    if span:
        left_end, middle, right_end, caps = map(np.asarray, zip(*span))
        combined = np.r_[left_end, middle, right_end]
        stiffness = 450 * np.where(abs(rest[middle, :1]) < 0.01, 1.0, 0.65)

    def cross_section(w):
        e, f = w[middle] - w[left_end], w[right_end] - w[middle]
        h, k = norm(e), norm(f)
        u, v = e / h, f / k
        bend = v - u
        excess = np.maximum(dot(bend, bend) - caps[:, None], 0)
        force = 4 * stiffness * excess * bend
        g, j = tangent(force, u) / h, tangent(force, v) / k
        return np.sum(stiffness * excess**2), scatter(
            combined, np.vstack((g, -g - j, j))
        )

    # A vanishing projected edge at the silhouette has no stable direction.
    # Leave it to the spatial term rather than straightening a grazing view.
    views = []
    for angle, mask, weight in (
        (-24, (y < -73) & (z > 1533) & (z < 1562), 2.6),
        (-82, (z < 1548) & (y > -70), 8.0),
        (None, (y > -64) & (z < 1568) & (abs(x) > 4), None),
    ):
        tail = None
        if angle is None:
            frame = np.eye(3)[:, 1:]
            limit = 0.09
        else:
            tilt = np.radians(angle)
            frame = np.array([[1.0, 0.0], [0.0, np.sin(tilt)], [0.0, np.cos(tilt)]])
            limit = 0.46
        for edge in (rest[b] - rest[a], rest[c] - rest[b]):
            mask &= norm(edge @ frame)[:, 0] > limit * norm(edge)[:, 0]
        # A soft cap on squared tangent change keeps the turn distributed
        # over several cells. The rolled edge itself must still be free to turn.
        if angle is None:
            tail = y[mask, None] > -32.5
            weight = np.where(tail, 9.0, 4.0)
            cap, guard = np.where(tail, 0.010, 0.046), np.where(tail, 5400.0, 430.0)
        elif angle == -82:
            sole_zone = (abs(x) < 26) & (y > -69) & (y < -32) & (z < 1541)
            cap, guard = 0.003, 1700.0 * sole_zone[mask, None]
        else:
            cap, guard = 0.05, 100.0
        views.append((frame, mask, weight, cap, guard, tail))

    rear = ((y > -62) & (abs(x) > 9))[:, None]
    crossing = ((abs(x) < 0.001) & (rest[a, 0] * rest[c, 0] < 0))[:, None]
    scale = np.where(crossing, 2.1, np.where(rear, 4.0, 1.0))
    limit = np.where(y[:, None] > -31.8, 0.053, 0.028)
    edge_rows = ((y > -38) & (abs(x) > 8))[:, None]

    def paths(w, settled=True):
        e, f = w[b] - w[a], w[c] - w[b]
        h, k = norm(e), norm(f)
        u, v = e / h, f / k
        bend = v - u
        pitch = np.log(k / h)
        sq = dot(bend, bend)
        loss = np.sum(scale * sq * (1.1 + 4.0 * sq) + 0.4 * pitch**2)
        grad = scale * bend * (2.2 + 16.0 * sq)
        # Keep the already smooth rear jaw out of the lip turn's runout.
        hit = np.maximum(sq - limit, 0) * rear
        loss += 1050 * np.sum(hit**2)
        grad += 4200.0 * hit * bend
        stretch = 0.8 * pitch
        if settled:
            cap = np.where(limit < 0.04, 0.032, 0.041)
            hit = np.maximum(sq - cap, 0) * rear * (y[:, None] < -27)
            loss += 15100 * np.sum(hit**2)
            grad += 60400 * hit * bend
            # Do not push the old length jump into the last open row.
            excess = (pitch - np.clip(pitch, -0.31, 0.31)) * edge_rows
            loss += 16 * np.sum(excess**2)
            stretch += 32 * excess
        diff = bend[first] - bend[last]
        force = weights * diff
        loss += np.sum(diff * force)
        grad += 2 * (gather(first, force) - gather(last, force))
        g = (tangent(grad, u) + stretch * u) / h
        j = (tangent(grad, v) + stretch * v) / k
        for frame, mask, power, cap, guard, tail in views if settled else views[:2]:
            s, t = e[mask] @ frame, f[mask] @ frame
            h, k = np.sqrt(dot(s, s) + 0.09), np.sqrt(dot(t, t) + 0.09)
            u, v = s / h, t / k
            bend = v - u
            sq = dot(bend, bend)
            loss += np.sum(power * sq * (1 + 3.0 * sq))
            force = power * (2 + 12 * sq) * bend
            if settled:
                excess = np.maximum(sq - cap, 0)
                loss += np.sum(guard * excess**2)
                force += 4 * guard * excess * bend
            g[mask] += tangent(force, u) @ frame.T / h
            j[mask] += tangent(force, v) @ frame.T / k
            if tail is not None:
                # The last open row can bunch up in profile even with
                # reasonable spatial spacing. Use the same grazing cutoff.
                ratio = np.log(k / h)
                gap = (ratio - np.clip(ratio, -0.4, 0.4)) * tail
                loss += 6 * np.sum(gap**2)
                g[mask] += (12 * gap * u) @ frame.T / h
                j[mask] += (12 * gap * v) @ frame.T / k
        total = scatter(posts, np.vstack((g, -g - j, j)))
        if settled and span:
            fairness, field = cross_section(w)
            loss += fairness
            total += field
        return loss, total

    cells = grid[np.isin(grid, free).any(1)]
    hit, _ = sample(source, skin, rest[cells].mean(1))
    p, q, r = source[skin[hit]].transpose(1, 0, 2)
    normal = np.cross(q - p, r - p)
    normal /= norm(normal)
    # First untangle against the oriented skin, then carry each quad's own
    # plane through speech. Historic neighbours may list corners in reverse.
    d = np.roll(rest[cells], -1, 1) - rest[cells]
    avg = np.cross(np.roll(d, 1, 1), d).mean(1)
    normal *= np.where(
        np.isin(cells, interior).any(1)[:, None], 1, np.sign(dot(avg, normal))
    )
    plane = np.repeat(normal, 4, 0)
    corner = cells.ravel()
    left, right = np.roll(cells, 1, 1).ravel(), np.roll(cells, -1, 1).ravel()
    turns = np.r_[left, corner, right]

    def clearance(w, settled=True):
        e, f = w[corner] - w[left], w[right] - w[corner]
        base = plane
        if settled:
            normal = np.cross(e, f).reshape(-1, 4, 3).mean(1)
            unit = normal / norm(normal)
            base = np.repeat(unit, 4, 0)
        h, k = norm(e), norm(f)
        u, v = e / h, f / k
        sine = dot(np.cross(u, v), base)
        slack = np.minimum(sine - 0.76, 0)
        breach = np.minimum(sine - 0.56, 0)
        pitch = np.log(k / h)
        gap = pitch - np.clip(pitch, -0.75, 0.75)
        cost = np.sum(slack**2 + 135 * breach**2 + 0.15 * gap**2 + 0.008 * pitch**2)
        scale = 2 * slack + 270 * breach
        g = (
            tangent(scale * np.cross(v, base), u) - (0.3 * gap + 0.016 * pitch) * u
        ) / h
        j = (
            tangent(scale * np.cross(base, u), v) + (0.3 * gap + 0.016 * pitch) * v
        ) / k
        if settled:
            press = (scale * np.cross(u, v)).reshape(-1, 4, 3).mean(1)
            press = np.repeat(tangent(press, unit) / norm(normal), 4, 0)
            g += np.cross(f, press)
            j += np.cross(press, e)
        return cost, scatter(turns, np.vstack((-g, g - j, j)))

    return paths, clearance
