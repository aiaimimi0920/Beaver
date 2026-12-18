"""Join the lower oral rim, chin and open underside without an intermediate fan."""


def mental_chart(points, crown, side, neighbors, edge, fold, walk, disk):
    """Trace the old disk and five lip guides before recycling any interior slots."""
    (fan,) = [p for p in crown["chin_fan"] if p["side"] == side]
    (jaw,) = [
        p
        for p in crown["continuous_ribbons"]["panels"]
        if p["name"] == "mandible" and p["side"] == side
    ]
    rim = fan["rim"]
    axis = walk(rim[1::-1], 10)[::-1] + walk(rim[:2], 9)[2:]
    if not set(axis) <= set(crown["hard"]) or axis[12] not in fold:
        raise ValueError("Missing lower lip to sole centre crease")

    def outward(i, count, graph=None):
        adjacent = neighbors if graph is None else graph
        (j,) = [j for j in adjacent[i] if side * points[j, 0] > 0.01]
        return walk([i, j], count, graph)

    lip = outward(axis[0], 15, edge)
    corner = lip[-1]
    wall = walk(
        [corner, max(neighbors[corner] - edge.keys(), key=lambda i: points[i, 2])], 13
    )
    crest, upper, lower, bend, outer, rear = jaw["rows"]
    cap = [upper[-1], lower[-1], bend[-1]]
    hem = outer[:0:-1]
    bottom = outward(axis[-1], 9, edge) + [hem[-1]]
    seam = outward(axis[12], 10, fold)
    (underside,) = [p for p in crown["chin_sole"] if p["side"] == side]
    inside = underside["inside"]
    # write_sole in crown_transfer explicitly split this part even where
    # both normals are too close for Blender to separate them by itself.
    partition = [underside["rim"][0], inside[0], inside[1], inside[4]]
    start = seam.index(partition[0])
    if seam[start : start + len(partition)] != partition:
        raise ValueError("Missing authored underside shading partition")
    heel = outward(axis[12], 9)
    if (wall[-1], bottom[-2], seam[-1], heel[-1]) != (
        crest[-1],
        rear[1],
        hem[2],
        hem[0],
    ):
        raise ValueError("The oral wall no longer meets the mandibular chart")

    # The first row used to return twice around the corner. Keep its two
    # outgoing samples, but turn only once at the last lower-lip column.
    first = [axis[1]]
    for i in lip[1:-1]:
        (j,) = neighbors[i] - edge.keys()
        first.append(j)
    (turn,) = (neighbors[first[-1]] & neighbors[corner]) - edge.keys()
    (outer_turn,) = [i for i in neighbors[turn] - edge.keys() if len(neighbors[i]) == 3]
    first.extend([turn, outer_turn, wall[1]])
    second = outward(axis[2], 11)
    (next_in,) = [
        i for i in neighbors[wall[2]] - set(wall) if points[i, 2] < points[wall[2], 2]
    ]
    inward = walk([wall[2], next_in], 7)
    if second[-1] != inward[-1]:
        raise ValueError("Missing return into lower lip guide")
    guides = [first, second + inward[-2::-1], *[outward(i, 17) for i in axis[3:6]]]
    if [row[-1] for row in guides] != wall[1:6]:
        raise ValueError("Discontinuous lip guides")

    # Allow the adjacent courses to share the turn. Stop at the existing
    # crest, the two hard cheek posts, and the original open perimeter.
    support = wall[1:-1] + cap + hem + bend[1:8]
    for row in (upper, lower):
        support.extend(row[1:6] + row[7:11])
    disk(
        "mentum",
        lip[:-1] + wall + cap + hem + bottom[-2:0:-1] + axis[:0:-1],
        186,
        top=lip,
        wall=wall,
        cap=cap,
        hem=hem,
        bottom=bottom,
        axis=axis,
        guides=guides,
        heel=heel,
        seam=seam,
        partition=partition,
        support=support,
    )


