"""Equalize thin lower-face cells after both sets of skin disks are installed."""


def balance_nodes(points, free, bands):
    """Select the underside and inner cheek without unpinning the new oral charts."""
    import numpy as np

    fixed = set(bands["hard"])
    for row in bands["profile"]:
        fixed.update(row["arc"] + row["bridge"])
    for row in bands["sleeves"]:
        fixed.update(np.ravel(row["rails"]))
    for row in bands["mouth_ribbons"]:
        fixed.update(row["inside"] + row["rim"])

    # Use the old support from the lower solve where it passes the chin.
    # Above that, only draw from movable skin, never the lid/crease mask.
    lower = np.asarray(bands["surround"][0]["active"])
    _, y, z = points[lower].T
    below = np.where(y < -70, z <= 1558, z < 1568)
    lower = lower[below & ~np.isin(lower, list(fixed))]
    cheek = np.setdiff1d(free, np.r_[lower, list(fixed)])
    x, y, z = points[cheek].T
    front = (x < -1) & (x > -48) & (y < -55) & (z > 1558)
    shoulder = (z < 1581) | ((x < -20.3) & (z < 1590))
    return np.r_[lower, cheek[front & shoulder]]


def balance_pressure(panel, envelope, chin, mouth):
    """Control all six edge pairs of a quad, in addition to its two through paths."""
    from types import SimpleNamespace

    import numpy as np

    # Chord lengths of unit tangent differences. Retain the bends already
    # earned on the original network; new disks have their own turn limits.
    mid = panel.points[panel.stations[:, 1]]
    x, _, z = mid.T
    original = panel.turn
    oral = np.isin(panel.stations, mouth["inside"]).any(1)
    new = oral | np.isin(panel.stations, chin["inside"]).any(1)
    limit = original - 0.00245
    limit[:, new] = np.clip(original[:, new], 0.175, 0.653)
    limit[:, oral] = np.clip(original[:, oral], 0.20, 0.426)
    weight = 1_860_000_000 * np.where((z > 1551)[None, :, None], 2.0, 1.0)
    weight = weight * np.where(original < 0.14, 1.8, 1.0)
    weight[:, new] *= 0.006
    weight[:, (z > 1544) & (abs(x) < 16)] *= 2.15
    weight[:, ~new & (z > 1552) & (abs(x) >= 15)] *= 1.6
    weight[:, oral] *= 12.0

    def stations(turn, pitch):
        grew = np.maximum(turn - limit, 0)
        large = np.maximum(turn - 0.30, 0)
        high = np.maximum(turn - 0.51, 0)
        long = pitch - np.clip(pitch, -0.55, 0.55)
        peak = pitch - np.clip(pitch, -0.95, 0.95)
        cost = np.sum(weight * grew**2) + 563000 * (
            np.sum(large**2) + 11 * np.sum(high**2)
        )
        cost += 24000 * np.sum(long**2) + 330000 * np.sum(peak**2)
        return (
            cost,
            weight * grew + 563000 * (large + 11 * high),
            24000 * long + 330000 * peak,
        )

    corners, hinges = skin_quality(panel)
    height = panel.points[panel.active, 2, None]
    span = panel.width
    return SimpleNamespace(
        stations=stations,
        corners=corners,
        hinges=hinges,
        guide=envelope(panel, strength=5350000),
        contour=18000,
        scale=(np.minimum(span, 4.0) / 4) ** 0.7,
        hold=np.where(height[None] > 1561, 130000, 89000),
        drag=np.where(height > 1576, 1650, 430),
        penalty=580000,
        radius=np.where(
            height > 1548, np.minimum(1.05, 0.47 * span), np.minimum(1.85, 0.65 * span)
        ),
        steps=2050,
    )


