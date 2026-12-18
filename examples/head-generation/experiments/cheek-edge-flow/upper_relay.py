"""Upper lid support between the medial corner and the moving brow arch."""


def relay_stations(active, follow, hard, protected):
    """Grow both rails from the ordered blink wedge. No fitted vertex numbers."""
    import numpy as np

    if len(active) != 12 or len(set(active)) != 12 or min(active) < 0:
        raise ValueError("Missing upper relay")
    seed = np.asarray(active[:10]).reshape(5, 2)
    rows = []
    for line in seed.T:
        track = list(line)
        for count in (2, 4):
            track.reverse()
            for _ in range(count):
                track.append(follow(*track[-2:]))
        rows.append(track[::-1])
    grid = np.column_stack((*rows, [follow(a, b) for a, b in zip(*rows, strict=True)]))
    if not np.array_equal(grid[3:1:-1, 0], active[10:]):
        raise ValueError("Broken upper relay wedge")
    for line in grid.T:
        if any(follow(a, b) != c for a, b, c in zip(line, line[1:], line[2:])):
            raise ValueError("Broken upper relay crossing")
    ids = grid.ravel()
    if len(set(ids)) != 33 or hard.intersection(ids) or np.isin(ids, protected).any():
        raise ValueError("Protected upper relay")
    return ids


def relay_handles(points, blink):
    """Mirror three interlocking support rails, never the lid contact itself."""
    import numpy as np

    width = np.repeat([0, 1, 2, 3], [2, 2, 2, 5])
    live = (np.arange(3) < width[:, None]).ravel()
    if (
        not (np.diff(points[::3, 0]) < 0).all()
        or not (points[:, 0] < 0).all()
        or not (blink[live, 2] < -0.001).all()
        or blink[~live].any()
    ):
        raise ValueError("Changed upper relay orientation or blink field")
    # Rest and relative-key corrections in mm, not absolute endpoints. The
    # last two columns carry all three descending tracks past the old wedge.
    rest = [
        [-0.00684973, -0.02210519, 0.10234938],
        [-0.03536854, -0.01042903, 0.07506257],
        [0.00406107, 0.01620605, 0.04723832],
        [-0.01333657, -0.02261724, 0.05585369],
        [-0.03670917, -0.02468781, 0.11474411],
        [-0.06659332, -0.04544378, 0.09250575],
        [-0.05640702, -0.05363467, 0.03691037],
        [-0.05196288, -0.04417171, 0.10980182],
        [-0.06903756, -0.05090786, 0.10387772],
        [-0.04841857, 0.00014287, -0.00753971],
        [-0.02107603, 0.01074897, -0.04232676],
        [0.01620912, 0.00416285, 0.02152361],
        [0.01716484, 0.07603633, -0.07988372],
        [0.09210821, 0.11495403, -0.12703968],
        [0.12703968, 0.11157409, -0.11519476],
        [0.04952535, 0.03464681, 0.0448106],
        [0.07411935, 0.03436108, 0.02938247],
        [0.05622541, 0.04255571, 0.01019853],
        [0.04828643, -0.00318108, 0.10616391],
        [0.05126828, -0.03000812, 0.11670244],
        [0.01606005, -0.04258617, 0.10266434],
        [0.03594616, -0.05341251, 0.12703968],
        [0.03210527, -0.07957034, 0.12703968],
        [0.00731296, -0.07139736, 0.12703968],
        [0.03337903, -0.07406614, 0.11464631],
        [0.05565839, -0.03619932, 0.10245586],
        [0.02640471, -0.00691368, 0.09382822],
        [0.01376203, -0.01594694, 0.03434625],
        [0.03413599, -0.00008925, 0.03595796],
        [0.04369384, 0.02479896, 0.01589988],
        [-0.02964664, -0.01221687, -0.01253128],
        [-0.00963654, 0.007001, -0.0265514],
        [0.04580001, 0.0302195, -0.05141665],
    ]
    correction = np.zeros_like(blink)
    correction[live] = [
        [0.07991081, 0.04379335, -0.05099539],
        [0.08789693, 0.05706182, -0.07489036],
        [0.05303628, 0.04589203, -0.11165673],
        [-0.0269453, -0.0101633, -0.04485522],
        [0.02827464, 0.02294764, -0.08165516],
        [-0.02310589, 0.00852464, -0.03648134],
        [0.03696192, -0.0039714, 0.01310861],
        [0.02679312, -0.00418774, 0.01526801],
        [-0.03343678, -0.01063384, 0.05611136],
        [0.05563172, 0.00328376, 0.08795242],
        [0.04461015, 0.02404457, 0.09239741],
        [0.04039112, 0.02465445, 0.09816454],
        [0.03325253, 0.01254202, 0.10305049],
        [0.05147226, -0.02621406, 0.101869],
        [0.07281907, -0.02618208, 0.09052586],
        [0.01822788, -0.0313805, 0.07104103],
        [0.03009128, -0.0388003, 0.11799211],
        [0.04790881, -0.03578311, 0.09965879],
        [0.00714549, -0.02187398, 0.04975132],
        [0.01486949, -0.01950878, 0.08972929],
        [0.01947657, -0.00470265, 0.10690258],
    ]
    return np.stack((rest, correction)) * [-1, 1, 1]
