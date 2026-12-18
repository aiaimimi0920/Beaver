"""Ease the lower smile arc without moving lip seams or the chin rails."""


def arc_chart(panel, cells, follow):
    """Trace through ordinary stations. Locate both junctions by face incidence."""
    import numpy as np

    grid = np.asarray(panel("lip_transitions")["core"])
    mouth = panel("mouth_ribbons")
    rim, nodes = (np.asarray(mouth[k]) for k in ("rim", "inside"))
    if grid.shape != (5, 6) or rim.shape != (34,) or nodes.shape != (60,):
        raise ValueError("Missing smile arc anchors")

    def fourth(*trio):
        (cell,) = cells[np.isin(cells, trio).sum(1) == 3]
        (other,) = set(cell) - set(trio)
        return other

    def trace(seeds, before, after):
        paths = []
        for seed in seeds:
            line = list(seed)
            if any(follow(a, b) != c for a, b, c in zip(line, line[1:], line[2:])):
                raise ValueError("Interrupted smile arc")
            for n in (before, after):
                line.reverse()
                for _ in range(n):
                    line.append(follow(*line[-2:]))
            if len(set(line)) != len(line):
                raise ValueError("Folded smile arc")
            paths.append(line)
        return np.asarray(paths)

    heel = follow(nodes[54], rim[23])
    pivot = fourth(rim[23], rim[24], heel)
    support = fourth(rim[25], rim[24], pivot)
    end = fourth(*grid[1:4, 0])
    back = fourth(grid[3, 0], grid[4, 0], end)
    inside = np.r_[rim[22:26], heel, pivot, grid[1, 4]]
    fan = np.r_[end, grid[1:4, 0]]
    free = np.r_[
        grid[0, 2:],
        grid[1:3].ravel(),
        grid[3, :4],
        end,
        back,
        rim[23:27],
        heel,
        pivot,
        support,
        nodes[50:55],
        nodes[39:45],
        nodes[30:33],
        nodes[28:30],
    ]
    rails = np.asarray(panel("sleeves")["rails"])
    chin = np.asarray(panel("chin_entry")["grid"]).ravel()
    degree = np.bincount(cells.ravel())
    if (
        len(set(free)) != 45
        or rails.shape != (3, 11)
        or np.isin(free, np.r_[rails.ravel(), chin]).any()
        or not np.array_equal(degree[inside], [4, 4, 4, 4, 4, 5, 4])
        or not np.array_equal(degree[fan], [5, 4, 3, 4])
    ):
        raise ValueError("Invalid smile junction or protected chin rail")
    # Four short rows, four crossing columns, a long wrap and two lip
    # returns. Neither pole is assumed to continue through its odd vertex.
    lines = (
        trace(grid[:4], 0, 1),
        trace(grid[:, 1:5].T, 1, 1),
        trace([rim[24:21:-1]], 2, 5),
        trace([[rim[23], nodes[54]], [rim[25], nodes[52]]], 2, 4),
    )
    if not np.array_equal(lines[1][-1], lines[2][0, 3:]):
        raise ValueError("Detached lower column")
    course = panel("cheek_course")
    regions = (
        inside,
        fan,
        course["inside"],
        panel("upper_wing")["active"],
        panel("jaw_spacing")["active"],
        chin,
        course["active"],
    )
    return free, inside, grid, (regions, lines)


def arc_fit(free, inside, grid, context, groups, sample, field, windows, limits):
    """Fit pose envelopes and long lines together; only disjoint terms share a color."""
    import numpy as np

    regions, lines = context
    points, motion, local_ids = field
    t, measure, support, norm = sample
    if tuple(map(len, groups)) != (118, 65, 122, 200):
        raise ValueError("Incomplete lower arc")
    paths, _, _, hinges = groups
    zones = (0, 3, 0, 1, 1, 1, 1, 1, 2, 2, 1, 1)
    old = measure(np.zeros((2, len(free), 3)))
    terms, banks = limits(groups, regions, old, zones)
    central = np.isin(free, np.r_[inside, regions[1]])
    band = np.isin(free, grid)
    radius = np.where(central, 1.17, np.where(band, 0.72, 0.51))
    travel = np.where(central, 0.68, np.where(band, 0.64, 0.55))
    # Stagger samples at the change of active segment, not only the
    # mid-pose. A window touches its entire polyline in the Jacobian.
    tc = np.array(
        [
            0,
            3 / 64,
            0.11,
            13 / 64,
            0.285,
            0.4,
            29 / 64,
            0.5,
            0.55,
            0.59,
            0.625,
            0.69,
            0.80,
            0.91,
            1.0,
        ]
    )[:, None, None]
    seq, arc = windows(points, motion, tc, free, lines)
    before = arc(np.zeros((len(tc), len(free), 3)))
    lookup = np.full(len(points), -1)
    lookup[free] = local_ids

    # A stronger bound on the worst station alone can still spread a fold
    # across many quieter stations. Protect the root mean square of each neighbouring bank.
    domains = []
    for stations, _, _, folds in banks:
        local = lookup[np.unique(np.r_[paths[stations].ravel(), hinges[folds].ravel()])]
        domains.append(local[local >= 0])
    width = max(map(len, domains))
    union = np.vstack(
        [np.pad(g, (0, width - len(g)), constant_values=-1) for g in domains]
    )

    def energy(values):
        def rms(x):
            degrees = np.degrees(2 * np.arcsin(np.radians(x) * 0.5))
            return np.sqrt(np.mean(np.square(degrees), axis=-1))

        return np.stack(
            [
                np.column_stack([rms(v[:, bank[k]]) for bank in banks])
                for v, k in zip(values[:2], (0, 3), strict=True)
            ]
        )

    prior = energy(old)
    pressure = np.array([[2830, 1870, 880, 1460], [4570, 3840, 1390, 3770]])[:, None, :]
    margin = np.array([[0.037, 0.018, 0.02, 0.025], [0.018, 0.021, 0.015, 0.022]])[
        :, None, :
    ]

    def residual(x, polish):
        out = [[] for _ in range(5)]
        soft = 0.44 if polish else 0.9
        hard = 1.23 if polish else 0.10
        values = measure(x)
        for j, (v, k) in enumerate(zip(values, zones, strict=True)):
            out[k].extend(
                ((v - limit) * cost * (hard if protect else soft)).ravel()
                for limit, cost, protect in terms[j]
            )
            if j == 0:
                out[k].append(((v - (old[0] + 1.35)) * (166 if polish else 25)).ravel())
        slide = x[0] + t * x[1]
        out[4] = [
            ((norm(slide) - radius) * 311).ravel(),
            (norm(x[1]) - travel) * 716,
            ((abs((support * slide).sum(-1)) - 0.024) * 2230).ravel(),
            (norm(slide) * 12.0).ravel(),
            norm(x[1]) * 27.0,
        ]
        # First vertical passes next to the three-way return: ask for a
        # smaller change there, but keep it even when the main arc improves.
        want = np.full(len(seq), 0.21 if polish else 0.34)
        want[4] = 0.147
        weight = np.full(len(seq), 708.0 if polish else 183.0)
        weight[4] *= 2.71
        weight[6] *= 1.8
        weight[2] *= 2.1
        paired = (arc(x[0] + tc * x[1]) - before + want) * weight
        smooth = (energy(values) - prior + margin) * pressure * (1 if polish else 0.1)
        return [np.concatenate(r) for r in out] + [paired.ravel(), smooth.ravel()]

    return residual, 22, (lookup[seq], union)
