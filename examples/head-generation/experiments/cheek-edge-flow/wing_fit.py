"""Carry three mouth arcs through the unequal spokes at the upper cheek junction."""


def wing_chart(panel, cells, follow):
    """A five-way pole divides the top border. Trace both banks independently."""
    import numpy as np

    mouth, course = panel("mouth_ribbons"), panel("cheek_course")
    rim, nodes = (np.asarray(mouth[k]) for k in ("rim", "inside"))
    if rim.shape != (34,) or nodes.shape != (60,):
        raise ValueError("Missing mouth wing anchors")

    def walk(seeds, before, after):
        result = []
        for pair in seeds:
            line = list(pair)
            for n in (before, after):
                line.reverse()
                for _ in range(n):
                    line.append(follow(*line[-2:]))
            result.append(line)
        return np.asarray(result)

    start = np.column_stack((rim[13:17], nodes[[25, 37, 49, 59]]))
    rows = walk(start, 5, 4)
    grid = walk(rows[1:3].T, 1, 2).T
    left = walk(grid[3:, :4].T, 0, 3).T[2:]
    right = walk(grid[3:, 5:9].T, 0, 4).T[2:]
    across = walk(left[:, -2:], 0, 5)[:, 2:]
    back = walk(right[:, 1::-1], 0, 4)[:, 2:]
    free = np.r_[
        grid[:, :9].ravel(),
        grid[1:, 9],
        left.ravel(),
        right.ravel(),
        across.ravel(),
        back[:, 0],
    ]
    inside = grid[1:4, 3:8].ravel()
    if (
        not np.array_equal(grid[:4], rows)
        or not np.array_equal(across[:, 1:], back[:, 1:].T)
        or len(set(grid.flat)) != 55
        or len(set(free)) != 96
        or not np.array_equal(
            np.bincount(cells.ravel())[free], 4 + (free == grid[4, 4])
        )
        or set(course["inside"]).intersection(free) != set(grid[[2, 3, 3], [9, 8, 9]])
    ):
        raise ValueError("Broken five-way wing chart")
    return free, inside, grid, course


