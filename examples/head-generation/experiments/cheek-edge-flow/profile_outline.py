"""Front jaw contour extracted from the authored skin, in neutral and speech."""


def visible_triples(points, triangles, side):
    """Lower envelope in the front projection. Do not bridge occlusion changes."""
    import numpy as np

    x = side * points[:, 0]
    h = points[:, 2]
    near = triangles[
        (h[triangles].min(1) < h[triangles].min() + 41)
        & (x[triangles].max(1) > 0)
        & (x[triangles].min(1) < 53)
    ]
    edges = np.vstack((near[:, :2], near[:, 1:], near[:, ::2]))
    edges = np.unique(np.sort(edges, axis=1), axis=0)
    edges = edges[np.arange(len(edges))[:, None], np.argsort(x[edges], axis=1)]
    i, j = edges[(x[edges[:, 1]] - x[edges[:, 0]]) > 1.0e-6].T
    grid = np.arange(0.125, 52.7, 0.25)
    t = (grid[:, None] - x[i]) / (x[j] - x[i])
    z = np.where((t >= 0) & (t <= 1), h[i] + t * (h[j] - h[i]), np.inf)
    hit = z.argmin(1)
    if not np.isfinite(z.min(1)).all():
        raise ValueError("Gap in projected jaw")
    ordered = hit[np.r_[True, np.diff(hit) != 0]]
    left, right = i[ordered], j[ordered]
    contiguous = right[:-1] == left[1:]
    return np.stack((left[:-1], right[:-1], right[1:]), axis=1)[contiguous]


def outline_stencil(points, motion, triangles, cells, free, hard, flank, side):
    import numpy as np

    chain = []
    for j, t in enumerate(np.linspace(0, 1, 5)):
        contour = visible_triples(points + t * motion, triangles, side)
        if len(contour) < 12:
            raise ValueError("Incomplete jaw contour")
        chain.extend((j, *row) for row in contour)
    chain = np.array(chain).T
    # The five-valent junction has a complete quad fan only AFTER the
    # flank rebuild. Release this single interior node for the contour pass.
    junction = flank["nodes"][1]
    if (
        junction in hard
        or junction not in chain[2]
        or np.isin(cells, junction).any(1).sum() != 5
    ):
        raise ValueError("Missing supported jaw junction")
    region = np.unique(chain[1:])
    for _ in range(2):
        region = np.unique(cells[np.isin(cells, region).any(1)])
    active = np.intersect1d(region, np.append(free, junction))
    x, y, z = points[active].T
    active = active[(x * side > 0.1) & (x * side < 54) & (y < -40) & (z < 1556)]

    def updated_contour(active):
        # Refitting the shoulder can change which edge is actually visible.
        current = []
        for j, t in enumerate(np.linspace(0, 1, 5)):
            rows = visible_triples(points + t * motion, triangles, side)
            current.extend((j, *row) for row in rows[np.isin(rows, active).any(1)])
        now = np.array(current).T
        return lambda ids, p: contour_penalty(ids, p, now, side)

    return active, lambda ids, p: contour_penalty(ids, p, chain, side), updated_contour


def contour_penalty(nodes, samples, chain, side):
    """Differentiate the signed turn in XZ; keep the two crease halves independent."""
    import numpy as np

    pose = chain[0]
    if not np.isin(chain[1:], nodes).all():
        raise ValueError("Unsupported projected jaw station")
    i, j, k = np.searchsorted(nodes, chain[1:])
    reach = side * (samples[pose, k, 0] - samples[pose, i, 0]) / 2
    goal = np.clip(0.01 * reach, 0.015, 0.08)

    def phase(v):
        theta = np.arctan2(v[:, 2], side * v[:, 0])
        tangent = side * np.stack((-v[:, 2], np.zeros(len(v)), v[:, 0]), 1)
        return theta, tangent / (v[:, 2] ** 2 + v[:, 0] ** 2)[:, None]

    def evaluate(p, gradient):
        left, dl = phase(p[pose, j] - p[pose, i])
        right, dr = phase(p[pose, k] - p[pose, j])
        error = right - left - goal
        # A small bend is preferable to alternating convex/concave teeth.
        back = np.minimum(right - left - 0.004, 0)
        df = 60 * (error + 8 * back)[:, None]
        np.add.at(gradient, i, df * dl)
        np.add.at(gradient, j, -df * (dl + dr))
        np.add.at(gradient, k, df * dr)
        return 60 * (error @ error + 8 * (back @ back))

    return evaluate
