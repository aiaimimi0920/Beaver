"""Join the descending temple columns to the jaw through the short ear-front fan."""


def preauricular_domain(triangles, cells, pieces, ear, temple, seam):
    """Anchor both windings at the lobe; the right and left fans differ inside."""
    from itertools import pairwise

    import numpy as np

    anchors = set(ear) | set(temple[19:22])
    raw = {
        i
        for piece in pieces
        if any(anchors.intersection(triangles[j]) for j in piece)
        for i in piece
    }
    nodes = {v for i in raw for v in triangles[i]}
    # A gap in one fan leaves an ear seam vertex belonging only to paired
    # faces. Recover just the three isolated cells, not adjacent half-cells.
    removed = [
        (k, row)
        for k, row in enumerate(cells)
        if set(row) <= nodes
        or (len(set(row) - nodes) == 1 and set(row) - nodes <= seam)
    ]
    if len(raw) != 55 or len(removed) != 3:
        raise ValueError("Unexpected ear-front fans")
    for _, row in removed:
        ids = {i for i, tri in enumerate(triangles) if set(tri) <= set(row)}
        if len(ids) != 2 or raw.intersection(ids):
            raise ValueError("Ear-front sector is not an isolated cell")
        raw.update(ids)
    source = np.asarray(sorted(raw))
    faces = np.asarray(triangles)[source]
    edges = {(a, b) for tri in faces for a, b in pairwise([*tri, tri[0]])}
    boundary = {e for e in edges if e[::-1] not in edges}
    if (ear[0], ear[1]) not in boundary:
        boundary = {e[::-1] for e in boundary}
    follow = dict(boundary)
    if len(follow) != 35 or len(boundary) != 35 or set(follow.values()) != set(follow):
        raise ValueError("Broken ear-front boundary")
    rim = [ear[0]]
    for _ in range(34):
        rim.append(follow[rim[-1]])
    inside = sorted(set(faces.flat) - set(rim))
    if (
        len(inside) != 14
        or len(set(rim)) != 35
        or rim[:6] != ear[:6]
        or rim[13:16] != temple[21:18:-1]
        or not set(rim[5:14]) <= seam
    ):
        raise ValueError("Missing lobe-to-temple seam")
    return source, removed, np.array(rim), np.array(inside)


def preauricular_grid():
    """Local ordering: 35 boundary points, then 8 cheek and 22 ear supports."""
    import numpy as np

    cells, tips = [], []

    def join(left, right, skip=None):
        # Stagger the unequal intervals instead of propagating a pole
        # through multiple bays. Each skipped beat is a real triangle.
        j = 0
        for i in range(len(left) - 1):
            if skip == i and len(left) > len(right):
                tips.append([left[i], right[j], left[i + 1]])
                continue
            if skip == i:
                tips.append([left[i], right[j], right[j + 1]])
                j += 1
            cells.append([left[i], right[j], right[j + 1], left[i + 1]])
            j += 1
        if j != len(right) - 1:
            raise ValueError("Unmatched ear-front intervals")

    low = [30, 35, 26, 25, 24, 23]
    middle = [31, 36, 37, 38, 22, 21]
    high = [32, 39, 40, 41, 42, 20]
    join([29, 28, 27], low[:3])
    join(low, middle[:-1], 3)
    join(middle, high)
    rail = list(range(43, 54))
    rear = list(range(54, 65))
    join([33, *high, 19, 18, 17, 16, 15], [34, *rail, 14], 9)
    cells.extend([[34, 0, rear[0], rail[0]], [rail[-1], rear[-1], 13, 14]])
    tips.extend([[0, 1, rear[0]], [rear[-1], 12, 13]])
    join(rail, rear)
    join(rear, list(range(1, 13)), 8)
    return np.array(cells), np.array(tips)


def preauricular_pressure(panel):
    """Fit both speech endpoints, including the hinges at the five terminations."""
    from types import SimpleNamespace

    import numpy as np

    def stations(turn, pitch):
        excess = np.maximum(turn - 0.095, 0)
        gap = np.maximum(turn - 0.17, 0)
        uneven = pitch - np.clip(pitch, -0.28, 0.28)
        cost = np.sum(
            50000 * turn**2
            + 8e5 * excess**2
            + 6e6 * gap**2
            + 19000 * pitch**2
            + 3e5 * uneven**2
        )
        return (
            cost,
            50000 * turn + 8e5 * excess + 6e6 * gap,
            19000 * pitch + 3e5 * uneven,
        )

    def corners(sine, length):
        price, force = panel.aspect(length, np.log(2.75), np.log(3.95), 12500, 1.15e6)
        skew = np.minimum(sine - 0.84, 0)
        low = np.minimum(sine - 0.72, 0)
        return (
            price + np.sum(88000 * skew**2 + 3e6 * low**2),
            88000 * skew + 3e6 * low,
            force,
        )

    def hinge(size):
        large = np.maximum(size - 0.118, 0)
        return 1.9 * np.sum(1.2e5 * size**2 + 3.8e6 * large**2), 1.9 * (
            1.2e5 * size + 3.8e6 * large
        )

    return SimpleNamespace(
        stations=stations,
        corners=corners,
        hinges=hinge,
        guide=None,
        scale=0.34,
        radius=4.5,
        drag=240,
        hold=360000,
        penalty=5e4,
        steps=420,
    )