def wing_fit(free, inside, grid, course, groups, sample, field):
    """Fit the three poses in one linearization, with separate limits per spoke."""
    import numpy as np

    t, measure, support, norm = sample
    paths, cells = groups[:2]
    if tuple(map(len, groups)) != (235, 120, 235, 375):
        raise ValueError("Incomplete wing support")
    prior = measure(np.zeros((2, len(free), 3)))

    def touches(group, ids):
        return np.isin(group, ids).reshape(len(group), -1).any(1)

    core = [touches(g, inside) for g in groups]
    seam = [touches(g, course["inside"]) for g in groups]
    if tuple(k.sum() for k in core) != (45, 24, 45, 76):
        raise ValueError("Incomplete wing crossing")

    crest = grid[4, 3:6]
    middle = np.r_[inside, crest, grid[0, 4:8]]
    body = np.isin(free, middle)
    within = np.isin(free, grid)
    radius = np.where(body, 1.52, np.where(within, 0.84, 0.66))
    travel = np.where(body, 1.07, np.where(within, 0.65, 0.56))

    # Do not move the crest into a previously quiet spoke. A single maximum
    # for the six columns permits the first two to double their bending.
    lookup = {(min(a, c), b, max(a, c)): i for i, (a, b, c) in enumerate(paths)}
    ids = np.array(
        [
            [
                lookup[min(a, c), b, max(a, c)]
                for a, b, c in zip(line, line[1:], line[2:])
            ]
            for line in grid[:, 2:8].T
        ]
    )
    upper = np.full_like(prior[0], 180)
    reserve = np.array([0.95, 0.72, 0.9, 0.75, 1.7, 0.56])
    upper[:, ids] = prior[0][:, ids].max(-1, keepdims=True) - reserve[:, None]
    radial = np.full_like(upper, 180)
    radial[:, ids[:2]] = prior[0][:, ids[:2]] - 0.59
    radial[:, ids[5, 1:]] = prior[0][:, ids[5, 1:]] - 0.84

    # course_measure order: turn, fold, log pitch/aspect, negative corner
    # sine, negative minimum stretch (center/corners), maximum stretch and
    # both triangle angle chords. Each target has a matching penalty slope.
    domains = (0, 3, 0, 1, 1, 1, 1, 1, 2, 2)
    mild = (5, 1, 0.24, 0.48, -0.91, -0.95, -0.93, 1.21, -25, 88)
    smooth = (2, 2, 64, 65, 119, 96, 82, 65, 2.3, 1.42)
    outer = (19, 10, 0.61, 1.14, -0.785, -0.811, -0.78, 1.68, -17.2, 97)
    bound = (69, 59, 670, 475, 944, 782, 742, 354, 26, 23)
    central = (17.9, 7.5, 0.445, 0.908, -0.803, -0.824, -0.777, 1.55, -20, 94)
    limit = (49, 38, 460, 409, 925, 682, 646, 276, 21, 11)
    progress = (1.75, 0.48, 0.062, 0.083, 0.041, 0.012, 0.012, 0.06, 1.23, 1.2)
    peak = (38, 35, 386, 469, 783, 753, 563, 177, 14, 10)
    slack = (1.2, 1, 0.07, 0.08, 0.035, 0.023, 0.031, 0.06, 1.9, 2.6)
    local = (12.6, 11.4, 158, 157, 294, 237, 210, 119, 6, 4.5)
    margin = (0.19, 0.22, 0.016, 0.004, 0.002, 0.005, 0, 0, 0.22, 0.06)
    preserve = (425, 445, 3320, 3140, 2480, 8400, 3230, 1510, 268, 198)

    # Precompute all envelopes from the input. Never use a moving maximum
    # in a residual: that would make the colored Jacobian non-local.
    terms = [[] for _ in domains]
    for i, (z, k) in enumerate(zip(prior[:10], domains, strict=True)):
        add = terms[i].append
        previous = z[:, seam[k]].max(1, keepdims=True)
        high = z.max(1, keepdims=True)
        center = z[:, core[k]].max(1, keepdims=True)
        target = np.minimum(center - progress[i], central[i])
        add((mild[i], smooth[i]))
        add((outer[i], bound[i]))
        add((high - progress[i], peak[i]))
        add((np.where(core[k], target, 120), limit[i] * 1.33))
        if i == 7:
            add(
                (np.where(touches(cells, middle), np.minimum(z + 0.12, 1.41), 120), 225)
            )
            add((np.where(core[k], center - 0.04, 120), 1875))
        add((np.where(seam[k], previous - margin[i], 120), preserve[i]))
        if i == 1:
            add((np.where(core[k], 3, 120), 29))
            add((np.where(seam[k], z - 0.03, 120), 120))
        if i == 8:
            add((high - 0.19, 1130))
        if i == 7:
            add((high - 0.015, 4620))
        if i == 3:
            add((high - 0.021, 3180))
        add((z + slack[i], local[i] * 1.15))
        if i == 0:
            add((np.where(seam[k], z - 0.20, 120), 96))
            add((radial, 211))
            add((upper, 265))
            add((np.where(z > 17, z - 0.25, z + 1.1), 19))
        elif i == 1:
            add((np.where(z > 7, z - 0.15, z + 1.1), 16))
            # Include the opposite half of the outer cells. Its rim hinge
            # need not contain a central handle, even when the quad does.
            add((np.where(z > 8.9, z - 0.55, 120), 168))
        elif i == 2:
            add((np.where(np.isin(paths[:, 1], grid[1:]), 0.435, 120), 800))
        elif i == 3:
            add((np.where(touches(cells, grid[1:4, 4:7]), np.log(2.26), 120), 445))
        elif i == 4:
            add((np.where(touches(cells, crest), -0.863, 120), 2220))

    # Ease the normal component near fixed skin; let the border slide tangentially.
    border = ~within & np.isin(free, cells[~np.isin(cells, free).all(1)])
    shell = np.where(border, 0.005, 0.020)
    force = np.where(border, 5900, 3350)
    guard = ~within & np.isin(free, cells[np.isin(cells, free[border]).any(1)])
    drag = np.where(border, 236, np.where(guard, 107, 10))
    # Protect the short side of the crossing even when the aspect ratio
    # improves by shortening both sides.
    edge = prior[10][:, core[1]].max(1, keepdims=True)
    edge_cap = np.where(core[1], edge - 0.018, 120)

    def residual(x, polish):
        out = [[] for _ in range(5)]
        values = measure(x)
        for i, (v, k) in enumerate(zip(values[:10], domains, strict=True)):
            scale = 1.2 if i == 3 else 1.31 if i == 4 else 1
            out[k].extend(
                ((v - cap) * slope * scale).ravel() for cap, slope in terms[i]
            )
            if i == 0:
                out[k].append(
                    ((v - (prior[0] + 1.08)) * (205 if polish else 38)).ravel()
                )
        out[1].append(((values[10] - edge_cap) * 4420).ravel())
        slide = x[0] + t * x[1]
        out[4] = [
            ((norm(slide) - radius) * 288).ravel(),
            (norm(x[1]) - travel) * 255,
            ((abs((support * slide).sum(-1)) - shell) * force).ravel(),
            (norm(slide) * drag).ravel(),
            norm(x[1]) * np.where(border, 160, 28),
        ]
        return [np.concatenate(rows) for rows in out]

    return residual, 18, ()
