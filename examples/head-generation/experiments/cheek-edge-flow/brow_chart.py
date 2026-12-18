"""Route the dense brow into the sparse forehead without a row of triangle tips."""


def brow_chart(panel, cells, faces, start):
    """Trace the old half-disk and interleave four 4:2 transitions above it."""
    from itertools import pairwise
    from types import SimpleNamespace

    import numpy as np

    base = panel["rim"][:18]
    rails = np.asarray(panel["rails"])
    if rails.shape != (9, 15) or len(set(base)) != 18:
        raise ValueError("Missing compact brow landing")
    # Use the original dense column labels throughout. The outer five
    # intervals and the upper rim of the forehead stay on the old chart.
    coarse = [0, *range(1, 18, 2)]
    prior = [dict(enumerate(base))]
    prior.extend(dict(zip(coarse, row[:10], strict=True)) for row in rails[:5])
    old = set(base).union(*(r.values() for r in prior[1:5]))
    drop = np.flatnonzero(np.isin(faces, list(old)).all(1))
    removed = np.flatnonzero(np.isin(cells, list(old)).all(1))
    tips = {frozenset(t) for t in panel["tips"][:8]}
    if (
        len(old) != 58
        or len(removed) != 36
        or len(drop) != 80
        or len(tips) != 8
        or not tips <= set(map(frozenset, faces[drop]))
    ):
        raise ValueError("Changed brow transition footprint")

    def below(row, other):
        # A strip stops if an opposing edge is missing or ambiguous.
        result = []
        for a, b in pairwise(row):
            choices = [
                list(q) for q in cells if a in q and b in q and other.isdisjoint(q)
            ]
            if len(choices) != 1:
                raise ValueError("Broken brow support")
            q = choices[0]
            i, j = q.index(a), q.index(b)
            if (i - j) % 2 == 0:
                raise ValueError("Brow support crossed a diagonal")
            first, last = q[(j + 2) % 4], q[(i + 2) % 4]
            if result and result[-1] != first:
                raise ValueError("Discontinuous brow support")
            if not result:
                result.append(first)
            result.append(last)
        return result

    upper = below(base[:9], set(rails[0]))
    lower = below(upper[:6], set(base))
    rows = [prior[0]]
    knots, woven, diamonds = [], [], []
    columns = list(range(18))
    # Offset the lateral pair in the opposite order to the medial pair.
    # A rhombus caps each reduction on its own level, not on a shared row.
    for level, center in enumerate((3, 7, 15, 11), 1):
        low, top = rows[-1], {}
        columns = [i for i in columns if abs(i - center) != 1]
        for j in columns:
            if j in prior[level]:
                top[j] = prior[level][j]
            else:
                top[j] = start + len(knots)
                knots.append([prior[level][j - 1], prior[level][j + 1]])
        for a, b in pairwise(columns):
            left = a + (a == center)
            right = b - (b == center)
            woven.append([low[left], low[right], top[b], top[a]])
        diamonds.append([low[center - 1], low[center], low[center + 1], top[center]])
        rows.append(top)
    added = np.arange(start, start + len(knots))
    grid = np.asarray(woven + diamonds)
    # Choose the better conditioned triangle pair in each ordered cell.
    # Keep the existing outer split where it meets the temple.
    cuts = grid.copy()
    alternate = np.r_[3, 5, 8:12, 13, 17:25, 26, 31:34, 35:38, 39:45, 46:52]
    cuts[alternate] = np.roll(cuts[alternate], -1, axis=1)
    cuts = cuts[:, [0, 1, 2, 0, 2, 3]].reshape(-1, 3)[:, :: panel["side"]]
    records = [list(row.values()) for row in rows] + [list(prior[5].values())]
    ids = list(base[1:10])
    for level, row in enumerate(records[1:], 1):
        ids.extend(row[1:-1] if level == 1 else row[1:])
    active = np.array(ids + upper[1:] + lower[1:])
    if len(set(active)) != 78 or len(added) != 12 or not set(added) <= set(active):
        raise ValueError("Unexpected brow handles")
    touch = np.isin(faces, active).any(1)
    static = touch.copy()
    static[drop] = False
    touch[drop] = True
    before = faces[touch]
    edges = {(a, b) for row in before for a, b in zip(row, np.roll(row, -1))}
    rim = {a for a, b in edges if (b, a) not in edges}
    if set(before.flat) - rim != set(active) - set(added):
        raise ValueError("Brow support left the static skin disk")
    return SimpleNamespace(
        active=active,
        added=added,
        grid=grid,
        rows=records,
        seeds=knots,
        drop=drop,
        removed=removed,
        before=before,
        rim=rim,
        fixed=np.flatnonzero(static),
        cuts=cuts,
    )


