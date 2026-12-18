"""Couple each projected jaw silhouette to the rails immediately behind it."""


def polish_chart(grid, flank, sole, bands, index, follow, hard):
    """Continue the lower chart through the heel; do not jump across a pole."""
    import numpy as np

    # The source flanks are not in sleeve order. Join by their shared station.
    collars = [index[f["nodes"]] for f in bands["flanks"]]
    (n,) = [row for row in collars if row[1] == flank[6]]
    if n.shape != (24,) or n.min() < 0 or len(set(n)) != 24:
        raise ValueError("Invalid live collar")
    front, crest, outer, heel, step, rear, last = flank[[1, 3, 4, 8, 12, 14, 15]]
    ridge = follow(crest, outer)
    edge = follow(front, heel)
    corner = follow(heel, last)
    turn = follow(step, last)
    back = follow(edge, turn)
    stop = follow(step, rear)
    if (
        follow(heel, edge) != n[19]
        or follow(ridge, edge) != turn
        or follow(stop, back) != turn
        or follow(n[9], n[8]) != n[7]
        or follow(n[8], n[7]) != n[6]
        or follow(n[2], n[3]) != n[4]
    ):
        raise ValueError("Broken lateral jaw support")
    wing = [n[20], n[8], n[9], n[19], ridge, edge, n[7], n[23], n[10]]
    bank = np.r_[wing, flank, corner, back, turn, stop, n[2], n[22]]
    column = [follow(i, j) for i, j in grid[:, -2:]]
    if column[1:] != sole["rim"][:3]:
        raise ValueError("Broken underside continuation")
    panel = np.column_stack((grid, column))
    # Continue three columns but stop one row short of the neck opening.
    row = [follow(i, j) for i, j in grid[-2:].T]
    for _ in range(3):
        row.append(follow(*row[-2:]))
    near = follow(flank[0], flank[11])
    if (
        row[3:5] != sole["rim"][3:5]
        or follow(back, stop) != row[-1]
        or follow(flank[11], near) != row[-1]
    ):
        raise ValueError("Broken rear jaw support")
    tail = np.r_[row, near, follow(rear, near)]
    moved = np.r_[panel.ravel(), bank, tail]
    if len(set(moved)) != 55 or hard.intersection(moved):
        raise ValueError("Overlapping or protected jaw polish")
    return panel, bank, tail


def oblique_chart(grid, bank, tail, sole, follow, hard, cells):
    """Cover both rims that exchange visibility under yaw, but not the neck edge."""
    import numpy as np

    rim = sole["rim"]
    a, b = rim[10:12]
    bridge, tip, bar, high, end = bank[[11, 14, 15, 16, 18]]
    cross = follow(bridge, high)
    outer = follow(b, a)
    stem = follow(tip, end)
    shoulder = follow(high, cross)
    pole = follow(shoulder, stem)
    # There is no opposite edge through the three-way pole. Recover the
    # other corner from its unique quad rather than picking a nearby point.
    junction = bank[29]
    trio = [pole, bar, junction]
    (quad,) = cells[np.isin(cells, trio).sum(1) == 3]
    (corner,) = set(quad) - set(trio)
    lower = follow(bar, junction)
    front = [a, cross, outer, corner, lower, pole, b]

    # Walk back from the port one column in from the open neck.
    near, top, bend, far, base = bank[[3, 24, 26, 27, 28]]
    fold = follow(top, far)
    pivot = follow(near, fold)
    inside = follow(fold, pivot)
    outside = follow(bend, pivot)
    rear = [outside, fold, follow(base, inside), follow(far, fold), pivot, inside]
    turn = follow(end, cross)
    cap = follow(pole, corner)
    wing = [
        turn,
        follow(outer, turn),
        stem,
        shoulder,
        follow(cap, lower),
        follow(corner, junction),
        cap,
        follow(a, b),
    ]
    if (
        wing[-1] != rim[12]
        or follow(b, wing[-1]) != grid[0, -1]
        or follow(tip, high) != outer
        or follow(bar, end) != cross
        or follow(bank[25], bend) != pivot
        or follow(rear[2], outside) != rear[3]
        or follow(wing[1], shoulder) != stem
    ):
        raise ValueError("Broken oblique jaw continuation")
    extra = np.array(front + rear + wing)
    moved = np.r_[grid.ravel(), bank, tail, extra]
    if len(set(moved)) != 76 or hard.intersection(moved):
        raise ValueError("Overlapping or protected oblique jaw")
    return extra


