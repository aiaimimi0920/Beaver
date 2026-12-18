"""Join the ear-front and jaw strips during the existing vertex compaction."""


def bridge_chart(flank, ear, skin, cells, hard):
    """Trace the one 5-3-5-3 face shared by the two authored panels."""
    from itertools import pairwise

    import numpy as np

    side = ear["side"]
    post, wing, tip, foot = flank["cells"][-1]
    core = np.array([post, wing, tip, foot])
    source = skin[np.isin(skin, core).any(1)]
    lines = [(a, b) for row in source[:, ::-side] for a, b in pairwise([*row, row[0]])]
    boundary = set(lines) - {(b, a) for a, b in lines}
    follow = dict(boundary)
    if (
        len(lines) != 54
        or len(set(lines)) != len(lines)
        or len(follow) != len(boundary)
        or len(follow) != 12
        or set(follow) != set(follow.values())
        or ear["rim"][-4] not in follow
    ):
        raise ValueError("Broken ear-to-jaw disk")
    rim = [ear["rim"][-4]]
    for _ in range(11):
        rim.append(follow[rim[-1]])
    ids = np.r_[rim, core]
    if (
        len(set(ids)) != 16
        or set(source.flat) != set(ids)
        or hard.intersection(ids) != set(rim[5:9])
        or ear["rim"][-4:] != [*rim[:2], wing, tip]
        or flank["cells"][-3:-1] != [[*rim[8:11], post], [rim[8], post, foot, rim[7]]]
        or [int((cells == i).sum()) for i in core] != [5, 3, 5, 3]
    ):
        raise ValueError("Changed ear-to-jaw poles or crease")
    # Retain all other diagonals. In particular these three donor faces
    # and both sides of the short internal edge must really exist.
    donors = ids[[[8, 9, 12], [13, 14, 15], [2, 14, 13]]]
    expected = [*donors, [post, wing, foot], [post, foot, rim[7]], [foot, tip, rim[6]]]
    if not set(map(frozenset, expected)) <= set(map(frozenset, source)):
        raise ValueError("Changed ear-to-jaw donors")
    return core, rim, source, donors


def bridge_split(flank, skin, cells, hard):
    """Change the hidden cut of just one long cell; the four rails stay put."""
    import numpy as np

    a, d, stop = flank["nodes"][3:6]
    (cell,) = [row for row in cells if a in row and d in row and stop not in row]
    q = np.roll(cell, -np.flatnonzero(cell == a)[0])
    if q[1] == d:
        q = q[[0, 3, 2, 1]]
    source = skin[np.isin(skin, q).all(1)]
    if (
        q[-1] != d
        or hard.intersection(q)
        or len(source) != 2
        or set(source[0]) & set(source[1]) != set(q[::2])
    ):
        raise ValueError("Changed jaw shoulder diagonal")
    return q, source, q[[[1, 2, 3], [3, 0, 1]]]


def bridge_join(points, skin, bands, cells, offsets, network, write, trace, split):
    """Collapse only the short diagonal between the two three-way poles."""
    import numpy as np

    hard = set(bands["hard"])
    old, pairs = network(cells, hard)
    panels = []
    for side in (-1, 1):
        (flank,) = [
            row for row in bands["flanks"] if points[row["nodes"][0], 0] * side > 0
        ]
        (ear,) = [r for r in bands["preauricular"] if r["side"] == side]
        core, rim, source, hits = trace(flank, ear, skin, cells, hard)
        shoulder, first, last = split(flank, skin, cells, hard)
        inside = core[:3]
        if (
            set(offsets).intersection(np.r_[core, rim, shoulder])
            or set(shoulder).intersection(source.flat)
            or not (points[np.r_[core, rim, shoulder], 0] * side > 0).all()
        ):
            raise ValueError("Jaw bridge left the lower cheek")

        def collapse(rows, core=core):
            out = rows.copy()
            out[out == core[3]] = core[1]
            return out[(out == core[1]).sum(1) < 2]

        target = collapse(source)
        cells = collapse(cells)
        if len(target) != 16:
            raise ValueError("Broken jaw contraction")
        # Lift the sampled piecewise-linear surface slightly to compensate
        # for the chord replacing the two old sides. UVs, shading and speech
        # come from the same three points on the unmodified skin.
        w = np.array([[0.038, 0, 0.962], [0.709, 0.038, 0.253], [0.061, 0.917, 0.022]])
        pos = np.einsum("ni,nij->nj", w, points[hits])
        pos[:, 0] += side * np.array([0.130, 0.149, 0.149])
        test = points.copy()
        test[inside] = pos
        delta = np.diff(test[target, 1:], axis=1)
        if (
            np.linalg.norm(pos - points[inside], axis=1).max() > 1.4
            or not (np.linalg.det(delta) * side > 0).all()
        ):
            raise ValueError("Unstable jaw bridge projection")
        write(source, target, inside, rim, pos, hits, w)
        write(first, last, np.empty(0, int), shoulder, np.empty((0, 3)), None, None)
        panels.append(
            {
                "side": side,
                "source_inside": core.tolist(),
                "rim": rim,
                "inside": inside.tolist(),
                "split": shoulder.tolist(),
            }
        )
    paths, coupled = network(cells, hard)
    fresh = set(paths) - set(old)
    centers = [i for row in panels for i in row["inside"]]
    if (
        len(paths) != len(old) + 12
        or len(coupled) != len(pairs) + 12
        or len(fresh) != 12
        or any(sum(j == v for _, j, _ in fresh) != 2 for v in centers)
    ):
        raise ValueError("Missing through-stations at the jaw bridge")
    return cells, panels
