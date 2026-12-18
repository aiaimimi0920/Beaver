"""Precompute independent envelopes for the two banks of the lower eyelid."""


def orbital_terms(groups, core, prior, grid, posts, old, t, outer):
    import numpy as np

    def touched(rows, ids):
        return np.isin(rows, ids).reshape(len(rows), -1).any(1)

    paths = groups[0]
    areas = [[touched(g, ids) for g in groups] for ids in (core, prior, grid[:, 0])]
    # course_measure order. Chords in degrees, log pitch/aspect, negative
    # sine and contractions, extension, triangle chords, edge and center.
    zones = (0, 3, 0, 1, 1, 1, 1, 1, 2, 2, 1, 1)
    soft = (5, 2, 0.155, 0.7, -0.965, -0.95, -0.94, 1.08, -24, 84, -1.65, 1.07)
    base = (4, 3.0, 85, 69, 219, 193, 168, 79, 3, 2.0, 111, 66)
    hard = (15, 9, 0.29, 1.22, -0.866, -0.84, -0.785, 1.58, -15.5, 91, -1.38, 1.53)
    strong = (42, 32, 435, 435, 754, 574, 522, 222, 21, 14, 308, 230)
    lower = (5.6, 1.3, 0.02, 0.19, 0.024, 0.032, 0.052, 0.075, 1.15, 1.0, 0.04, 0.06)
    gain = (72, 71, 890, 700, 1220, 880, 906, 373, 31, 17, 580, 412)
    maxcost = (572, 368, 6100, 3400, 5600, 6400, 5700, 2970, 162, 203, 5200, 2510)
    reserve = (
        0.21,
        0.13,
        0.004,
        0.018,
        0.003,
        0.002,
        0.004,
        0.004,
        0.076,
        0.09,
        0.009,
        0.003,
    )
    local = (
        1.7,
        0.84,
        0.050,
        0.078,
        0.024,
        0.023,
        0.033,
        0.042,
        1.25,
        1.6,
        0.096,
        0.038,
    )
    pressure = (21, 22, 350, 301, 477, 443, 409, 244, 14, 10, 234, 241)
    terms = [[] for _ in zones]
    blink = t[1:, 0]
    favor = 0.018 if outer else 0.0205
    for j, k in enumerate(zones):
        v = old[j]
        center, previous, rim = [mask[k] for mask in areas]
        high = v.max(1, keepdims=True)

        def cap(mask, margin, values=v):
            return np.where(mask, values[:, mask].max(1, keepdims=True) - margin, 120)

        add = terms[j].append
        add((soft[j], base[j]))
        add((hard[j], strong[j]))
        add((v + local[j], pressure[j]))
        add((high - lower[j], gain[j]))
        add((cap(center, lower[j]), gain[j] * 1.02))
        limit = np.minimum(cap(center, reserve[j]), cap(previous, reserve[j]))
        add((np.minimum(high - reserve[j], limit), maxcost[j]))
        if j == 0:
            add((np.where(v > 16, v - 5, v + 1.8), 54))
            add((np.where(np.isin(paths, core).all(1), 12, 21), 47))
        if outer:
            if j == 9:
                add((np.minimum(cap(center, 0.37), high - 0.37), 960))
            if j == 2:
                add((np.minimum(cap(center, 0.029), cap(previous, 0.012)), 19700))
            if j == 6:
                add((cap(center, 0.001 * blink), 20600))
            if j == 4:
                add((high - 0.006, 100000))
            if j == 1:
                add((np.where(center, np.minimum(v - 0.33, 0.8 * v), 120), 88))
                add(
                    (np.where(previous, np.where(v > 2.8, v - 0.25, v + 0.65), 120), 75)
                )
        elif j == 1:
            add((cap(center, 0.13), 1450))
            add((np.where(previous, np.where(v > 2.8, v - 0.22, v + 0.67), 120), 104))
        if j == 1:
            add((np.where(v > 9, v - 1.75, v + 1.3), 59))
        if j in (2, 3):
            add((np.minimum(cap(rim, reserve[j]), cap(center, reserve[j] * 2)), 3700))
        if j == 3:
            add((np.where(v > 1.6, v - 0.114, 120), 470))
        if j == 4:
            add((-0.88, 650))
        if j in (5, 6):
            add((v - 0.005, 2100 if outer else 2500))
            add((high - 0.009, 21500))
            add((cap(center, 0.007), 34800))
            if outer:
                add((cap(previous, 0.005), 25400))
            else:
                add((cap(previous, 0.004 * blink), 130000 if j == 6 else 25300))
                if j == 6:
                    add((cap(center, 0.004 * blink), 130000))
                else:
                    add((high - 0.003 * blink, 183000))
            if j == 5:
                add(
                    (
                        np.where(previous, v - favor * blink, 120),
                        6880 if outer else 8960,
                    )
                )
        if j in (7, 11):
            add((high - 0.014, 22800 if outer else 25500))
            if not outer:
                add((cap(center, 0.008 * blink), 42400))
        if j == 7:
            add((high - 0.12, 496))
        if j == 0:
            add((v + 2.8, 460) if outer else (v + 2.6, 514))
        if j == 1:
            add((v + (0.87 if outer else 0.82), 105))
        if j == 2:
            if outer:
                add((high - 0.010, 14500))
            else:
                add((high - 0.013, 23800))
                add((cap(center, 0.012), 42000))
            add((v + 0.073, 820 if outer else 1780))
        if j == 11:
            add((v + 0.046, 2050) if outer else (v + 0.048, 2590))

    if outer:
        focus = np.isin(paths, core).all(1) | (
            np.isin(paths, core[:, 0]).any(1) & np.isin(paths, core[:, 1]).any(1)
        )
        if focus.sum() != 12:
            raise ValueError("Lost lower-lid crossing")
        terms[0].append((np.where(focus, old[0] - 1.42, 120), 450))
    # Bound every column separately, including the first fixed segment
    # below the cheek. Never take a live max over unrelated sparse rows.
    tops = np.full_like(old[0], 120)
    for i, post in enumerate(posts):
        flag = np.isin(paths, post).all(1)
        if flag.sum() != 4:
            raise ValueError("Broken lower-lid column")
        margin = 0.14 if outer else (0.26 if i == len(posts) - 1 else 0.15)
        tops[:, flag] = old[0][:, flag].max(1, keepdims=True) - margin
    terms[0].append((tops, 1100 if outer else 5510))
    terms[2].append((old[2] + 0.052, 26000) if outer else (old[2] + 0.059, 55500))
    terms[11].append((old[11] + 0.055, 20500) if outer else (old[11] + 0.061, 27300))
    return terms, zones, areas[0][1], favor
