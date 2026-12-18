"""Join the two staggered cheek columns to the lip ribbons, without a new vertex."""


def course_chart(ribbon, transition, follow, hard):
    """Trace the two sides from their own authored charts, not reflected positions."""
    import numpy as np

    r, s = (np.asarray(ribbon[name]) for name in ("rim", "inside"))
    a = np.asarray(transition["core"])
    if r.shape != (34,) or s.shape != (60,) or a.shape != (5, 6):
        raise ValueError("Unexpected mouth or transition chart")
    # Read from the outer corner towards the jaw. Two former diagonally
    # staggered 3/5 pairs can be cancelled by exchanging just two edges.
    top, mid, foot = a[4, 5], a[3, 5], a[2, 5]
    low = a[1, 5]
    old = np.array(
        [
            [s[45], s[46], s[47], top],
            [mid, foot, low, s[44]],
            [s[45], top, mid, s[44]],
        ]
    )
    new = np.array(
        [
            [top, mid, s[46], s[47]],
            [mid, foot, s[45], s[46]],
            [foot, low, s[44], s[45]],
        ]
    )
    inside = np.r_[a[2:, 5], s[44:47]]
    rim = np.r_[r[19], s[58], s[48:46:-1], s[35:30:-1], s[43], a[:2, 5], a[1:, 4]]
    if len(set(np.r_[rim, inside])) != 22 or set(old.flat) != set(new.flat):
        raise ValueError("Broken cheek core")

    def extend(i, j, count):
        row = [i, j]
        for _ in range(count):
            row.append(follow(*row[-2:]))
        return row

    # Whole touching rows above the corner and four transverse strips.
    # Do not continue inward into the seam or downward onto the chin entry.
    upper = np.array(
        [extend(i, j, 5) for i, j in ((r[15], r[16]), (s[49], s[59]), (s[48], s[58]))]
    )
    shelf = [extend(j, i, 4)[2:] for i, j in upper[:2, -4:].T]
    wing = extend(s[49], r[15], 2)
    high = extend(s[59], r[16], 2)
    support = np.r_[
        a.ravel()[1:],
        r[13:26],
        s[25],
        s[31:38],
        s[41:50],
        s[52:],
        upper.ravel(),
        np.ravel(shelf),
        wing,
        high,
        follow(r[18], r[17]),
        follow(shelf[1][1], shelf[0][1]),
        extend(wing[-1], high[-1], 2)[2:],
        extend(s[37], r[14], 2)[2:],
        follow(s[54], r[23]),
    ]
    # Keep first occurrence order so opposite handles pair by construction.
    _, first = np.unique(support, return_index=True)
    free = support[np.sort(first)]
    if len(free) != 100 or hard.intersection(free) or not set(inside) <= set(free):
        raise ValueError("Incomplete or protected cheek support")
    return old, new, inside, rim, free


def course_topology(cells, skin, old, new, inside, paths, hard, network):
    """Verify the 13-cell disk and the eight new stations against the actual cage."""
    import numpy as np

    index = {frozenset(q): i for i, q in enumerate(cells)}
    slots = [index[frozenset(q)] for q in old]
    touched = np.isin(cells, inside).any(1)
    if len(index) != len(cells) or touched.sum() != 13:
        raise ValueError("Invalid cheek disk")
    degree = np.bincount(cells.ravel())[inside]
    if sorted(degree) != [3, 3, 4, 4, 5, 5]:
        raise ValueError("Missing cheek pole pairs")
    after = cells.copy()
    after[slots] = new
    through = np.asarray(network(after, hard)[0])
    if (
        len(through) != len(paths) + 8
        or not (np.bincount(through[:, 1])[inside] == 2).all()
    ):
        raise ValueError("Cheek did not restore the four-way crossings")
    # Choose the split fixed across the two states: run the middle and
    # lower diagonals away from the narrow lower-lip corner.
    rows = new.copy()
    rows[1:] = np.roll(rows[1:], -1, 1)
    target = rows[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
    mask = np.stack([np.isin(skin, quad).all(1) for quad in old])
    if not (mask.sum(1) == 2).all() or mask.any(0).sum() != 6:
        raise ValueError("Cheek split disagrees with source triangles")
    before = skin[mask.any(0)]

    def border(faces):
        edges = {(i, j) for row in faces for i, j in zip(row, np.roll(row, -1))}
        return edges - {(j, i) for i, j in edges}

    if border(before) != border(target):
        target = target[:, ::-1]
    if len(border(target)) != 8 or border(before) != border(target):
        raise ValueError("Changed cheek perimeter")
    return after, through, before, target, np.vstack((skin[~mask.any(0)], target))


def course_stencil(poses, free, inside, rim, before, after, links):
    """Keep ring hinges, including the stationary triangle across each outer edge."""
    import numpy as np

    def touches(rows, ids):
        return np.isin(rows, ids).reshape(len(rows), -1).any(1)

    def sector(mesh):
        skin, cells, paths = mesh
        faces = skin[touches(skin, free)]
        near = skin[touches(skin, np.unique(faces))]
        pairs = near[links(near, set()).T]
        return (
            paths[touches(paths, free)],
            cells[touches(cells, free)],
            faces,
            pairs[touches(pairs, free)],
        )

    original, trial = map(sector, (before, after))

    def identity(group, row):
        if group == 0:
            return tuple(row)
        if group == 3:
            return frozenset(map(frozenset, row))
        return frozenset(row)

    replaced = []
    for group, (old, new) in enumerate(zip(original, trial, strict=True)):
        keys = {identity(group, row) for row in old}
        replaced.append(np.array([identity(group, row) not in keys for row in new]))
    core = [touches(row, inside) for row in trial]
    if [m.sum() for m in core[:2]] != [24, 13] or replaced[0].sum() != 10:
        raise ValueError("Broken crossing at cheek interface")
    ids = np.unique(np.concatenate([g.ravel() for g in trial]))
    local = [
        np.searchsorted(ids, row) for row in (free, *trial, original[2], inside, rim)
    ]
    return (*(field[ids] for field in poses), *local, replaced, core)
