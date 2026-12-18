"""Limits for the moving lip return, its far fan and their existing neighbours."""


def arc_terms(groups, regions, old, zones):
    """Use fixed input envelopes, never a moving max across independent stations."""
    from itertools import combinations

    import numpy as np

    paths, cells, faces, hinges = groups

    def masks(ids):
        stations = np.isin(paths, ids).any(1)
        selected = np.isin(cells, ids).any(1)
        # Include either possible split. Faces and hinges themselves are
        # taken only from the actual triangulation, including boundary folds.
        cover = {frozenset(t) for g in cells[selected] for t in combinations(g, 3)}
        triangles = np.array([frozenset(t) in cover for t in faces])
        links = np.array([any(frozenset(t) in cover for t in h) for h in hinges])
        return stations, selected, triangles, links

    targets = [masks(ids) for ids in regions]
    # course_measure order: turn and fold chords, log pitch and aspect,
    # signed corner, min center/corner and max stretch, min/max triangle
    # chords, shortest edge in mm and maximum center extension. Negative
    # lower bounds let the same one-sided residual act on every quantity.
    core = (18.2, 7.5, 0.5, 0.87, -0.804, -0.779, -0.708, 1.8, -20, 95, -1.33, 1.75)
    fan = (17, 7.1, 0.415, 0.795, -0.825, -0.881, -0.81, 1.32, -22, 89, -1.72, 1.38)
    gain = (18, 13, 205, 145, 327, 246, 212, 123, 9, 5.2, 168, 143)
    soft = (7, 2, 0.22, 0.46, -0.931, -0.92, -0.91, 1.23, -29, 82, -1.65, 1.24)
    mild = (2.3, 3, 62, 60, 144, 96, 97, 56, 2.3, 1.6, 45, 55)
    bound = (22, 13, 0.692, 1.17, -0.713, -0.68, -0.604, 2.03, -17, 99, -1, 1.98)
    slope = (56, 46, 540, 476, 937, 628, 779, 335, 26, 19, 530, 395)
    improvement = (
        1.85,
        0.52,
        0.060,
        0.081,
        0.05,
        0.041,
        0.046,
        0.074,
        1.35,
        2,
        0.06,
        0.065,
    )
    slack = (1, 0.62, 0.063, 0.08, 0.03, 0.022, 0.03, 0.078, 1.9, 2.5, 0.08, 0.05)
    local = (18, 17, 203, 194, 281, 244, 242, 125, 6, 4, 215, 165)
    margin = (
        0.19,
        0.065,
        0.005,
        0.007,
        0.004,
        0.002,
        0.003,
        0.006,
        0.08,
        0.105,
        0.004,
        0.007,
    )
    guard = (830, 695, 9950, 9860, 15200, 10800, 7520, 3550, 680, 640, 7920, 7650)
    terms = [[] for _ in zones]
    for j, (z, k) in enumerate(zip(old, zones, strict=True)):
        main, outer, center, upper, side, chin, cheek = [g[k] for g in targets]
        high = z.max(1, keepdims=True)

        def add(limit, cost, protect=False, bucket=terms[j]):
            bucket.append((limit, cost, protect))

        def cap(mask, reserve, values=z):
            return np.where(mask, values[:, mask].max(1, keepdims=True) - reserve, 120)

        add(soft[j], mild[j])
        add(bound[j], slope[j])
        add(z + slack[j], local[j])
        add(np.where(outer, fan[j], np.where(main, core[j], 120)), gain[j])
        # The short branch of the fan has little room near full opening.
        # Ease in the clearance margin as the lower lip rolls outwards.
        reserve = margin[j]
        far = {
            0: 0.21,
            2: 0.004,
            3: 0.011,
            4: np.linspace(0.0045, 0.009, len(z))[:, None],
            8: 0.085,
            9: 0.113,
            10: 0.003,
        }.get(j, reserve)
        rail = high - improvement[j]
        if j in (5, 6):
            rail = np.minimum(rail, cap(main, 0.089))
        add(
            np.minimum(
                rail, np.minimum(cap(main, improvement[j]), cap(outer, improvement[j]))
            ),
            slope[j] * 2,
        )
        target = np.minimum(
            high - (0.009 if j == 3 else reserve),
            np.minimum(cap(main, 0.011 if j == 4 else reserve), cap(outer, far)),
        )
        target = np.minimum(target, cap(center, reserve * 0.58))
        if j in (0, 2, 9):
            target = np.minimum(target, cap(upper, reserve * 0.95))
        if j in (7, 11):
            target = np.minimum(target, cap(side, reserve * 1.42))
        boost = 2.28 if j in (4, 10, 2) else 1.6 if j == 3 else 1.0
        add(target, guard[j] * np.where(outer, boost, 1.0), True)
        if j == 2:
            add(cap(upper, 0.006), 15100, True)
        if j == 1:
            add(z - 0.045, np.where(outer, 97, np.where(upper | side, 102, 33)), True)
        if j in (0, 1):
            outside = np.where(upper | side, 96 - j, np.where(center, 69, 16))
            add(z - 0.16, np.where(outer, 298 if j == 0 else 88, outside))
            add(
                np.where(
                    z > (16 if j == 0 else 8),
                    z - (1.55 if j == 0 else 0.36),
                    z + (1.27 if j == 0 else 0.89),
                ),
                61,
            )
        if j == 1:
            add(z - 0.105, np.where(main | outer | side | upper, 161, 58))
            add(2, 14.0)
        if j == 0:
            add(cap(outer, 0.16), 1680, True)
        if j == 2:
            add(cap(cheek, 0.004), 4200, True)
        if j in (7, 11):
            add(cap(side, 0.008), 9450, True)
        if j == 0:
            add(23.0, 213)
            add(np.where(main, 22.0, 120), 212)
        if j == 3:
            add(cap(cheek, 0.013), 6100, True)
            add(cap(main, 0.025), 7800, True)
            add(cap(main, 0.07), 3200)
        if j == 4:
            add(cap(chin, 0.005), 7200, True)
            add(cap(outer, 0.006), 5200, True)
            add(np.where(main, -0.7, 120), 1900)
            add(-0.81, 667)
        if j == 5:
            add(cap(center, 0.0022), 15700, True)
        if j in (5, 6):
            add(np.minimum(high - 0.09, cap(main, 0.1)), 1850)
        if j == 7:
            add(high - 0.22, 515)
        if j == 8:
            add(high - 0.78, 186)
        if j == 10:
            add(cap(cheek, 0.013), 3840)
            add(cap(main, 0.032), 4750)
    return terms, [targets[j] for j in (1, 3, 4, 5)]
