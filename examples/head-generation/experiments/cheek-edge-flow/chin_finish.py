"""Final silhouette pass after the chin and lip charts have their real diagonals."""


def front_support(points, motion, triangles, active, envelope, *, underside=False):
    """Use every near-visible layer in 17 poses, not just the moving vertices."""
    from types import SimpleNamespace

    import numpy as np

    shape = points[triangles]
    mask = (
        (shape[:, :, 2].min(1) < 1568)
        & (shape[:, :, 0].min(1) < -14)
        & (shape[:, :, 0].max(1) > -63)
    )
    faces = triangles[mask]
    ids = np.union1d(active, faces)
    samples = points[ids] + np.linspace(0, 1, 17)[:, None, None] * motion[ids]
    choose = np.searchsorted(ids, active)
    context = SimpleNamespace(samples=samples, ids=ids, triangles=faces, points=points)
    outline = envelope(context, 2.85e8, detail=True)

    def pressure(panel):
        take = np.searchsorted(panel.ids, active)
        poses = samples.copy()

        def guide(x, g):
            # One offset per rest vertex: do not retarget MouthOpen.
            poses[:, choose] = samples[:, choose] + (x[0, take] - points[active])
            grad = np.zeros_like(poses[0])
            cost = outline(poses, grad)
            g[take] += grad[choose]
            return cost

        if underside:
            return underside_pressure(panel, guide)

        target = panel.turn - 0.00057

        def stations(turn, pitch):
            excess = np.maximum(turn - target, 0)
            span = pitch - panel.pitch
            cost = 4.2e10 * np.sum(excess**2) + 91000 * np.sum(span**2)
            return cost, 4.2e10 * excess, 91000 * span

        floor = panel.sine - 0.001

        def corners(sine, length):
            under = np.minimum(sine - floor, 0.0)
            return 2.4e7 * np.sum(under**2), 2.4e7 * under, 0.0

        cap = panel.jump + 0.004

        def hinges(size):
            high = np.maximum(size - cap, 0)
            return 4e7 * np.sum(high**2), 4e7 * high

        return SimpleNamespace(
            stations=stations,
            corners=corners,
            hinges=hinges,
            guide=guide,
            scale=0.22,
            hold=0.0,
            drag=120000,
            penalty=3e7,
            radius=0.39,
            steps=1550,
        )

    return pressure


def underside_pressure(panel, guide):
    """Release the tight rear turn without trading it for a pinch on the next row."""
    from types import SimpleNamespace

    import numpy as np

    limit = np.maximum(abs(panel.pitch), 0.72) + 0.0003
    floor = np.minimum(panel.sine - 0.001, 0.87)

    def stations(turn, pitch):
        rise = np.maximum(turn - panel.turn + 0.0002, 0)
        high = np.maximum(turn - 0.52, 0)
        worse = pitch - np.clip(pitch, -limit, limit)
        spread = pitch - np.clip(pitch, -0.74, 0.74)
        change = pitch - panel.pitch
        cost = np.sum(
            4e9 * rise**2
            + 6e7 * high**2
            + 2.6e8 * worse**2
            + 4e7 * spread**2
            + 1.5e6 * change**2
        )
        return (
            cost,
            4e9 * rise + 6e7 * high,
            2.6e8 * worse + 4e7 * spread + 1.5e6 * change,
        )

    def corners(sine, length):
        low = np.minimum(sine - floor, 0)
        return 1.4e9 * np.sum(low**2), 1.4e9 * low, 0.0

    def hinges(size):
        rise = np.maximum(size - panel.jump - 0.003, 0)
        return 1.5e8 * np.sum(rise**2), 1.5e8 * rise

    return SimpleNamespace(
        stations=stations,
        corners=corners,
        hinges=hinges,
        guide=guide,
        scale=0.24,
        hold=3e5,
        drag=5e5,
        penalty=3e7,
        radius=0.22,
        steps=500,
    )


def underside_nodes(points, grid, stations, support):
    """Use only the two rings around a sharp *through* path behind the chin."""
    import numpy as np

    center = stations[:, 1]
    take = np.isin(center, support) & (points[center, 1] > -54)
    segments = np.diff(points[stations[take]], axis=1)
    rays = segments / np.linalg.norm(segments, axis=-1, keepdims=True)
    turn = np.linalg.norm(rays[:, 0] - rays[:, 1], axis=1)
    halo = center[take][turn > 0.56]
    for _ in range(2):
        halo = np.unique(grid[np.isin(grid, halo).any(1)])
    return np.intersect1d(halo, support)


