"""Equal physical windows along irregular facial arcs, in millimetres."""


def arc_windows(points, motion, weights, free, lines, *, spans=(2, 4, 6)):
    """Return one dependency row per arc, and its pose x span x arc residual."""
    import numpy as np

    def norm(v):
        return np.sqrt((v * v).sum(-1) + 1e-25)

    def unit(v):
        return v / norm(v)[..., None]

    width = max(g.shape[1] for g in lines)
    seq = np.vstack(
        [np.pad(g, ((0, 0), (0, width - g.shape[1])), mode="edge") for g in lines]
    )
    sizes = np.concatenate([np.full(len(g), g.shape[1]) for g in lines])
    starts = points[seq] + weights[:, None] * motion[seq]
    slot = np.full(len(points), len(free))
    slot[free] = np.arange(len(free))
    handles = slot[seq]
    spans = np.asarray(spans, float)[None, :, None]
    window_count = spans.shape[1]
    minimum = 2 * spans.max()
    count = len(weights) * len(seq)
    base = np.arange(count)[:, None]
    stop = np.tile(sizes, len(weights))[:, None] - 1
    # One ordered search over disjoint millimetre intervals. Padding is not
    # part of a path: never interpolate past its last real segment.
    offset = base * 100.0
    fixed = np.zeros((len(weights), 1, 3))

    def measure(delta):
        locations = starts + np.concatenate((delta, fixed), axis=1)[:, handles]
        q = locations.reshape(count, width, 3)
        lengths = norm(np.diff(q, axis=1))
        d = np.column_stack((np.zeros(count), np.cumsum(lengths, axis=1)))
        total = d[base, stop]
        if (
            (total < minimum).any()
            or (total >= 100).any()
            or ((lengths < 1e-6) & (np.arange(width - 1) < stop)).any()
        ):
            raise ValueError("Degenerate or incomplete facial arc")
        # A peak can pass from one segment to another at any of the three
        # ends. Fit those events here; the export verifier also scans interiors.
        u = d[:, None, :]
        middle = np.broadcast_to(u, (count, window_count, width))
        centers = np.clip(
            np.concatenate([u - spans, middle, u + spans], axis=2),
            spans,
            total[:, None, :] - spans,
        )
        hit = np.stack([centers - spans, centers, centers + spans], axis=-1)
        j = np.searchsorted((offset + d).ravel(), hit + offset[:, :, None, None]) - 1
        j = np.clip(j.reshape(count, -1), base * width, base * width + stop - 1).ravel()
        where = d.ravel()
        t = (hit.ravel() - where[j]) / (where[j + 1] - where[j])
        loc = q.reshape(-1, 3)
        a, b = loc[j], loc[j + 1]
        p = (a + t[:, None] * (b - a)).reshape(count, window_count, -1, 3, 3)
        x, y, z = np.moveaxis(p, 3, 0)
        turn = np.degrees(norm(unit(z - y) - unit(y - x))).max(2)
        return turn.reshape(len(weights), len(seq), window_count).transpose(0, 2, 1)

    return seq, measure
