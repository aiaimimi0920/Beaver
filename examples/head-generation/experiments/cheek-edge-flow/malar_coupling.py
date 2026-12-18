"""Couple the two horizontal blink rails and their eight crossing stations."""


def couple_malar(fit, points, blink, rails, cells, descent):
    import numpy as np

    lanes = np.asarray(fit["lanes"])
    rails = rails[np.isin(rails, lanes).any(1)]
    cells = cells[np.isin(cells, lanes).any(1)]
    ids = np.unique(np.r_[cells.ravel(), rails.ravel()])
    grid = np.searchsorted(ids, cells)
    free = np.searchsorted(ids, lanes.ravel())
    a, b, c = np.searchsorted(ids, rails).T

    # The two diagonal vectors describe the quad's tangent map at its
    # center. Its smaller in-plane singular value detects compression
    # hidden by simultaneous stretching in the other direction.
    def axes(p):
        u, v, w, r = p[grid].transpose(1, 0, 2)
        return np.stack((w - u, r - v), axis=2)

    def norm(x):
        return np.linalg.norm(x, axis=-1)

    rest = points[ids]
    inverse = np.linalg.pinv(axes(rest))
    motion = np.zeros_like(rest)
    motion[:, 2] = [blink(i) for i in ids]
    motion[free, 2] += np.ravel(fit["lift_mm"])
    pose = np.array([0.125, 0.5, 1])[:, None, None]
    base = rest + pose * motion

    def metrics(x):
        p = base.copy()
        p[:, free] += pose * x.reshape(-1, 3)
        e, f = p[:, b] - p[:, a], p[:, c] - p[:, b]
        u, v = norm(e), norm(f)
        angle = norm(e / u[..., None] - f / v[..., None])
        stretch = np.linalg.svd(axes(p[-1]) @ inverse, compute_uv=False)[:, 1]
        return np.r_[
            angle.ravel(),
            u[-1] / norm(rest[b] - rest[a]) - 0.91,
            v[-1] / norm(rest[c] - rest[b]) - 0.91,
            (stretch - 0.86) * 3,
        ]

    # Each lane contributes two successive turns. Each cross rail passes
    # through one station from both lanes, in either orientation.
    target = np.isin(rails, lanes).all(1) | (
        np.isin(rails, lanes[:, 0]).any(1) & np.isin(rails, lanes[:, 1]).any(1)
    )
    if target.sum() != 12:
        raise ValueError("Incomplete crossing blink rails")
    n = len(rails) * len(pose)
    size = lanes.size * 3
    y = metrics(np.zeros(size))
    jac = np.array([(metrics(dx) - y) / 1e-5 for dx in np.eye(size) * 1e-5])
    bound = np.where(target, -0.0025, 0.002) * pose[:, :, 0]
    weight = np.where(target, 10000, 500)

    def loss(x):
        change = x @ jac
        over = np.maximum(change[:n].reshape(bound.shape) - bound, 0)
        squeeze = np.minimum(y[n:] + change[n:], 0)
        cost = np.sum(weight * over**2) + 3 * squeeze @ squeeze + 0.25 * (x @ x)
        grad = jac @ np.r_[(weight * over).ravel(), 3 * squeeze] + 0.25 * x
        return cost, 2 * grad

    shift = descent(loss, (size,), 360)[0]
    result = metrics(shift)
    delta = (result[:n] - y[:n]).reshape(bound.shape)
    shift = shift.reshape(*lanes.shape, 3)
    if (
        not np.isfinite(result).all()
        or norm(shift).max() > 0.06
        or (delta[:, target] >= 0).any()
    ):
        raise ValueError("Unstable coupled malar motion")
    fit["coupled_mm"] = shift.tolist()
    shift[:, :, 2] += fit["lift_mm"]
    return shift / 1000