def mental_grid(points, motion, faces, plans, kept, hard, sample):
    from itertools import pairwise

    import numpy as np

    size = len(points)
    subdivisions = []

    def divide(row, counts):
        nonlocal size
        result = row[:1]
        for (i, j), n in zip(pairwise(row), counts, strict=True):
            path = [i, *range(size, size + n - 1), j]
            if n > 1:
                subdivisions.append(path)
            result.extend(path[1:])
            size += n - 1
        return result

    def lattice(rows):
        return [
            [i, j, l, k]
            for a, b in pairwise(rows)
            for (i, j), (k, l) in zip(pairwise(a), pairwise(b))
        ]

    left, right = plans
    if left.axis != right.axis or (left.sign, right.sign) != (1, -1):
        raise ValueError("Incompatible centre rails")
    axis = left.axis
    center = axis[:12] + divide(axis[12:], [1, 2, 2, 3])
    for plan in plans:
        plan.original = faces[plan.slots]
        # Fit twelve continuous lower columns without moving the lip, the
        # chin tip or a single original station on the open perimeter.
        bottom = divide(plan.bottom, [1, 1, 1, 1, 1, 2, 2, 2, 1])
        plan.ids = ids = np.r_[plan.body, np.arange(size, size + 253 - len(plan.body))]
        size += len(ids) - len(plan.body)
        rows = np.empty((13, 17), int)
        rows[0, :15] = plan.top
        rows[1:12, 1:16] = ids[:165].reshape(11, 15)
        rows[12, 1:12] = ids[165:176]
        rows[:, 0], rows[1:, -1] = center[:13], plan.wall[1:]
        rows[12, 12:16] = [plan.hem[0], *plan.cap[::-1]]
        sole = np.empty((9, 13), int)
        sole[0] = rows[12, :13]
        sole[:, 0], sole[:, -1] = center[12:], plan.hem
        sole[1:-1, 1:-1] = ids[176:].reshape(7, 11)
        sole[-1] = bottom
        plan.rows = [plan.top, *rows[1:].tolist()]
        plan.sole = sole.tolist()
        # The two extra positions on row one meet around one three-way;
        # don't collapse a cell onto the last edge of the opening.
        bridge = [plan.top[-1], plan.wall[1], rows[1, 15], rows[1, 14]]
        cells = lattice(plan.rows) + [bridge] + lattice(plan.sole)
        plan.cells = np.array(cells)[:, :: plan.sign]
        plan.tips = np.empty((0, 3), int)
        plan.fold = plan.sole[0][:6] + plan.sole[1][6:12] + [plan.sole[2][-1]]
    free = np.unique(np.concatenate([np.r_[p.ids, p.support] for p in plans]))
    if set(free) & hard or len(free) != sum(
        len(set(p.support)) + len(p.ids) for p in plans
    ):
        raise ValueError("Overlapping or protected lower face controls")
    grid = np.vstack([kept, *[p.cells for p in plans]])
    rest, delta = np.empty((2, size, 3))
    for src, dst in ((points, rest), (motion, delta)):
        dst[: len(src)] = src
        for line in subdivisions:
            dst[line[1:-1]] = np.linspace(src[line[0]], src[line[-1]], len(line))[1:-1]

    def loft(rows, high, low):
        u = np.linspace(0, 1, len(high))[:, None]
        for row, seed in zip(
            rows[1:-1], np.linspace(high, low, len(rows))[1:-1], strict=True
        ):
            seed += (rest[row[0]] - seed[0]) * (1 - u) + (rest[row[-1]] - seed[-1]) * u
            yield seed[1:-1]

    for plan in plans:
        heel = points[plan.heel]
        arc = np.r_[0, np.cumsum(np.linalg.norm(np.diff(heel, axis=0), axis=1))]
        heel = np.column_stack(
            [np.interp(np.linspace(0, arc[-1], 13), arc, x) for x in heel.T]
        )
        landing = np.vstack((heel, points[plan.rows[-1][13:]]))
        guides = points[plan.guides]
        seeds = np.vstack(
            [
                *guides[:, 1:-1],
                *loft(plan.rows[5:], guides[-1], landing),
                heel[1:-1],
                *loft(plan.sole, heel, rest[plan.sole[-1]]),
            ]
        )
        hit, w = sample(points, plan.original, seeds)
        for src, dst in ((points, rest), (motion, delta)):
            dst[plan.ids] = np.einsum("ni,nij->nj", w, src[plan.original[hit]])
    return grid, free, rest, delta, subdivisions