def polish_controls():
    """Millimetre displacements in the positive bank, not reference positions."""
    import numpy as np

    # The fourth column and the transverse rail below it share the turn
    # in tilted views. Keep the final open neck rim out of the fit.
    sole = [
        [-0.01679342, 0.09895945, 0.14219170],
        [-0.09352912, 0.17278645, -0.02250838],
        [-0.04554248, 0.12759659, -0.01450022],
        [0.03034800, 0.06396544, -0.02754103],
        [-0.04674132, -0.01839125, -0.03844526],
        [0.16057441, 0.02337278, -0.06601717],
        [0.13731092, 0.18647057, -0.08857335],
        [-0.00167085, 0.17023534, -0.04309892],
        [0.03181557, -0.03848418, -0.14179665],
        [-0.02687972, 0.04047373, -0.24169350],
        [0.05708472, 0.01668073, -0.24081626],
        [-0.09448003, 0.02828978, -0.22152769],
        [0.04409096, 0.00413086, -0.15793087],
        [-0.00621378, 0.11205581, -0.22113903],
        [-0.06691211, 0.18296275, -0.07456140],
        [-0.07927818, -0.20050833, 0.02500034],
    ]
    # Work from the upper wing through the old return to the heel.
    # Move both silhouettes, including the 3-way port, as one bank.
    flank = [
        [-0.24234153, 0.05074018, 0.01305681],
        [-0.14045134, 0.00978329, -0.20412603],
        [0.00435438, -0.01333649, -0.24754624],
        [0.08615363, -0.22245478, -0.06775745],
        [-0.22681178, -0.00436685, 0.10014668],
        [-0.10772782, -0.12343506, 0.18619267],
        [-0.05395043, -0.00962305, 0.01049541],
        [-0.11481747, -0.05768156, -0.00047135],
        [0.20864139, 0.11009182, 0.07641435],
        [-0.16690962, 0.06139794, -0.17232624],
        [-0.11902327, -0.18661696, -0.11190412],
        [-0.19092710, 0.00297822, -0.15814541],
        [-0.18697988, -0.13919258, -0.08467848],
        [-0.11377192, 0.10765445, 0.08269379],
        [0.11814618, 0.02151046, -0.21697767],
        [-0.05270357, 0.09536366, 0.05088280],
        [0.14404537, 0.19805031, -0.03878263],
        [0.09801473, 0.09345597, 0.03927530],
        [0.01341509, 0.05911098, 0.08115267],
        [0.00574545, 0.12547052, -0.12119238],
        [-0.11148918, -0.19255362, 0.03846835],
        [-0.05512754, -0.23768129, 0.04437199],
        [-0.03735259, 0.09299074, -0.12162649],
        [0.06809465, 0.05513763, 0.23206041],
        [0.12184851, -0.07905473, 0.09086718],
        [-0.03408139, -0.20297435, 0.13823523],
        [0.02664437, 0.06874943, 0.22761095],
        [-0.08426474, 0.10599579, 0.20773059],
        [-0.08552429, -0.12361726, -0.07967881],
        [-0.07014932, 0.01170627, 0.03193565],
        [-0.01209605, 0.01587108, -0.02347336],
    ]
    rear = [
        [0.06621728, 0.13369316, -0.18004968],
        [-0.06085418, 0.06949049, -0.23014755],
        [-0.06492884, 0.02887252, -0.23757108],
        [-0.10193861, 0.03214625, -0.18391008],
        [-0.00559250, 0.16069722, -0.16549265],
        [-0.05941322, 0.09889109, -0.21950339],
        [-0.12981693, -0.11090386, 0.15808102],
        [0.00944770, -0.19133298, 0.07418555],
    ]
    # Two visibility exchanges (7 + 6 handles) and their eight outer
    # supports. Solve once with the front, not as a second deformation.
    oblique = [
        [0.04301840, 0.04480792, -0.06008819],
        [0.11800398, 0.17613271, 0.12861646],
        [0.16492699, 0.03621621, -0.00594565],
        [0.00971835, 0.07846574, 0.02557754],
        [-0.10758572, 0.00019768, 0.00149874],
        [-0.07638824, 0.07531982, 0.17994305],
        [0.08330886, 0.04005815, -0.06494000],
        [-0.11153749, -0.02701862, -0.17420081],
        [-0.04232672, 0.15709555, -0.11099262],
        [-0.01195904, -0.03337883, 0.00960852],
        [0.00023404, -0.05144351, -0.06911547],
        [0.18176832, -0.00143785, -0.05386251],
        [0.21269203, -0.11180294, 0.06119212],
        [0.12059277, 0.10291930, 0.03914884],
        [0.02121070, 0.06439535, 0.02782733],
        [-0.02153622, 0.05102277, 0.16118189],
        [-0.00126978, 0.05238721, 0.04203564],
        [-0.13682425, -0.07549313, -0.02292157],
        [-0.08402132, -0.05306589, 0.00454819],
        [-0.02192187, 0.05014779, -0.01461595],
        [0.00103502, 0.07745894, -0.04541043],
    ]
    return np.array(sole + flank + rear + oblique)
