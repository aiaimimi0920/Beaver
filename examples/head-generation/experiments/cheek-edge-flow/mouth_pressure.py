"""Couple the fan's closed and open shapes, without moving the lip seal."""


def mouth_strain(panel):
    """Bound principal stretch at the center and at each corner of each quad."""
    import numpy as np

    cells = np.searchsorted(panel.ids, panel.cells)
    stencil = 0.5 * np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]])
    # A center sample alone misses the peak stretch on the actual lip edge.
    # Use one-sided bilinear tangents at each corner of the material chart.
    corner = np.array([[-1, -1], [1, 0], [0, 0], [0, 1]])
    stencil = np.stack([stencil, *(np.roll(corner, i, 0) for i in range(4))])

    def evaluate(poses, g):
        q = poses[[0, -1]][:, cells]
        jac = q.transpose(0, 1, 3, 2)[:, None] @ stencil[:, None]
        # The right singular vectors in the neutral tangent basis are the
        # extremal material directions. Pull back through BOTH endpoints:
        # increasing a neutral edge can itself cause a pinched open pose.
        _, r = np.linalg.qr(jac[0])
        inv = np.linalg.inv(r)
        _, sigma, vt = np.linalg.svd(jac[1] @ inv, full_matrices=False)
        soft = np.minimum(sigma[0] - 0.794, 0)
        hard = np.minimum(sigma[0] - 0.568, 0)
        high = np.maximum(sigma[0] - 3.03, 0)
        cost = np.sum(770000 * soft**2 + 125_000_000 * hard**2 + 3120000 * high**2)
        force = 770000 * soft + 125_000_000 * hard + 3120000 * high
        tip = np.maximum(sigma[1:] - 3.4, 0)
        pinch = np.minimum(sigma[1:] - 0.486, 0)
        cost += np.sum(1560000 * tip**2 + 450000 * pinch**2)
        force = np.concatenate((force[None], 1560000 * tip + 450000 * pinch))
        v = inv @ vt.swapaxes(-1, -2)
        weights = np.stack((-force * sigma, force / sigma))
        pull = (
            ((jac @ v) * weights[..., None, :])
            @ v.swapaxes(-1, -2)
            @ stencil[:, None].swapaxes(-1, -2)
        )
        for grid, dx in zip(g, pull.sum(1), strict=True):
            np.add.at(grid, cells.ravel(), dx.swapaxes(-1, -2).reshape(-1, 3))
        # The sealed corners move vertically. Restrain the lateral slide
        # of the surrounding skin independently of its vertical travel.
        x = poses[-1, :, 0] - poses[0, :, 0]
        slip = x - np.clip(x, -0.62, 0.62)
        term = 256000 * slip + 4900 * x
        g[1, :, 0] += term
        g[0, :, 0] -= term
        return cost + 256000 * np.sum(slip**2) + 4900 * np.sum(x**2)

    return evaluate


def mouth_pressure(panel):
    from types import SimpleNamespace

    import numpy as np

    # Guard the continuation through the rim as well as the new stations.
    rim = ~np.isin(panel.stations[:, 1], panel.active)
    gain = 250000 * np.where(rim[None, :, None], 5.6, 1.0)

    def stations(turn, pitch):
        curve = np.maximum(turn - 0.14, 0)
        high = np.maximum(turn - 0.354, 0)
        near = np.maximum(turn - 0.235, 0)
        over = pitch - np.clip(pitch, -0.394, 0.394)
        peak = pitch - np.clip(pitch, -0.785, 0.785)
        cost = (
            np.sum(gain * curve**2)
            + 119_000_000 * np.sum(high**2)
            + 505000 * np.sum(near**2)
        )
        cost += 560000 * np.sum(over**2) + 21000 * np.sum(pitch**2)
        cost += 23_000_000 * np.sum(peak**2)
        return (
            cost,
            gain * curve + 119_000_000 * high + 505000 * near,
            560000 * over + 21000 * pitch + 23_000_000 * peak,
        )

    def corners(sine, length):
        low = np.minimum(sine - 0.745, 0)
        soft = np.minimum(sine - 0.94, 0)
        tip = np.minimum(sine - 0.653, 0)
        short = np.minimum(length - 0.677, 0)
        extra, pull = panel.aspect(length, 1.11, 1.36, 98000, 11 * 98000)
        cost = (
            8500000 * np.sum(low**2)
            + 585000 * np.sum(soft**2)
            + 22_300_000 * np.sum(short**2)
            + 36_700_000 * np.sum(tip**2)
            + extra
        )
        bound = 8500000 * low + 585000 * soft + 36_700_000 * tip
        return cost, bound, 22_300_000 * short + pull

    def hinges(size):
        high = np.maximum(size - 0.177, 0)
        smooth = np.maximum(size - 0.108, 0)
        cost = (
            39_000_000 * np.sum(high**2)
            + 680000 * np.sum(smooth**2)
            + 24000 * np.sum(size**2)
        )
        return cost, 39_000_000 * high + 680000 * smooth + 24000 * size

    return SimpleNamespace(
        stations=stations,
        corners=corners,
        hinges=hinges,
        guide=mouth_strain(panel),
        scale=0.25,
        hold=2150000,
        drag=2550,
        penalty=2770000,
        radius=1.94,
        motion=1.0,
        joint=20000,
        diff=4700,
        steps=1250,
    )
