"""Shape, pitch and strain envelopes on both sides of the upper orbital turn."""


def temporal_terms(sample, groups, banks, old, points, motion, paths):
    import numpy as np

    t, _, _, norm = sample
    grid, table, upper = banks
    lines = groups[0]

    def touched(g, ids):
        return np.isin(g, ids).reshape(len(g), -1).any(1)

    # Preserve both overlapping sides of the bend. Neither the whole-panel
    # maximum nor the static upper half can substitute for the moving side.
    panels = (grid, grid[1:4], grid[2:5], grid[:, 2:])
    owners = [[touched(g, u) for g in groups] for u in panels]
    exits = [touched(g, table[:4, 2:6]) for g in groups]
    rows = table[1:13, 2:6].T
    horizontal = np.stack([np.isin(lines, r).all(1) for r in rows]).any(0)
    bend = np.isin(lines[:, 1], grid[2]) & horizontal
    if bend.sum() != 4:
        raise ValueError("Missing temporal bend")

    # course_measure: chord angles, log ratios, negative clearance and
    # contraction, extension, triangle chords, edge, centre and mean gauges.
    zones = (0, 3, 0, 1, 1, 1, 1, 1, 2, 2, 1, 1, 1, 1)
    goal = (
        20,
        12,
        0.38,
        0.92,
        -0.735,
        -0.85,
        -0.72,
        1.45,
        -21,
        84,
        -1.5,
        1.38,
        -0.9,
        -0.91,
    )
    weight = (255, 21, 340, 108, 810, 385, 270, 230, 12, 7, 90, 126, 315, 156)
    local = (
        2.30,
        0.84,
        0.048,
        0.056,
        0.034,
        0.014,
        0.023,
        0.054,
        1.8,
        3,
        0.17,
        0.042,
        0.015,
        0.022,
    )
    limit = (
        510,
        370,
        7800,
        3560,
        5430,
        7800,
        6770,
        4650,
        165,
        90,
        980,
        2860,
        4710,
        7000,
    )
    aim = (
        2.7,
        0.84,
        0.065,
        0.1,
        0.038,
        0.008,
        0.006,
        0.034,
        1.6,
        2.2,
        0.055,
        0.018,
        0.005,
        0.01,
    )
    gain = (
        1710,
        370,
        5500,
        8200,
        15200,
        22600,
        22600,
        9600,
        550,
        125,
        1600,
        6800,
        6500,
        20800,
    )
    reserve = (
        0.35,
        0.055,
        0.009,
        0.023,
        0.012,
        0.003,
        0.0022,
        0.004,
        0.18,
        0.39,
        0.001,
        0.0055,
        0.002,
        0.001,
    )
    guard = (
        1450,
        8400,
        98500,
        35400,
        47500,
        465000,
        150000,
        145000,
        1800,
        3100,
        25500,
        225000,
        47500,
        30000,
    )
    terms = [[] for _ in zones]

    def envelope(values, kind, margin):
        ceiling = np.full_like(values, 120)
        for i, panel in enumerate(owners):
            take = panel[kind]
            peak = values[:, take].max(1, keepdims=True)
            bound = peak - margin * (1 if i == 0 else 0.54)
            ceiling[:, take] = np.minimum(ceiling[:, take], bound)
        return ceiling

    for j, kind in enumerate(zones):
        v = old[j]
        phase = t[1:, 0] if len(v) < len(t) else 1.0
        target = envelope(v, kind, aim[j] * 1.29 * phase)
        cap = envelope(v, kind, reserve[j] * phase)
        if j == 10:
            # Adjacent short edges can exchange rank between the two eyes.
            outer = owners[-1][1]
            bound = v[:, outer].max(1, keepdims=True) - 0.062
            cap[:, outer] = np.minimum(cap[:, outer], bound)
        if j == 2:
            # Include the far, unchanged end of the original blink patch.
            full = paths[touched(paths, upper)]
            edges = points[full] + t[:, None] * motion[full]
            gap = norm(np.diff(edges, axis=2))
            peak = abs(np.log(gap[:, :, 0] / gap[:, :, 1])).max(1, keepdims=True)
            overlap = touched(lines, upper)
            cap[:, overlap] = np.minimum(cap[:, overlap], peak - 0.009)
        add = terms[j].append
        add((cap, guard[j] * 1.28, True))
        add((target, gain[j] * (1.4 if j in (0, 3, 4, 8) else 1), False))
        add((v + phase * local[j], limit[j] * 1.1, False))
        add((goal[j], weight[j], False))
        if j in (0, 1, 3, 4, 8):
            margin = {0: 0.135, 1: 0.056, 3: 0.009, 4: 0.0015, 8: 0.13}[j]
            rate = {0: 1200, 1: 1320, 3: 10200, 4: 9300, 8: 935}[j]
            add((np.where(exits[kind], v - margin, 120), rate, False))
        if j == 0:
            maximum = np.full_like(v, 120)
            for ray in table[4:11]:
                use = np.isin(lines, ray).all(1)
                if use.sum() != 5:
                    raise ValueError("Incomplete upper orbit ray")
                maximum[:, use] = v[:, use].max(1, keepdims=True) - 0.50
            add((maximum, 1100, False))
            add((np.where(bend, 0.55 * v, 120), 255 * 2.45, False))
            add((v + np.where(v >= 20, 1.75, 2.99), 510 * 1.18, False))
            add((np.where(horizontal, 13, 120), 255 * 0.55, False))
            add((v + 3.75, 4830, True))
        if j == 1:
            add((np.minimum(v * 0.83 + 0.27, 19), 133, False))
            add((np.minimum(v * 1.02 + 0.5, 23), 274, False))
            add((v * 0.56, 133 * 0.46, False))
            add((np.where(owners[2][3], v * 0.78, 120), 375, False))
        if j in (5, 6, 7, 11, 12, 13):
            add((v + local[j] * 0.54 * phase, limit[j], False))
            add((v - 0.004 * phase, 650, False))
        if j in (4, 8, 9, 10, 2):
            add((v + local[j] * 0.71, limit[j] * 1.3, False))
        if j == 2:
            add((v + 0.056, 59500, True))
        if j == 11:
            add((v + 0.05 * phase, 34900, True))
            # At first motion, extension differs only in the fifth decimal.
            add((cap, np.where(phase < 0.05, 4500000, 0), True))
    return terms, zones, exits
