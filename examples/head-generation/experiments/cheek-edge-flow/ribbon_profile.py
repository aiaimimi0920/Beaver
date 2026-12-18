"""Shared brow/skin envelope and correspondence with the procedurally authored skin."""


def superciliary_field(points):
    """Radial tensor spline in assembly mm. Keep the centre lock and temples clear."""
    import numpy as np

    def basis(value, n):
        i = np.floor(value).astype(int)
        t = value - i
        weights = (
            np.stack(
                (
                    (1 - t) ** 3,
                    4 - 6 * t * t + 3 * t**3,
                    1 + 3 * t + 3 * t * t - 3 * t**3,
                    t**3,
                ),
                axis=1,
            )
            / 6
        )
        keys = np.clip(i[:, None] + [-1, 0, 1, 2], 0, n - 1)
        return weights, keys

    # Height knots every 10 mm; meridians every 10 degrees from the midline.
    # Take the low ridge back before restoring the missing shoulder above it.
    # The centre parting, side locks and open ear line limit different arcs.
    controls = np.array(
        [
            [-0.25, 0, 0, 0, 0, 0, 0, 0, 0],
            [0.04, -1.7, -2.0, -1.75, -0.7, 0.6, 0.4, 0, 0],
            [-0.2, -1.8, -2.2, -2.1, -1.37, 0.78, 0.8, 0.3, 0],
            [0.71, 0.9, 1.1, 0.85, 0.12, 1.15, 1.3, 0.7, 0],
            [1.73, 3.36, 3.4, 2.2, 0.63, 1.9, 2.4, 1.5, 0],
            [2.61, 4.76, 4.5, 4.15, 2.82, 3.5, 4.5, 2.7, 0],
            [2.24, 4.21, 5.4, 6.1, 4.66, 5.5, 6.6, 3.6, 0],
            [1.3, 3.55, 6.0, 7.7, 5.22, 7.2, 8.0, 4.0, 0],
            [1.46, 3.9, 7.1, 9.3, 5.4, 7.5, 8.5, 4.5, 0],
            [2.21, 4.6, 8.1, 9.9, 4.95, 6.2, 7.3, 4.5, 0],
            [2.71, 5.0, 7.5, 9.1, 3.75, 3.7, 5.0, 3, 0],
            [3.28, 4.1, 4.2, 5.2, 3.0, 2.1, 3.0, 2, 0],
            [1.72, 0.6, 0.6, 2.4, 1.8, 1.2, 0.8, 0, 0],
        ]
    )
    x, y, z = points.T
    theta = np.arctan2(x, 10 - y)
    u, col = basis(abs(np.degrees(theta)) / 10, controls.shape[1])
    v, row = basis((z - 1640) / 10, len(controls))
    field = np.einsum("ni,nij,nj->n", v, controls[row[:, :, None], col[:, None, :]], u)
    # Start progressively earlier between the eyes. Starting at the same
    # height everywhere introduces a second ledge in a grazing side view.
    glabella = np.clip((23 - abs(x)) / 14, 0, 1)
    glabella = glabella**2 * (3 - 2 * glabella)
    onset = np.clip((z - 1642 + 24 * glabella) / (13 + 18 * glabella), 0, 1)
    # Narrow the glabellar relief at brow height. Fade it out over the last
    # 10 mm so the open crown keeps its convex arch across the centreline.
    cap = np.clip((z - 1749) / 10, 0, 1)
    radius = 8.5 - 1.6 * np.exp(-(((z - 1673) / 22) ** 2))
    field -= (2.1 - 1.72 * cap**2 * (3 - 2 * cap)) * np.exp(-abs(x) / radius)
    field *= onset**2 * (3 - 2 * onset)
    stop = np.clip((82 - abs(np.degrees(theta))) / 10, 0, 1)
    field *= stop**2 * (3 - 2 * stop)
    return points + np.column_stack(
        (field * np.sin(theta), -field * np.cos(theta), np.zeros(len(x)))
    )


def ribbon_seed(points, plan, radial, lateral):
    """Initialize a disk on the source, preserving the original four boundary rails."""
    from collections import defaultdict
    from itertools import pairwise

    import numpy as np

    neighbors = defaultdict(set)
    for row in plan.cells.tolist() + plan.tips.tolist():
        for i, j in pairwise(row + row[:1]):
            neighbors[i].add(j)
            neighbors[j].add(i)
    order = np.r_[plan.ids, plan.rim]
    rank = {i: j for j, i in enumerate(order)}
    n = len(plan.ids)
    a = np.eye(n, len(order))
    for k, i in enumerate(plan.ids):
        a[k, [rank[j] for j in neighbors[i]]] = -1 / len(neighbors[i])
    chart = points.copy()
    if plan.name == "mandible":
        # YZ alone becomes nearly singular as the jaw curls under the chin.
        chart[:, 2] += 0.85 * abs(points[:, 0])
    rows = np.linalg.solve(a[:, :n], -a[:, n:] @ chart[plan.rim])
    project = radial if plan.name == "forehead" else lateral
    hit, w = project(chart, plan.original, rows)
    return np.einsum("ni,nij->nj", w, points[hit])


def ribbon_sample(points, triangles, samples):
    """Closest point with simplex weights, including stations exactly on a cut edge."""
    import numpy as np

    p = points[triangles]
    a = p[:, 0]
    b, c = (p[:, 1:] - a[:, None]).transpose(1, 0, 2)
    normal = np.cross(b, c)
    dual = np.stack((np.cross(c, normal), np.cross(normal, b)), axis=1)
    dual /= (normal * normal).sum(1)[:, None, None]
    center = p.mean(1)
    radius = np.linalg.norm(p - center[:, None], axis=-1).max(1)
    hits, values = [], []
    for group in np.array_split(samples, max(1, (len(samples) + 47) // 48)):
        # Bound the neighbourhood by a real upper bound (the nearest centroid)
        # and a lower bound (the bounding sphere of every triangle).
        dist = np.linalg.norm(group[:, None] - center, axis=2)
        i, j = np.nonzero(dist <= dist.min(1, keepdims=True) + radius + 1e-8)
        d = group[i] - a[j]
        uv = np.einsum("nji,ni->nj", dual[j], d)
        w = np.column_stack((1 - uv.sum(1), uv))
        out = w.min(1) < 0
        if out.any():
            v = p[j[out]]
            e = np.roll(v, -1, 1) - v
            delta = group[i[out], None] - v
            t = np.clip((e * delta).sum(2) / (e * e).sum(2), 0, 1)
            k = np.linalg.norm(delta - t[:, :, None] * e, axis=2).argmin(1)
            s = t[np.arange(len(k)), k, None]
            w[out] = np.eye(3)[k] * (1 - s) + np.eye(3)[(k + 1) % 3] * s
        ds = np.linalg.norm(np.einsum("ni,nij->nj", w, p[j]) - group[i], axis=1)
        order = np.lexsort((ds, i))
        take = order[np.r_[True, np.diff(i[order]) > 0]]
        hits.extend(j[take])
        values.extend(w[take])
    return np.array(hits), np.asarray(values)