def skin_quality(panel):
    """Keep the same corner and grazing-light guards on either side of the join."""
    import numpy as np

    minimum = panel.sine.min(2, keepdims=True)
    acute = minimum < 0.525
    guard = np.where(acute, 0.575, np.clip(minimum - 0.008, 0.676, 0.79))
    wall = np.where(acute, 3.8, 1.0)
    floor = np.minimum(panel.length * 0.96, 2.2)

    def corners(sine, length):
        deficit = np.minimum(sine - 0.934, 0)
        folded = np.minimum(sine - guard, 0)
        deep = np.minimum(sine - 0.753, 0)
        cost = (
            305000 * np.sum(deficit**2)
            + 3600000 * np.sum(wall * folded**2)
            + 2420000 * np.sum(deep**2)
        )
        bound = 305000 * deficit + 3600000 * wall * folded + 2420000 * deep

        extra, pull = panel.aspect(length, 1.06, 1.51, 106000, 1110000)
        cost += extra
        space = np.minimum(length - floor, 0)
        return cost + 320000 * np.sum(space**2), bound, pull + 320000 * space

    # The lateral neutral surface carries grazing light. Keep it tighter
    # than the underside and the speech endpoint, especially at the cheek.
    lateral = abs(panel.points[panel.pairs, 0].mean((1, 2)))
    flank = ((lateral >= 16) & (lateral < 61))[None, :, None]
    rim = np.where(flank, np.minimum(panel.jump + 0.0025, 0.13), panel.jump + 0.04)
    roof = np.where(flank, 0.225, 0.49)
    critical = np.where(flank, 0.266, 1.9)
    priority = np.array([350000000, 2600000])[:, None, None]

    def hinges(size):
        excess = np.maximum(size - rim, 0)
        tips = np.maximum(size - roof, 0)
        high = np.maximum(size - 0.143, 0)
        clip = np.maximum(size - critical, 0)
        cost = (
            np.sum(priority * clip**2)
            + 12400000 * np.sum(excess**2)
            + 21600000 * np.sum(tips**2)
            + 13500 * np.sum(high**2)
        )
        return (
            cost,
            priority * clip + 12400000 * excess + 21600000 * tips + 13500 * high,
        )

    return corners, hinges


def shoulder_domain(points, free, chart, spokes, skin, grid, stations):
    """Keep through paths along the lip chart, but not into its old interior."""
    import numpy as np

    disk = np.r_[chart.ravel(), spokes]
    inside = np.r_[chart[1:-1, 1:-1].ravel(), spokes]
    eligible = np.setdiff1d(free, disk)
    x, y, z = points[eligible].T
    front = (x < -12) & (x > -46) & (z >= 1564) & (z < 1589) & (y < -58)
    stencil = (
        skin[~np.isin(skin, disk).all(1)],
        grid[~np.isin(grid, disk).all(1)],
        stations[~np.isin(stations, inside).any(1)],
    )
    return eligible[front], stencil


def cheek_entry_pressure(panel):
    """Ease the incoming cheek bend before fitting the new oral spokes to it."""
    from types import SimpleNamespace

    import numpy as np

    initial = panel.turn
    x, _, z = panel.points[panel.stations[:, 1]].T
    outside = (z < 1545) | (abs(x) > 43) | (abs(x) < 15) | (z > 1589)
    guard = 5_000_000_000 * np.where(outside[None, :, None], 1.8, 1.0)
    guard = guard * np.where(initial < 0.32, 1.8, 1.0)

    def stations(turn, pitch):
        grew = np.maximum(turn - initial, 0)
        bend = np.maximum(turn - 0.20, 0)
        kink = np.maximum(turn - 0.44, 0)
        long = pitch - np.clip(pitch, -0.62, 0.62)
        peak = pitch - np.clip(pitch, -0.8, 0.8)
        cost = (
            np.sum(guard * grew**2)
            + 1_000_000 * np.sum(bend**2)
            + 90_000_000 * np.sum(kink**2)
            + 260000 * np.sum(long**2)
            + 8800000 * np.sum(peak**2)
        )
        return (
            cost,
            guard * grew + 1_000_000 * bend + 90_000_000 * kink,
            260000 * long + 8800000 * peak,
        )

    quality, hinges = skin_quality(panel)
    floor = np.clip(panel.sine.min(2, keepdims=True) - 0.008, 0.592, 0.775)

    def corners(sine, length):
        cost, gradient, pull = quality(sine, length)
        deficit = np.minimum(sine - floor, 0)
        return (
            cost + 24_000_000 * np.sum(deficit**2),
            gradient + 24_000_000 * deficit,
            pull,
        )

    return SimpleNamespace(
        stations=stations,
        corners=corners,
        hinges=hinges,
        guide=None,
        scale=0.365 * np.sqrt(np.minimum(1, panel.width / 3)),
        hold=560000,
        drag=3500,
        penalty=1800000,
        radius=np.minimum(1.3, panel.width * 0.65),
        steps=1400,
    )
