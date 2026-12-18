"""One frontal support curve from the chin roll to the top of the temple."""


def pinna_contour(before, skin, sole, cells, cage, ids, side, sweep):
    from itertools import pairwise
    from types import SimpleNamespace

    import numpy as np

    # Read the outer five strips by connectivity. Do not select the closest
    # cheek in space: at the lobe the nearest sheet is often the reverse.
    across = {}
    for cell in np.asarray(cells)[:, ::side].tolist():
        a, b, c, d = cell
        for _ in range(4):
            across[a, b] = d, c
            a, b, c, d = b, c, d, a

    root = ids[cage.line]
    edge = root.tolist()
    for _ in range(6):
        a, b = edge[:2]
        edge.insert(0, across[a, across[a, b][0]][0])
    rows = [edge]
    for _ in range(5):
        pairs = [across[e] for e in pairwise(rows[-1])]
        if any(u[1] != v[0] for u, v in pairwise(pairs)):
            raise ValueError("Broken lateral cheek course")
        rows.append([u for u, _ in pairs] + [pairs[-1][1]])
    grid = np.array(rows).T
    bank = grid[2:]
    if len(np.unique(grid)) != grid.size:
        raise ValueError("Repeated cheek station")

    mirror = np.array([side, 1, 1])
    face = np.union1d(skin, sole)
    scale = np.ptp(before[face, 2]) * 1000 / 233.47819
    origin = cage.pos[cage.line[-1]] - scale * np.array([27, 1, 58.4])
    initial = (before * mirror * 1000 - origin) / scale
    p = initial.copy()

    # Height, outward reach and derivative in a shared millimetre chart.
    # A rail may cross several rows before reaching the anterior weld.
    knots = np.array(
        [
            [-26.6, -4.75, 0.85518],
            [-22, -1.34, 0.6429],
            [-18, 0.99, 0.5338],
            [-13, 3.47, 0.46664],
            [-5, 6.99, 0.42019],
            [5, 11.02, 0.38484],
            [15, 14.68, 0.34744],
            [30, 19.5, 0.29655],
            [45, 23.675, 0.26535],
            [58.4, 27, 0.22064],
        ]
    )

    def reach(z):
        i = np.searchsorted(knots[:, 0], z, side="right").clip(1, len(knots) - 1)
        a, x, dx = np.moveaxis(knots[i - 1], -1, 0)
        b, y, dy = np.moveaxis(knots[i], -1, 0)
        span = b - a
        t = (z - a) / span
        return (
            x
            + (y - x) * t * t * (3 - 2 * t)
            + t * (1 - t) * span * ((1 - t) * dx - t * dy)
        )

    def smooth(t):
        t = np.clip(t, 0, 1)
        return t * t * (3 - 2 * t)

    # Spread the temple turn into the forehead; at the fringe the surface
    # has much less clearance than at the open edge of the head.
    directed = {
        (i, j) for a, b, c in skin.tolist() for i, j in ((a, b), (b, c), (c, a))
    }
    border = np.unique([e for e in directed if e[::-1] not in directed])
    arc = border[(p[border, 0] > -14) & (p[border, 2] >= 58)]
    arc = arc[np.argsort(p[arc, 2])]
    if len(arc) != 22 or arc[0] != root[-1]:
        raise ValueError("Missing temple continuation")
    x0, y0, z0 = p[arc].T
    outer = np.array(
        [
            29.2183,
            30.2719,
            31.0128,
            31.4468,
            31.6128,
            31.6216,
            31.5585,
            31.4359,
            31.1891,
            30.7029,
            29.8515,
            28.3771,
            25.4465,
            20.6832,
            15.7929,
            11.0643,
            6.1328,
            1.1647,
            -3.917,
        ]
    )
    hull = np.r_[0, outer - x0[1:-2], 0, 0]
    region = np.unique(skin)
    head = region[
        (p[region, 2] > 58.45) & (p[region, 2] < 162.12) & (p[region, 0] > -11)
    ]
    x, y, z = p[head].T
    depth = np.maximum(0, np.interp(z, z0, y0) - y)
    decay = np.exp(-depth / (10 + 0.55 * np.maximum(z - 106, 0)))
    inner = (0.46 + 0.54 * decay) * smooth((y + 64) / 29) * smooth((x + 10) / 26)
    inner *= 1 - 0.79 * np.exp(-(((z - 102) / 11) ** 2)) * (1 - np.exp(-depth / 4.5))
    high = (0.62 + 0.38 * decay) * smooth((x + 11) / 6) * smooth((y + 60.5) / 10)
    lift = np.where(z > 147, high, inner) * smooth((164 - z) / 4)
    p[head, 0] += lift * np.interp(z, z0, hull)

    # The first stations run *inside* the silhouette. This leaves space
    # for the lobe in three-quarter views without flattening the jaw in front.
    joint = (cage.pos[cage.line] - origin) / scale
    joint[:11] = [
        [6.1459, -7.0129, -1.36],
        [9.343, -9.0509, 2.4572],
        [10.5239, -9.3188, 4.4441],
        [12.1662, -8.6759, 8.0236],
        [13.2351, -7.2876, 10.9289],
        [14.042, -6.4962, 13.1812],
        [14.8606, -5.9188, 15.5213],
        [15.7289, -5.3193, 18.0681],
        [16.6952, -4.5711, 20.9849],
        [17.8175, -3.55, 24.49],
        [19.2707, -2.99, 29.23],
    ]
    joint[11:14, 1] = [-2.63, -2.12, -1.55]
    joint[13:17, 1:] += [
        [-0.039, 0.008],
        [0.222, -0.055],
        [-0.001, -0.041],
        [0.312, 0.625],
    ]
    joint[3:-1, 0] = reach(joint[3:-1, 2])
    joint[-1] = [27.0, 1.0, 58.4]
    p[root] = joint
    p[bank[:4, 0]] = [
        [-7.4643, -3.64, -13.2484],
        [-4.7961, -1.8873, -10.0758],
        [-2.3292, -0.2173, -6.9678],
        [2.4937, -4.4058, -4.1287],
    ]
    p[bank[:12, 1], 1:] = [
        [-14.5964, -16.5405],
        [-14.8143, -12.406],
        [-14.9356, -8.6814],
        [-14.7308, -5.8275],
        [-14.1562, -2.8339],
        [-13.3773, 1.2451],
        [-12.6841, 3.9452],
        [-12.7398, 7.2566],
        [-13.0436, 9.9329],
        [-13.2826, 12.2674],
        [-13.4195, 14.6905],
        [-13.4387, 17.4424],
    ]
    p[bank[12:16, 1], 1] = [-13.33, -13.11, -12.84, -12.45]

    # Recess from the same cubic. The zero entries are a continuous path
    # through the quads, not independent samples of a screen-space mask.
    inset = np.array(
        [
            [5.5205, 1.7427, 0.2824, 0.067, 0],
            [3.8393, 1.5362, 0.03, 0, 0],
            [2.54, 0.9557, 0.0302, 0, 0.1034],
            [1.6429, 0.4125, 0.03, 0, 0.4968],
            [0.9081, 0, 0, 0, 0.9107],
            [0, 0, 0.0523, 0.3034, 1.3172],
            [0, 0.03, 0.217, 0.6141, 1.7058],
            [0, 0.1281, 0.4032, 0.9161, 2.0622],
            [0.0963, 0.2588, 0.6021, 1.2074, 2.4157],
            [0.184, 0.4028, 0.7973, 1.4746, 2.7612],
            [0.2679, 0.5424, 0.9741, 1.6904, 3.0307],
            [0.3572, 0.683, 1.1333, 1.8523, 3.2117],
            [0.4654, 0.8398, 1.2998, 1.9913, 3.2983],
            [0.5914, 1.0308, 1.5006, 2.1191, 3.2433],
            [0.7179, 1.2417, 1.7426, 2.309, 3.1932],
            [0.806, 1.4412, 2.0158, 2.6125, 3.3845],
            [0.9043, 1.6249, 2.3015, 2.9909, 3.7864],
            [0.9899, 1.8083, 2.59, 3.3894, 4.2548],
            [1.0868, 1.9926, 2.8613, 3.7559, 4.7031],
        ]
    )
    panel = bank[: len(inset), 1:]
    p[panel, 0] = reach(p[panel, 2]) - inset
    fringe = np.setdiff1d(region, bank)
    x, y, z = p[fringe].T
    free = (x > -20) & (y < -47) & (y > -64) & (z > -17) & (z < 52)
    fall = smooth((y + 64) / 16) * smooth((z + 17) / 19) * smooth((52 - z) / 25)
    p[fringe[free], 0] += 1.58 * fall[free]

    # Two short silhouette handoffs at the far end of this run. Keep the
    # centre, vertical positions and the crease across the sole intact.
    i, j, k = grid[:3, -1]
    near = skin[np.isin(skin, [j, k]).sum(1) == 2]
    (tip,) = np.setdiff1d(near, grid)
    p[tip, 0] = np.interp(p[tip, 2], p[[i, j], 2], p[[i, j], 0]) - 0.004
    feet = np.unique(sole)
    x, y, z = p[feet].T
    turn = feet[(x > -44) & (x < -36) & (z > -56) & (z < -51.5) & (y > -72) & (y < -62)]
    if len(turn) != 6:
        raise ValueError("Missing sole-to-jaw handoff")
    strips = turn[p[turn, 1].argsort()].reshape(2, 3)
    strips = np.take_along_axis(strips, p[strips, 2].argsort(1), axis=1)
    bend = strips[[0, 0, 1, 1], [0, 1, 1, 2]]
    x, _, z = p[bend].T
    t = (z[1:3] - z[0]) / (z[-1] - z[0])
    p[bend[1:3], 0] = x[0] + t * (x[-1] - x[0]) + 0.069 * t * (1 - t)
    if (
        np.max(abs(p[bend, 0] - initial[bend, 0])) > 0.13
        or abs(p[tip, 0] - initial[tip, 0]) > 0.03
    ):
        raise ValueError("Unexpected jaw contour displacement")

    weld, shell = sweep(cage, origin, scale, joint)
    # Only the generator's staging arrays have been touched. The switch
    # to the new triangle layout happens once, before making any keys.
    projected = np.flatnonzero((p != initial).any(1))
    before[projected] = ((p[projected] * scale + origin) * mirror / 1000).astype(
        np.float32
    )
    reachback = np.array(
        [
            [-0.1719, 1.6559, -2.6172],
            [1.732, 3.5162, 2.1398],
            [3.6167, 5.1564, 6.7415],
            [3.9983, -1.8581, -0.7518],
        ]
    )
    return SimpleNamespace(
        bank=bank,
        heel=ids[weld],
        shell=ids[shell],
        xyz=((origin + scale * reachback) * mirror / 1000).astype(np.float32),
        projected=projected,
    )