def finish_chin(
    points, motion, skin, grid, stations, free, bands, adjust, arc, quality, envelope
):
    import numpy as np

    chin = bands["sleeves"][0]
    rows = np.asarray(chin["rails"])
    fixed = set(bands["hard"])
    for row in bands["profile"]:
        fixed.update(row["arc"] + row["bridge"])
    for name in ("mouth_ribbons", "lip_transitions"):
        for row in bands[name]:
            fixed.update(row["inside"] + row["rim"])
    # The outer entry is already fitted. Only permit two rings of cheek
    # support near the chin; never let the new lip chart drift with it.
    halo = rows.ravel()
    for _ in range(2):
        halo = np.unique(grid[np.isin(grid, halo).any(1)])
    allowed = np.setdiff1d(np.union1d(free, chin["inside"]), list(fixed))
    near = np.intersect1d(halo, allowed)
    x = points[near, 0]
    left = near[(x < -0.01) & ((x > -24.9) | np.isin(near, rows))]
    stencil = skin, grid, stations
    reports = [{"side": side} for side in (-1, 1)]
    adjust(left, free, reports, arc, chin, quality, stencil=stencil)
    bands["chin_arcs"] = reports

    # Only use matched support from the previous spacing pass. The three
    # rows and the central fold cannot be moved again by the silhouette.
    fixed.update(rows.ravel())
    ids = np.asarray(bands["equalization"][0]["active"])
    x, _, z = points[ids].T
    left = ids[(x < -21) & (x > -58) & (z < 1559) & ~np.isin(ids, list(fixed))]
    start = points[left].copy()
    reports = [{"side": side} for side in (-1, 1)]
    adjust(
        left,
        free,
        reports,
        front_support(points, motion, skin, left, envelope),
        stencil=stencil,
    )
    bands["front_support"] = reports
    lower = underside_nodes(points, grid, stations, left)
    if lower.size:
        reports = [{"side": side} for side in (-1, 1)]
        adjust(
            lower,
            free,
            reports,
            front_support(points, motion, skin, lower, envelope, underside=True),
            stencil=stencil,
        )
        bands["underside"] = reports
    if np.linalg.norm(points[left] - start, axis=1).max() > 0.55:
        raise ValueError("Unstable underside support")
    if (
        max(
            row["peak_mm"]
            for name in ("chin_arcs", "front_support")
            for row in bands[name]
        )
        > 0.55
    ):
        raise ValueError("Unstable lower silhouette")


def finish_return(points, motion, profiles, hard):
    """Ease the short underside intervals only after all global solves are frozen."""
    import numpy as np

    # Local handles (mm) for the front six stations of the eight-point
    # return. Do not feed them back into the cheek or the lip triangulator.
    trim = np.array(
        [
            [0.006704, 0.010508, -0.002544],
            [0.020899, 0.015213, 0.000604],
            [-0.000803, 0.022618, 0.005257],
            [0.007903, 0.007338, -0.000207],
            [0.000065, 0.003654, 0.002067],
            [0.002261, -0.005851, -0.000885],
        ]
    )
    if sorted(row["side"] for row in profiles) != [-1, 1]:
        raise ValueError("Missing underside pair")
    arcs = np.asarray([row["arc"] for row in profiles])
    if arcs.shape != (2, 10) or arcs[0, 0] != arcs[1, 0] or np.unique(arcs).size != 19:
        raise ValueError("Broken underside pair")
    active = arcs[:, 1:7]
    if hard.intersection(active.flat) or arcs[0, 0] not in hard:
        raise ValueError("Protected underside station")
    handed = np.array([[-row["side"], 1, 1] for row in profiles])
    fit = points[arcs].copy()
    target = fit[:, 1:7] + trim * handed[:, None]
    fit[:, 1:7] = (target / 1000).astype(np.float32).astype(float) * 1000
    # Increasing width, depth and height at both ends of the linear
    # mouth motion guarantees the same ordering between those poses.
    for xyz in (fit, fit + motion[arcs]):
        if not (np.diff(xyz, axis=1) * handed[:, None] * [-1, 1, 1] > 0).all():
            raise ValueError("Reversing underside return")
    travel = np.linalg.norm(fit[:, 1:7] - points[active], axis=-1).max(1)
    if not (travel < 0.03).all():
        raise ValueError("Unstable underside trim")
    for row, ids, peak in zip(profiles, active, travel):
        row["trim"] = {"active": ids.tolist(), "max_mm": float(peak)}
    points[active] = fit[:, 1:7]
    return active.ravel().tolist()
