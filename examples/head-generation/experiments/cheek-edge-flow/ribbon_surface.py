"""Fit independent surface charts together before any morph or split normal is built."""


def ribbon_surface(points, faces, tags, plans, grid, size, tools):
    import numpy as np

    field, seed, sample, radial, lateral, fair, network, descent = tools
    source = points.copy()
    skin = np.isin(tags, [1, 2])
    brow = np.unique(faces[np.isin(tags, [29, 46])])
    above = np.unique(faces[skin])
    above = above[points[above, 2] > 1618]
    moved = np.r_[above, brow]
    source[moved] = field(source[moved])
    above = above[(points[above] != source[above]).any(1)]
    if np.isin(faces[~skin], above).any() or len(brow) != 96:
        raise ValueError("Unexpected brow or ear support")
    initial = np.zeros((size, 3))
    initial[: len(points)] = source
    # Give the turn two existing stations of runout on both banks. A
    # fixed first neighbour would merely move the kink outside the patch.
    paths, _ = network(grid.tolist())
    follow = {(a, b): c for l, b, r in paths for a, c in ((l, r), (r, l))}

    def runout(row, end):
        extra = []
        for i, j in zip(row, end, strict=True):
            for _ in range(2):
                if (i, j) not in follow:
                    raise ValueError("Missing opposite edge at jaw runout")
                i, j = j, follow[i, j]
                extra.append(j)
        return extra

    free = []
    for plan in plans:
        plan.original = faces[plan.slots]
        if len(plan.ids):
            initial[plan.ids] = seed(source, plan, radial, lateral)
        free.extend(plan.ids)
        if plan.name == "forehead":
            free.extend(plan.bottom[1:-1])
        elif plan.name == "flank":
            free.extend(plan.front[:-1])
            free.extend(plan.foot[1:-1])
        elif plan.name == "orbit":
            free.extend(plan.orbit + plan.landing)
        elif plan.name == "mandible":
            free.extend(plan.top[7:-1])
            free.extend(plan.chin[2:])
            free.extend(plan.sole[1:-1])
            rows = plan.rows
            lower = runout(rows[-2][5:9], rows[-1][5:9])
            free.extend(lower)
            free.extend(runout(rows[1][7:-1], rows[0][7:-1]))
            plan.hem = lower + plan.sole[1:-1] + plan.chin[3:]
    free = np.unique(free)
    fixed = np.setdiff1d(above, free)
    original = np.flatnonzero(skin)
    tri = faces[original]
    a, b, c = np.moveaxis(source[tri], 1, 0)
    normals = np.cross(b - a, c - a)
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)

    def project(xyz):
        hit, w = sample(source, tri, xyz)
        return np.einsum("ni,nij->nj", w, source[tri[hit]]), normals[hit]

    result, cost = fair(initial, grid, plans, free, project, network, descent)
    chosen, w = sample(source, tri, result[free])
    hits = original[chosen]
    return result, free, fixed, brow, hits, w, cost