def brow_handles():
    """Tangential and vertical travel in mm, not absolute skin coordinates."""
    import numpy as np

    return np.array(
        [
            # Brow landing
            [0.1185604, -0.6845037],
            [0.1191737, -1.4371355],
            [-0.7426503, -2.6252383],
            [-1.5722759, -1.6717603],
            [-1.7088983, -1.1697442],
            [-2.2183068, -0.7750050],
            [-2.0390064, -0.9061752],
            [-0.8964938, -0.1321205],
            [-1.0533688, -0.0832931],
            # First stagger
            [0.2966825, -1.6859049],
            [-0.2534605, -3.8575636],
            [-2.0820837, -2.8491913],
            [-1.9216360, -3.1131886],
            [-2.3043126, -4.1700077],
            [-3.0163563, -2.2589303],
            [-2.1763107, -0.8752404],
            [-1.2283852, -0.1128559],
            [0.4358270, 0.2460677],
            [1.1183229, 0.1460700],
            [0.4694279, -0.3326436],
            [-0.0410092, -0.6005808],
            [-0.0430146, -0.8780050],
            [0.1973751, -0.4311790],
            # Second stagger
            [0.6470837, -0.9942560],
            [0.0231553, -2.0440725],
            [-1.6650842, -3.0969575],
            [-2.9123257, -4.2832931],
            [-2.6614577, -2.5534868],
            [-1.5363460, -1.7195737],
            [-0.1471621, -1.9057260],
            [0.8383475, -0.8194808],
            [0.9081283, -0.6936805],
            [1.1515600, -1.7745409],
            [-0.3658751, -3.3939897],
            [-1.0274789, -1.3403024],
            [0.1119880, 0.0311793],
            # Third stagger
            [0.6950501, -0.4672710],
            [0.2396815, -0.8989864],
            [-0.7506015, -1.3266114],
            [-1.5510437, -1.6895406],
            [-2.1080633, -1.9110795],
            [-0.3658450, -3.2785610],
            [-0.8326711, -5.3961207],
            [-0.9272664, -2.9699920],
            [0.8483815, -1.6501858],
            [-0.1197890, -1.7438171],
            [0.1380739, -0.5088868],
            # First uninterrupted rail
            [0.4608294, -0.1562534],
            [0.3370913, -0.3778594],
            [-0.0974495, -0.7638515],
            [-0.6796389, -1.4100579],
            [-1.2154099, -2.3519532],
            [-0.8410525, -3.5939132],
            [0.5178068, -2.7331860],
            [0.2877244, -1.5570846],
            [0.2942448, -0.5608668],
            # Runout
            [0.1312138, -0.0787996],
            [0.1204269, -0.2368819],
            [-0.0038749, -0.4977059],
            [-0.2185392, -0.8536365],
            [-0.4088105, -1.2315923],
            [-0.2048584, -1.4788744],
            [0.3102418, -1.3582123],
            [0.4791889, -0.8233622],
            [0.4330082, -0.3333052],
            # Two short supports below the landing
            [-0.2207007, -0.0740817],
            [-0.6116309, -0.1360873],
            [-0.2762783, -0.2144850],
            [-0.0146739, -0.2023595],
            [-0.6451882, -0.1785383],
            [-1.1459252, -0.1468465],
            [-0.7819364, -0.1206776],
            [-0.3232928, -0.0709508],
            [-0.2039361, 0.0636985],
            [-0.4530270, 0.1414420],
            [-0.0952426, 0.1649708],
            [0.1699531, 0.0893833],
            [-0.1160032, 0.0295389],
        ]
    )
