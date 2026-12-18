"""Identify the welded ear by region incidence and weave a single oriented patch."""


def pinna_root(faces, regions, tag):
    import numpy as np

    if tag not in (47, 48):
        raise ValueError("Unknown pinna sector")
    ear = np.isin(regions, [tag, tag + 100, tag + 110])
    slots = np.flatnonzero(ear)
    body = np.unique(faces[slots])
    shared = np.intersect1d(body, faces[~ear])
    ring = set(shared.tolist())
    links = []
    for i in slots:
        a, b, c = faces[i].tolist()
        links.extend(
            (j, k) for j, k in ((a, b), (b, c), (c, a)) if j in ring and k in ring
        )
    if tag == 48:
        links = [(j, i) for i, j in links]
    following = dict(links)
    if len(ring) != 18 or len(following) != len(links) or len(links) != 17:
        raise ValueError("Ambiguous ear attachment")
    start = ring - set(following.values())
    if len(start) != 1:
        raise ValueError("Cyclic ear attachment")
    chain = [start.pop()]
    while chain[-1] in following:
        chain.append(following.pop(chain[-1]))
    if set(chain) != ring or following:
        raise ValueError("Disconnected ear attachment")
    return np.array(chain), np.setdiff1d(body, shared), slots


def pinna_weave(root, form):
    from types import SimpleNamespace

    import numpy as np

    sheet, bands, back = form(root)
    # From the two welded ends to the free edge: turn around the root
    # rather than making an interior fan or splitting the cheek boundary.
    core = np.arange(sheet.shape[0] * sheet.shape[1]).reshape(sheet.shape[:2])
    arc = np.r_[core[0], core[1:, -1], core[-1, -2::-1]]
    rim = np.vstack(
        (
            arc,
            np.arange(core.size, core.size + bands[1:, :, 0].size).reshape(
                bands.shape[0] - 1, -1
            ),
        )
    )
    line = np.r_[rim[3:0:-1, 0], core[:, 0], rim[1:4, -1]]
    pos = np.vstack((sheet.reshape(-1, 3), bands[1:].reshape(-1, 3)))
    rear = np.empty_like(core)
    rear.flat[arc] = rim[-1]
    block = rear[1:-1, :-1]
    block[:] = np.arange(len(pos), len(pos) + block.size).reshape(block.shape)
    pos = np.vstack((pos, back[1:-1, :-1].reshape(-1, 3)))
    if not np.allclose(pos[line], root, atol=1e-8, rtol=0):
        raise ValueError("Pinna chart displaced its seam")
    pos[line] = root

    def faces(grid):
        return np.stack(
            (grid[:-1, :-1], grid[:-1, 1:], grid[1:, 1:], grid[1:, :-1]), axis=-1
        ).reshape(-1, 4)

    quads = np.vstack((faces(core), faces(rim)[:, ::-1], faces(rear)[:, ::-1]))
    band = rim.shape[1] - 1
    front = len(faces(core)) + 3 * band
    zones = np.repeat(
        [0, 100, 110], [front - band, 2 * band, len(quads) - front - band]
    )
    return SimpleNamespace(
        pos=pos,
        core=core,
        rim=rim,
        rear=rear,
        line=line,
        quads=quads,
        zones=zones,
        front=front,
    )


def pinna_split(points, cells, *, rim=None):
    """Prefer well-shaped pairs, keeping a continuous return at the lobe."""
    import numpy as np

    pairs = np.array([[[0, 1, 2], [0, 2, 3]], [[1, 2, 3], [1, 3, 0]]])
    options = cells[:, pairs]
    a, b, c = np.moveaxis(points[options], 3, 0)
    n = np.cross(b - a, c - a)
    area = np.linalg.norm(n, axis=-1)
    d = np.sum((a - b) ** 2 + (b - c) ** 2 + (c - a) ** 2, axis=-1)
    if not np.all(np.isfinite(area) & (area > 1e-8)):
        raise ValueError("Collapsed ear triangle")
    alignment = (n[:, :, 0] * n[:, :, 1]).sum(-1) / np.prod(area, axis=2)
    quality = (area / d).min(axis=2) * (1 + alignment)
    choice = quality.argmax(1)
    if rim is not None:
        # On the settled chart the inner two diagonals run toward the
        # groove. The first two stations under the lobe run the other way:
        # the two banks then leave the same weld without a sawtooth fold.
        choice[np.isin(cells, rim[1:4, :2]).all(1)] = 0
        choice[np.isin(cells, rim[3:, :3]).all(1)] = 1
    return options[np.arange(len(cells)), choice].reshape(-1, 3)
