"""An oblique ear chart in millimetres. The whole shell is scaled by the welded root."""


def pinna_form(roots):
    import numpy as np

    # u follows the backsweep, v runs upward and h faces out and forward.
    # Work in one canonical half space. Never refit the cheek to the ear.
    origin = roots[0]
    scale = (roots[-1, 2] - origin[2]) / 63
    if scale <= 0 or np.any(np.diff(roots[:, 2]) <= 0):
        raise ValueError("Non-monotone auricular attachment")
    s = np.sqrt(0.5)
    frame = np.array([[s, s, 0], [0, 0, 1], [s, -s, 0]])
    seam = (roots - origin) @ frame.T / scale
    if not (16 < seam[-1, 0] < 22 and 17 < seam[-1, 2] < 24):
        raise ValueError("Unexpected root sweep for the inclined pinna")

    def sweep(knots):
        # Hermite controls are indexed by the walking order of the ear rim,
        # not vertex ids. Non-uniform sampling keeps the pole and lobe round.
        t, *values = np.array(knots).T
        x = np.arange(22)
        p = np.array(values).T
        dp = np.gradient(p, t, axis=0)
        i = np.clip(np.searchsorted(t, x) - 1, 0, len(t) - 2)
        step = (t[i + 1] - t[i])[:, None]
        u = (x - t[i])[:, None] / step
        a = (2 * u + 1) * (1 - u) ** 2
        return (
            a * p[i]
            + (1 - a) * p[i + 1]
            + step * u * (1 - u) * ((1 - u) * dp[i] - u * dp[i + 1])
        )

    # A C-shaped scapha turns around a shallow bowl. The upper and lower
    # corners of the bowl are the only two three-way turns inside the ear.
    groove = sweep(
        [
            (0, *seam[3]),
            (1, 7.25, 9.5, 2.4),
            (2, 10.3, 8.5, 6.45),
            (5, 18.3, 8.7, 9.6),
            (8, 25.2, 17.0, 9.6),
            (11, 34.2, 30.4, 10.25),
            (13, 37.4, 41.3, 11.4),
            (15, 35.6, 50.5, 13.75),
            (16, 33.5, 54.2, 15.3),
            (18, 26.9, 55.3, 17.5),
            (20, 19.7, 52.4, 18.25),
            (21, *seam[14]),
        ]
    )
    edge = sweep(
        [
            (0, *seam[0]),
            (1, 4.8, -0.64, 1.15),
            (2, 8.6, -1.0, 6.2),
            (3, 12.45, 0.32, 8.95),
            (5, 20.1, 5.1, 10.0),
            (8, 30.25, 16.45, 9.85),
            (11, 40.55, 31.6, 12.1),
            (13.25, 45.15, 45.5, 14.0),
            (15, 43.85, 53.5, 15.4),
            (16.5, 38.4, 59.05, 17.55),
            (18, 31.15, 63.8, 19.3),
            (19, 26.9, 65.15, 20.0),
            (20, 22.9, 63.0, 20.5),
            (21, *seam[-1]),
        ]
    )
    k = np.arange(len(edge))
    strength = np.interp(
        k, [0, 3, 5, 8, 11, 15, 18, 20, 21], [0, 0.1, 0.25, 0.64, 1, 1, 1, 0.43, 0]
    )
    bands = [groove]
    for j, (fraction, lift) in enumerate(((0.32, 2.05), (0.65, 3.55), (1.0, 0.0)), 1):
        rail = groove + fraction * (edge - groove)
        rail[:, 2] += lift * strength
        rail[0] = seam[3 - j]
        rail[-1] = seam[14 + j]
        bands.append(rail)
    # Turn under the rim before spanning the back of the ear.
    for fraction, fall in ((0.20, 2.0), (0.58, 4.4)):
        rail = edge.copy()
        rail[:, :2] += fraction * (groove[:, :2] - edge[:, :2])
        rail[:, 2] -= fall
        bands.append(rail)
    base = np.stack(bands)
    # Ease the abrupt pitch change between the lobe and the short root
    # intervals. These controls describe the turn, not post-export offsets.
    base[1, 1:4] = [[7.15, 7.3, 2.8], [9.35, 5.7, 5.4], [13.1, 5.6, 9.45]]
    base[2, 1:4] = [[6.85, 4.0, 2.2], [9.0, 2.0, 6.45], [12.8, 2.65, 9.9]]
    base[4:, 0] = [[1.86, 1.35, -1.5], [4.45, 4.6, -2.15]]
    base[4, 1:4] = [[6.0, 0.0, 0.0], [9.1, 0.72, 3.25], [13.35, 1.65, 7.45]]
    base[5, 1:4] = [[7.25, 3.2, -0.9], [10.85, 3.75, 2.55], [14.4, 4.25, 5.3]]
    # A narrower crest on the back allows a small rise at the apex instead
    # of a horizontal shelf or an exposed square corner behind the helix.
    base[3, 18:21, 1] += [0.33, 0.675, 1.65]
    base[4, 17:21, 1] = [59.2, 60.725, 61.98, 60.45]
    base[5, 17:21, 1] = [56.7, 58.2, 58.5, 56.9]
    base[4:, -1] = seam[-1] + [[-0.25, -1.95, -2.1], [-1.4, -5.5, -4.65]]
    base[4:, 20, 0] = [22.5, 21.5]
    base[4:, 20, 2] = [18.5, 15.8]

    # Tuck the lower arc forward as the lip is rolled over. Move the
    # groove with it, before spanning either sheet, leaving both roots fixed.
    roll = np.minimum(np.arange(1, len(base) + 1) * 0.20, 1)
    taper = np.exp(-(((k[1:-1] - 5.55) / 2.45) ** 2))
    base[:, 1:-1] += (roll[:, None] * taper)[..., None] * [-1.36, -1.0, 1.22]

    # A ruled front sheet with a small, soft antihelix above the concha.
    # Regularise the inner rails across the abrupt change in root direction.
    x = np.linspace(0, 1, 6)[None, :, None]
    y = np.linspace(0, 1, 12)[:, None, None]

    def span(wall, arc):
        sheet = (1 - x) * wall[:, None] + x * arc[5:17, None]
        sheet += (1 - y) * (arc[:6] - sheet[0]) + y * (arc[:15:-1] - sheet[-1])
        panel = sheet.copy()
        for _ in range(18):
            panel[1:-1, 1:-1] = (
                panel[:-2, 1:-1] + panel[2:, 1:-1] + panel[1:-1, :-2] + panel[1:-1, 2:]
            ) / 4
        return 0.78 * panel + 0.22 * sheet

    sheet = span(seam[3:15], base[0])
    v = sheet[:, :, 1]
    u = x[0, :, 0]
    ridge = np.exp(-(((u - 0.73) / 0.20) ** 2) - ((v - 36) / 14) ** 2)
    # Let the bowl open closer to the attachment. This also keeps its first
    # spoke distinct from the projected cheek normal in the welded fan.
    hollow = np.exp(-(((u - 0.32) / 0.32) ** 2) - ((v - 29) / 10) ** 2)
    sheet[1:-1, 1:-1, 2] += (2.8 * ridge - 4.1 * hollow)[1:-1, 1:-1]

    def space(chart):
        return origin + scale * (chart @ frame)

    run = y[:, 0]
    bank = base[-1, 0] * (1 - run) + base[-1, -1] * run
    bank += np.sin(run * np.pi) * np.array([5.2, 0, -2.2])
    back = span(bank, base[-1])

    # Give the rear its own vaulted section. A constant-depth copy of the
    # front reads as a blade behind the helix, and a tab below the lobe.
    arc = np.interp(
        run, [0, 0.10, 0.25, 0.48, 0.68, 0.86, 1], [0, 0, 0.24, 0.8, 1, 0.83, 0.38]
    )
    peak = 2.45 * np.clip((run - 0.76) / 0.19, 0, 1) * (1 - 0.65 * u**2)
    pad = 1.5 * np.maximum(0, 1 - run / 0.29) ** 2 * (1 - u)
    arch = 4.25 * (1 - u**1.7) + 2.75 * np.sin(np.pi * u) + 1.35 * u
    back[:, :, 2] -= arc * arch + peak - pad
    back[:, :, 0] += arc * (4.3 * (1 - u) - 1.35 * u) + 0.67 * peak + 0.6 * pad
    back[:, :, 1] += 0.30 * peak
    # The last return rail is the very same edge as the rear panel.
    base[-1] = np.r_[back[0], back[1:, -1], back[-1, -2::-1]]
    return space(sheet), space(base), space(back)
