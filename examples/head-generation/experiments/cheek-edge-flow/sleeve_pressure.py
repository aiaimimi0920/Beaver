"""Anatomical constraints on the turn into the fixed midline; lengths in mm."""


def sleeve_nodes(points, cells, free, hard, plan):
    import numpy as np

    inside = np.array(plan["inside"])
    near = np.r_[inside, plan["rim"]]
    for _ in range(4):
        near = np.unique(cells[np.isin(cells, near).any(1)])
    allowed = np.intersect1d(near, np.r_[inside, free])
    x, y, z = points[allowed].T
    active = allowed[(x < -0.01) & (z < 1561) & (y < -42)]
    if not set(inside) <= set(active) or set(active) & hard:
        raise ValueError("Chin fit crossed a protected station")
    return active


def sleeve_pressure(panel, plan, previous, field, outer, guides):
    """Distinguish surviving stations from the new bend, including recycled slots."""
    from types import SimpleNamespace

    import numpy as np

    inside, rim, rows = (np.array(plan[k]) for k in ("inside", "rim", "rails"))
    local, grid, points = panel.stations, panel.cells, panel.points
    base = panel.turn
    history = set(map(tuple, previous))
    fresh = np.isin(local, inside).any(1) | np.array(
        [tuple(t) not in history for t in local]
    )
    rails = {
        (min(x, z), y, max(x, z))
        for row in rows
        for x, y, z in zip(row, row[1:], row[2:])
    }
    along = np.array([tuple(t) in rails for t in local])
    across = np.isin(local, rows).all(1) & np.isin(local[:, 1], rows[:, 1:-1]) & ~along
    if along.sum() != 27:
        raise ValueError("Missing continuous chin rails")
    limit = base - 0.00095
    strength = 3420 * np.where(base.min((0, 2)) < 0.18, 2.8, 1.0)
    strength[points[local[:, 1], 2] > 1551] *= 1.6
    limit[:, ~fresh & along] = np.maximum(base[:, ~fresh & along], 0.081)
    strength[~fresh & along] = 1980
    limit[:, fresh], strength[fresh] = 0.388, 4.7
    ridge = fresh & np.isin(local, field[4]).any(1)
    limit[:, ridge], strength[ridge] = 0.43, 14.5
    limit[:, fresh & along], strength[fresh & along] = 0.097, 2100
    limit[:, fresh & across], strength[fresh & across] = 0.13, 14
    stiffness = 46000 * strength[None, :, None]

    def stations(turn, pitch):
        over = np.maximum(turn - limit, 0)
        brim = pitch - np.clip(pitch, -0.6, 0.6)
        dp = pitch - panel.pitch
        dp[:, fresh] = 0
        cost = np.sum(stiffness * over**2)
        cost += 12600 * np.sum(brim**2) + 30 * np.sum(dp**2)
        return cost, stiffness * over, 12600 * brim + 30 * dp

    # Feeding the upper two rows is hardest with the jaw dropped. Let that
    # angle relax slightly rather than moving the lip seal or the center seam.
    patch = np.isin(grid, inside).any(1)
    border = np.isin(grid, rim).any(1)
    face = np.isin(grid, rows).all(1)
    feed = np.isin(grid, rows[:, :3]).all(1)
    entry = np.isin(grid, rows[:, 2:5]).all(1)
    fold_cell = np.isin(grid, field[4]).sum(1) >= 3
    lip = (points[grid].mean(1)[:, 2] > 1550.9) & ~patch
    target = np.where(patch, 0.80, np.where(border, 0.73, 0.71))
    target[face], target[feed] = 0.978, 0.964
    gain = 9400 * np.where(patch, 1, np.where(border, 2.4, 1.44))
    gain[fold_cell], target[fold_cell] = 9400 * 11, 0.785
    gain[lip], target[lip] = 1880, 0.54
    gain[face] *= 192
    gain[feed] *= 3.2
    gain[entry] *= 11.2
    gain[patch & ~face] *= 12
    goals = np.broadcast_to(target, (len(panel.phases), len(grid))).copy()
    goals[:, entry] -= panel.phases[:, None] * 0.063
    floor = np.minimum(panel.length * 0.9, 1.4)
    floor[:, patch], floor[:, face] = 1.66, 2.36
    # Do not pay for a smooth rail by folding its feeder against a fixed
    # vertex. Keep the existing skinny lip sectors out of this barrier.
    barrier = np.minimum(panel.sine - 0.033, 0.62)
    guard = 14500000 * (~patch & ~lip)[None, :, None, None]

    def corners(sine, length):
        excess = np.minimum(sine - goals[:, :, None, None], 0)
        bound = gain[None, :, None, None] * excess
        low = np.minimum(sine - barrier, 0)
        space = np.minimum(length - floor, 0)
        cost = np.sum(bound * excess) + 3900 * np.sum(space**2)
        cost += np.sum(guard * low**2)
        return cost, bound + guard * low, 3900 * space

    # Guard the lateral skin separately: a reasonable average can hide a
    # single sharp hinge next to the newly redirected longitudinal rows.
    roof = panel.jump + 0.025
    seam = np.isin(panel.pairs, inside).any((1, 2))
    roof[:, seam] = 0.21
    center = points[panel.pairs].mean((1, 2))
    cheek = (abs(center[:, 0]) > 16) & (center[:, 2] < 1554)
    roof[:, cheek] = np.minimum(roof[:, cheek], 0.103)
    cap = np.where(cheek[None, :, None], 0.252, 1.95)
    smooth = np.where(cheek[None, :, None], 0.118, np.maximum(0.145, roof - 0.065))
    tied = np.where(seam, 0.6, 1.0)[None, :, None]
    tied[:, cheek] *= 48
    tied[0, cheek] *= 1.65

    def hinges(size):
        surge = np.maximum(size - roof, 0)
        rem = np.maximum(size - smooth, 0)
        high = np.maximum(size - cap, 0)
        cost = np.sum(tied * surge**2) + 980 * np.sum(high**2) + 0.3 * np.sum(rem**2)
        return 23000 * cost, 23000 * (tied * surge + 980 * high + 0.3 * rem)

    fold = np.r_[field[4], field[-2:-4:-1, -1]]
    if not np.isin(np.r_[rows.ravel(), fold, outer], panel.ids).all():
        raise ValueError("Incomplete chin guide")
    guide = guides(
        panel.samples,
        np.searchsorted(panel.ids, rows),
        np.searchsorted(panel.ids, fold),
        np.searchsorted(panel.ids, outer),
        panel.norm,
        panel.dot,
    )
    kept = ~np.isin(panel.active, inside)
    return SimpleNamespace(
        stations=stations,
        corners=corners,
        hinges=hinges,
        guide=guide,
        contour=27400,
        scale=1,
        hold=2400 * kept[None, :, None],
        drag=np.where(kept, 90, 3)[:, None],
        penalty=11500,
        radius=np.where(kept[:, None], 1.75, 4.0),
        steps=2650,
    )
