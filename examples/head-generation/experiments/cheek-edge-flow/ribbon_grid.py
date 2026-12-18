"""Lay out continuous courses. Only the two open ends may carry a loose triangle."""


def ribbon_grid(plans, size, hard):
    from itertools import pairwise

    import numpy as np

    def lattice(rows):
        return [
            [i, j, l, k]
            for a, b in pairwise(rows)
            for (i, j), (k, l) in zip(pairwise(a), pairwise(b))
        ]

    def assign(plan, rows, cells, tips=()):
        if len(cells) * 2 + len(tips) != len(plan.rim) - 2 + 2 * len(plan.ids):
            raise ValueError(f"{plan.name}: incomplete grid")
        plan.rows = [list(map(int, row)) for row in rows]
        plan.cells = np.array(cells)[:, :: plan.sign]
        plan.tips = np.array(tips, dtype=int).reshape(-1, 3)[:, :: plan.sign]

    for bank in (plans[:4], plans[4:]):
        cap, side, eye, jaw = bank
        if hard.intersection(np.concatenate([g.body for g in bank])) != set(
            jaw.descent[1:]
        ):
            raise ValueError("Unexpected protected station in ribbon interior")
        # Transfer the old orbital diamonds and the redundant chin fan slots to
        # the two growing charts. Never compact the exterior index space.
        available = np.setdiff1d(jaw.body, jaw.descent)
        jaw.ids = np.r_[available[:37], jaw.descent[1:]]
        eye.ids = np.empty(0, int)
        extra = np.r_[eye.body, available[37:]]
        side.ids = np.r_[side.body, extra[:12]]
        cap.ids = np.r_[cap.body, extra[12:], np.arange(size, size + 57)]
        size += 57

        grid = np.empty((11, 23), int)
        grid[:, 0], grid[:, -1] = cap.center, cap.outer
        grid[0], grid[-1] = cap.bottom, cap.top
        grid[1:-1, 1:-1] = cap.ids.reshape(9, 21)
        assign(cap, grid, lattice(grid))

        # Carry six courses all the way from the mandibular crease past
        # the ear. Clip only at the receding open edge, not within the temple.
        rows = [side.foot]
        tips = []
        back = side.back
        cur = iter(side.ids)
        for k in range(1, 35):
            width = min(6, 34 - k)
            b = k + (k >= 26) + (k >= 28)
            row = [side.front[k], *(next(cur) for _ in range(width - 1))]
            if width:
                row.append(back[b])
            if k in (26, 28):
                tips.append([back[b - 1], back[b], row[-2]])
            if width < 6:
                tips.append(rows[-1][-2:] + row[-1:])
            rows.append(row)
        cells = lattice(rows)
        # End the two extra rear samples against the open edge.
        for k in (26, 28):
            bay = [rows[k - 1][-2], rows[k - 1][-1], rows[k][-1], rows[k][-2]]
            cells[cells.index(bay)][2] = back[back.index(bay[2]) - 1]
        assign(side, rows, cells, tips)

        # Five edges on the lateral crest, five on the orbital turn. Land
        # the extra path at one natural five-way, not two stacked 3/5 pairs.
        left, right = eye.rail, eye.orbit
        rows = list(zip(left[:5], right[:5]))
        a, b = eye.landing
        cells = [c[::-1] for c in lattice(rows)]
        cells.extend([[left[4], left[5], a, right[4]], [a, b, right[5], right[4]]])
        assign(eye, [*rows, [left[5], a, b, right[5]]], cells)

        # A single Y under the rear jaw feeds the shorter sole, allowing
        # every cheek column to continue over the mandibular crease.
        upper = np.empty((3, 13), int)
        lower = np.empty((4, 10), int)
        upper[0] = jaw.top
        upper[:, 0], upper[:, -1] = jaw.rear[:3], jaw.chin[:3]
        upper[:, 6] = jaw.descent
        cur = iter(jaw.ids[:-2])
        for row in upper[1:]:
            for i in [*range(1, 6), *range(7, 12)]:
                row[i] = next(cur)
        lower[0] = upper[-1, 3:]
        lower[:, 0] = upper[-1, 3::-1]
        lower[:, -1] = jaw.chin[2:]
        lower[1:-1, 1:-1] = [[next(cur) for _ in range(8)] for _ in range(2)]
        lower[-1] = [jaw.rear[2], jaw.rear[3], next(cur), jaw.rear[4], *jaw.sole[::-1]]
        tip = lower[-1, 1:4].tolist()
        assign(jaw, [*upper, *lower[1:]], lattice(upper) + lattice(lower), [tip])
    return size
