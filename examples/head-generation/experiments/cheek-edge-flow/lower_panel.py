"""Spread angle and spacing corrections across the lower face, outside the rails."""


def surround_nodes(points, free, bands, plans, protected):
    import numpy as np

    allowed = set(free)
    fixed = set(bands["hard"]) | protected
    for p in plans:
        allowed.update(p["inside"])
        fixed.update(np.ravel(p["rails"]))
    for p in bands["profile"]:
        fixed.update(p["arc"])
        fixed.update(p["bridge"])
    for p in bands["commissures"]:
        allowed.update(p["nodes"][6:])
        fixed.update(p["nodes"][i] for i in (0, 1, 5))
    # Work in the assembled head's millimetre frame. Keep the entire eye
    # envelope, both ear bridges, the lip seal and the open return out.
    candidates = np.array(sorted(allowed - fixed))
    x, y, z = points[candidates].T
    return candidates[(abs(x) < 64) & (abs(x) > 0.05) & (z < 1574) & (y < -11)]


def surround_pressure(panel, rails, envelope):
    """Preserve old bends, favor more orthogonal cells, limit tangential drift."""
    from types import SimpleNamespace

    import numpy as np

    points, grid, active = panel.points, panel.cells, panel.active
    limit = panel.turn - 0.00043
    stiffness = 72000000 * np.where(panel.turn < 0.13, 1.9, 1.0)
    stiffness[:, np.isin(panel.stations, rails).any(1)] *= 3.8
    low = points[panel.stations[:, 1], 2] < 1545
    ratio = np.log(np.where(low[None, :, None], 2.68, 3.18))

    def stations(turn, pitch):
        over = np.maximum(turn - limit, 0)
        extra = np.maximum(turn - 0.29, 0)
        cost = np.sum(stiffness * over**2) + 6300 * np.sum(extra**2)
        brim = pitch - np.clip(pitch, -0.6, 0.6)
        dp = pitch - panel.pitch
        changed = dp - np.clip(dp, -0.14, 0.14)
        swing = pitch - np.clip(pitch, -ratio, ratio)
        cost += 4100 * np.sum(changed**2)
        cost += 2500 * np.sum(brim**2) + 30 * np.sum(dp**2)
        cost += 160000 * np.sum(swing**2)
        pull = 2500 * brim + 30 * dp + 4100 * changed + 160000 * swing
        return cost, stiffness * over + 6300 * extra, pull

    # Distinguish the very short lip spokes from the rounded underside.
    # Measure each cell separately at every pose so one comfortable corner
    # cannot compensate for another one collapsing when the mouth opens.
    x, y, z = points[grid].mean(1).T
    lip = (abs(x) < 21) & (y < -81) & (z > 1554)
    underside = (z < 1534) & (y > -70)
    base = panel.sine
    gain = 6250 * np.where(base < 0.52, 1.8, np.where(base < 0.71, 1.0, 0.55))
    gain *= np.linspace(1.0, 0.73, len(panel.phases))[:, None, None, None]
    gain *= np.where((base > 0.57) & (base < 0.96), 8.0, 1.0)
    gain[:, z < 1548] *= 1.45
    guard = np.clip(base.min(axis=2, keepdims=True) - 0.028, 0.486, 0.76)
    guard[:, underside] = np.maximum(guard[:, underside], 0.61)
    wall = np.where(lip[None, :, None, None], 1.6 * 33, 33.0)
    wall[:, underside] *= 4
    wall *= 6250
    spoke = 41 * 6250 * np.where((base < 0.52) & lip[None, :, None, None], 4.0, 1.0)
    floor = np.minimum(1.8, panel.length * 0.96)
    floor[:, lip] = np.maximum(floor[:, lip], 0.328)
    tiny = np.minimum(0.362, panel.length + 0.012)

    def corners(sine, length):
        excess = np.minimum(sine - 0.947, 0)
        limit = np.minimum(sine - guard, 0)
        near = np.minimum(sine - 0.486, 0)
        space = np.minimum(length - floor, 0)
        crush = np.minimum(length - tiny, 0)
        cost = np.sum(wall * limit**2) + np.sum(spoke * near**2)
        cost += (
            np.sum(gain * excess**2)
            + 2500 * np.sum(space**2)
            + 6200000 * np.sum(crush**2)
        )
        bound = gain * excess + wall * limit + spoke * near
        return cost, bound, 2500 * space + 6200000 * crush

    x, _, z = points[panel.pairs].mean((1, 2)).T
    lateral = ((abs(x) >= 18) & (abs(x) < 61) & (z < 1573))[None, :, None]
    roof = np.where(lateral, np.minimum(panel.jump + 0.006, 0.146), panel.jump + 0.026)
    smooth = np.where(lateral, 0.116, np.maximum(panel.jump - 0.03, 0.165))
    tied = np.where(lateral, 7.0, 1.0)

    def hinges(size):
        surge = np.maximum(size - roof, 0)
        rem = np.maximum(size - smooth, 0)
        high = np.maximum(size - 0.249, 0) * lateral
        cost = np.sum(tied * surge**2) + 0.18 * np.sum(rem**2) + 680 * np.sum(high**2)
        return 22500 * cost, 22500 * (tied * surge + 0.18 * rem + 680 * high)

    # Use the shortest incident neutral edge for both the motion budget and
    # preconditioning: a sub-mm mouth spoke cannot absorb a cheek-sized step.
    width = panel.width
    lip_node = (points[active, 1] < -81) & (abs(points[active, 0]) < 21)
    return SimpleNamespace(
        stations=stations,
        corners=corners,
        hinges=hinges,
        guide=envelope(panel),
        contour=5000,
        scale=(np.minimum(width, 4.0) / 4) ** 0.8,
        hold=5800 * np.where(lip_node[None, :, None], 2.0, 1.0),
        drag=120,
        penalty=180000,
        radius=np.minimum(1.28, 0.38 * width),
        steps=1850,
    )
