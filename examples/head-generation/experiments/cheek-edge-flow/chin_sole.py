"""Resolve the nested underside of each authored chin sleeve before compaction."""


def chin_sole_chart(sleeve, skin, cells, hard):
    """Use the five sleeve end cells, then trace the untreated half of the chin."""
    import numpy as np

    side = sleeve["side"]
    rail, left, right = sleeve["inside"][-3:]
    toe, _, far, jaw = sleeve["cells"][-5]
    _, start, bend, _ = sleeve["cells"][-4]
    _, cap, tail, _ = sleeve["cells"][-1]
    if sleeve["cells"][-5:] != [
        [toe, rail, far, jaw],
        [rail, start, bend, left],
        [rail, left, right, far],
        [left, bend, cap, right],
        [right, cap, tail, far],
    ]:
        raise ValueError("Broken chin sleeve end")

    def fourth(*three):
        (q,) = cells[np.isin(cells, three).sum(1) == 3]
        (i,) = set(q) - set(three)
        return i

    lower = fourth(start, bend, cap)
    pole = fourth(cap, tail, lower)
    wing = fourth(tail, pole, far)
    flank = fourth(wing, far, jaw)
    outer, shoulder, foot = sleeve["rails"][-1][4:7]
    base = fourth(shoulder, foot, start)
    low = fourth(base, start, lower)
    post = fourth(lower, low, pole)
    back = fourth(post, pole, wing)
    inside = np.array([start, bend, pole, wing, cap, rail, jaw, back, flank])
    drop = np.array([left, right, tail, lower, far])
    active = np.r_[inside, drop]
    source = skin[np.isin(skin, active).any(1)]
    edges = {(a, b) for row in source[:, ::side] for a, b in zip(row, np.roll(row, -1))}
    border = edges - {(b, a) for a, b in edges}
    around = dict(border)
    if (
        len(source) != 39
        or len(edges) != 117
        or len(around) != len(border)
        or len(around) != 13
        or set(around) != set(around.values())
        or base not in around
    ):
        raise ValueError("Broken chin sole boundary")
    rim = [base]
    for _ in range(12):
        rim.append(around[rim[-1]])
    if (
        len(set(rim)) != 13
        or around[rim[-1]] != base
        or len(set(source.flat)) != 27
        or set(source.flat) != set(rim).union(active)
        or hard.intersection(source.flat)
        or rim[1:3] != [low, post]
        or rim[9:] != [toe, sleeve["rails"][-1][3], outer, shoulder]
        or [int(np.sum(cells == i)) for i in active]
        != [5, 3, 4, 4, 4, 5, 4, 4, 4, 3, 3, 3, 4, 5]
    ):
        raise ValueError("Changed chin poles, jaw rails or protected crease")
    return inside, drop, np.array(rim), source


def sole_sectors(rows, chain, rail, front_rim, side):
    """Verify the two opposite UV charts share exactly the intended oriented chain."""
    from itertools import pairwise

    import numpy as np

    front = np.isin(rows, np.r_[chain, rail, front_rim]).all(1)
    # The new backing has one ear whose three vertices are on the fold.
    front &= ~np.isin(rows, chain).all(1)

    def border(faces):
        e = {(i, j) for row in faces[:, ::side] for i, j in zip(row, np.roll(row, -1))}
        if len(e) != 3 * len(faces):
            raise ValueError("Repeated chin sector")
        return e - {(j, i) for i, j in e}

    primary, backing = border(rows[front]), border(rows[~front])
    rim = np.r_[chain, front_rim]
    if primary != set(zip(rim, np.roll(rim, -1))) or primary.intersection(
        (j, i) for i, j in backing
    ) != set(pairwise(chain)):
        raise ValueError("Open or reversed underside chart")
    return np.where(front, 1, 2)


def join_chin_sole(points, skin, bands, cells, offsets, network, write, trace, sectors):
    """Feed the long side into a single three-way return instead of a box of poles."""
    import numpy as np

    hard = set(bands["hard"])
    paths, pairs = network(cells, hard)
    panels = []
    for side in (-1, 1):
        (sleeve,) = [r for r in bands["sleeves"] if r["side"] == side]
        inside, drop, rim, source = trace(sleeve, skin, cells, hard)
        start, bend, pole, wing, cap, rail, jaw = inside[:7]
        left, right, tail, lower, far = drop
        box = [bend, cap, left, right, tail]
        keep = ~np.isin(cells, box).any(1)
        rest = cells[keep].copy()
        rest[rest == lower] = bend
        rest[rest == far] = cap
        new = np.array([[bend, pole, wing, cap], [cap, rail, start, bend]])
        cut = [rim[2], pole, lower, rim[1]]
        wedge = np.isin(source, cut).all(1)
        if (
            (~keep).sum() != 7
            or wedge.sum() != 2
            or set.intersection(*map(set, source[wedge])) != set(cut[::2])
            or set(offsets).intersection(source.flat)
            or not (points[source, 0] * side > 0).all()
        ):
            raise ValueError("Unstable chin return footprint")
        cells = np.vstack((rest, new))
        after = source[~wedge & ~np.isin(source, box).any(1)].copy()
        after[after == lower] = bend
        after[after == far] = cap
        # Retain the other hidden diagonals. The rear buffer's long cut
        # switches to the opposite pair to avoid a very thin triangle.
        backing = np.array([[pole, bend, rim[1]], [rim[1], rim[2], pole]])
        target = np.vstack(
            (
                after,
                backing[:, ::side],
                new[:, [1, 2, 3, 3, 0, 1]].reshape(-1, 3)[:, ::side],
            )
        )
        old_line = [rim[0], start, bend, cap, tail, far, jaw, rim[8]]
        new_line = [rim[0], start, bend, cap, jaw, rim[8]]
        before_tags = sectors(source, old_line, [rail, left, right], rim[9:], side)
        after_tags = sectors(target, new_line, [rail], rim[9:], side)
        if (
            (before_tags == 1).sum() != 16
            or (after_tags == 1).sum() != 10
            or len(target) != 29
        ):
            raise ValueError("Missing chin skin sector")
        write(source, target, inside, drop, rim, (before_tags, after_tags))
        panels.append(
            {
                "side": side,
                "source_inside": np.r_[inside, drop].tolist(),
                "inside": inside,
                "rim": rim,
                "cells": new,
            }
        )

    final, shared = network(cells, hard)
    if len(final) != len(paths) + 4 or len(shared) != len(pairs) + 12:
        raise ValueError("Lost chin through-stations")
    return cells, panels
