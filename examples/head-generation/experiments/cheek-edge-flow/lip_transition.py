"""Two short support courses between the lower oral ribbon and the cheek."""


def transition_frame(cells, hard, mouth, chin):
    """Follow both opposite edges together; never choose by distance or numbering."""
    import numpy as np

    across = {}
    for q in cells:
        for i, a in enumerate(q):
            b, c, d = q[(i + 1) % 4], q[(i + 2) % 4], q[i - 1]
            across.setdefault((a, b), []).append((d, c))
            across.setdefault((b, a), []).append((c, d))
    line = mouth["rim"][20:23][::-1]
    inner = set(mouth["inside"])

    def trace(inward, count):
        chain = [line]
        for _ in range(count):
            column = []
            for j, edge in enumerate(zip(chain[-1], chain[-1][1:])):
                choices = across.get(edge, [])
                if len(choices) != 2:
                    raise ValueError("Missing or branched lip course")
                if len(chain) == 1:
                    choices = [t for t in choices if inner.issuperset(t) == inward]
                else:
                    choices = [t for t in choices if t != tuple(chain[-2][j : j + 2])]
                if len(choices) != 1 or (column and choices[0][0] != column[-1]):
                    raise ValueError("Inconsistent lip course")
                column.extend(choices[0][int(j > 0) :])
            chain.append(column)
        return chain

    frame = np.array(trace(False, 5)[::-1] + trace(True, 2)[1:]).T
    if (
        frame.shape != (3, 8)
        or len(set(frame.flat)) != 24
        or not hard.isdisjoint(frame.flat)
        or frame[0, :3].tolist() != [row[0] for row in chin["rails"][::-1]]
    ):
        raise ValueError("Lip course missed the chin entry")
    return frame


def transition_grid(frame, added):
    """Split six long spans on each wing and close both ends with 3/5 pairs."""
    import numpy as np

    a, b, c = frame
    u, v = added.reshape(2, 6)
    core = np.stack((a[1:-1], u, b[1:-1], v, c[1:-1]))
    quads = (
        np.stack((core[:-1, :-1], core[:-1, 1:], core[1:, 1:], core[1:, :-1]), axis=2)
        .reshape(-1, 4)
        .tolist()
    )
    for j, k in ((0, 1), (-1, -2)):
        caps = (
            [a[j], a[k], u[j], b[j]],
            [b[j], u[j], b[k], v[j]],
            [b[j], v[j], c[k], c[j]],
        )
        quads.extend(q if j == 0 else q[::-1] for q in caps)
    rim = np.r_[a, b[-1], c[::-1], b[0]]
    return core, np.array(quads), np.r_[b[1:-1], added], rim


def transition_seed(points, motion, frame):
    """Begin at half spans. Leave room for the valence changes at both tips."""
    import numpy as np

    def seed(x):
        halves = (x[frame[1]] + x[frame[::2]]) / 2
        samples = halves[:, 1:-1].copy()
        samples[:, [0, -1]] += 0.27 * (halves[:, [0, -1]] - samples[:, [0, -1]])
        return np.vstack((x, samples.reshape(-1, 3)))

    base = seed(points)
    ends, next_row = frame[1, [1, -2]], frame[1, [2, -3]]
    base[ends] += 0.235 * (base[next_row] - base[ends])
    return base, seed(motion)


def transition_pressure(panel, core, quality):
    """Penalize cumulative turn as well as local kinks on all four through lines."""
    from types import SimpleNamespace

    import numpy as np

    added = core[1::2]
    paths = panel.stations
    new = np.isin(paths, added).any(1)
    along = np.array([np.isin(paths, row).sum(1) for row in core.T])
    tracks = along[1:-1] >= 2
    if not (tracks.sum(1) == 5).all() or (tracks.sum(0) > 1).any():
        raise ValueError("Broken lower lip through line")
    limit = panel.turn - 0.0009
    limit[:, new] = 0.425
    limit[:, new & np.isin(paths[:, 1], core[-1, 1:-1])] = 0.24
    weight = np.where(new, 1.5e8, 4.0e9)[None, :, None]
    gain = np.where(np.isin(paths[:, 1], added), 1.5e6, 2.1e6)[None, :, None]
    through = (along == 3).any(0)
    balance = 350000 * np.where(new, np.where(through, 1.0, 1.85), 0.25)[None, :, None]

    def stations(turn, pitch):
        excess = np.maximum(turn - limit, 0)
        kink = np.maximum(turn - 0.572, 0)
        soft = np.maximum(turn - 0.186, 0)
        wide = pitch - np.clip(pitch, -0.459, 0.459)
        long = pitch - np.clip(pitch, -0.775, 0.775)
        profile = np.sqrt(turn**2 + 0.0025)
        arc = np.maximum(tracks @ profile - 0.36, 0)
        cost = np.sum(
            weight * excess**2
            + 1.5e7 * kink**2
            + gain * soft**2
            + 435000 * wide**2
            + 4e6 * long**2
            + balance * turn**2
        ) + 4.5e6 * np.sum(arc**2)
        force = weight * excess + 1.5e7 * kink + gain * soft + balance * turn
        force += (tracks.T @ (4.5e6 * arc)) * turn / profile
        return cost, force, 435000 * wide + 4e6 * long

    guard, _ = quality(panel)
    on = np.isin(panel.cells, added).any(1)[None, :, None, None]
    floor = np.where(
        on, 0.67, np.minimum(0.75, panel.sine.min(2, keepdims=True) - 0.009)
    )

    def corners(sine, length):
        cost, bound, pull = guard(sine, length)
        narrow = np.minimum(sine - floor, 0)
        acute = np.minimum(sine - 0.785, 0) * on
        short = np.minimum(length - 1.6, 0) * on
        cost += 2e7 * np.sum(4 * narrow**2 + acute**2) + 340000 * np.sum(short**2)
        return cost, bound + 2e7 * (4 * narrow + acute), pull + 340000 * short

    local = np.isin(panel.pairs, added).any((1, 2))
    ridge = np.where(local[None, :, None], 0.14, np.minimum(panel.jump + 0.009, 0.205))

    def hinges(size):
        a = np.maximum(size - ridge, 0)
        b = np.maximum(size - 0.19, 0)
        return 1e7 * np.sum(a * a) + 2e8 * np.sum(b * b), 1e7 * a + 2e8 * b

    fresh = np.isin(panel.active, added)[:, None]
    return SimpleNamespace(
        stations=stations,
        corners=corners,
        hinges=hinges,
        guide=None,
        scale=0.35,
        hold=2.9e7,
        drag=np.where(fresh, 6600, 39800),
        penalty=3e6,
        radius=np.where(fresh, 1.9, 1.2),
        steps=1100,
        motion=1.75,
        joint=3e6,
        diff=1e5,
    )


def transition_descent(descent, count, objective, shape, steps):
    """The six old samples have one shared shift, not two independent poses."""
    import numpy as np

    _, size, width = shape

    def expand(y):
        return np.stack((y[:size], np.vstack((y[size:], y[count:size]))))

    def combined(y):
        value, g = objective(expand(y))
        g[0, count:] += g[1, count:]
        return value, np.vstack((g[0], g[1, :count]))

    offset, cost, n = descent(combined, (size + count, width), steps)
    return expand(offset), cost, n
