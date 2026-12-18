"""An annular sector around a sealed lip tip; no input vertex numbers."""


def mouth_chart(cells, hard, guide):
    """Trace six strips from the lip. The small inner fan is a guide surface."""
    import numpy as np

    fan = {tuple(q) for q in guide["cells"]}
    prior = [q for q in cells if tuple(q) not in fan]
    if len(cells) - len(prior) != 5:
        raise ValueError("Missing lip guide sectors")
    prior.extend(q for _, q in guide["removed"])
    tip, bottom, _, _, _, top = guide["nodes"][:6]
    adjacency = {}
    around = {}
    for q in prior:
        for i, a in enumerate(q):
            b = q[(i + 1) % 4]
            around.setdefault((a, b), []).append((q[i - 1], q[(i + 2) % 4]))
            around.setdefault((b, a), []).append((q[(i + 2) % 4], q[i - 1]))
            if a in hard and b in hard:
                adjacency.setdefault(a, set()).add(b)
                adjacency.setdefault(b, set()).add(a)

    def lip(start, count):
        line = [tip, start]
        for _ in range(count - 1):
            (other,) = adjacency[line[-1]] - {line[-2]}
            line.append(other)
        return line

    # The lower lip has the longer travel. Carry its spokes two stations
    # farther down the flank than the short upper-lip return.
    chart = [lip(bottom, 8)[::-1] + lip(top, 3)[1:]]
    for _ in range(6):
        outer = []
        for j, (a, b) in enumerate(zip(chart[-1], chart[-1][1:])):
            (pair,) = [
                t for t in around[a, b] if len(chart) == 1 or t[0] != chart[-2][j]
            ]
            if outer and outer[-1] != pair[0]:
                raise ValueError("Lip strip ended at an unexpected pole")
            if not outer:
                outer.append(pair[0])
            outer.append(pair[1])
        chart.append(outer)
    chart = np.asarray(chart)
    if len(set(chart.flat)) != 84 or not hard.isdisjoint(chart[1:].flat):
        raise ValueError("Crossed the lip seam")
    return chart


def mouth_grid(chart, spokes, added):
    """Open two extra directions at the tip, retire one on each wing."""
    import numpy as np

    inside = np.r_[chart[1:-1, 1:-1].ravel(), spokes, added]
    rim = np.r_[chart[0], chart[1:, -1], chart[-1, -2::-1], chart[-2:0:-1, 0]]
    if len(inside) != 60 or len(rim) != 34 or len(set(np.r_[inside, rim])) != 94:
        raise ValueError("Invalid oral ribbon dimensions")
    # 11, 15, 13, 13, 13, 11, 11 intervals; preserve all 34 perimeter edges.
    rows = [chart[0]]
    cells = []
    offset = 0
    for ring, (count, join) in enumerate(
        ((14, None), (12, 4), (12, None), (12, None), (10, 8), (0, None)), 1
    ):
        a = rows[-1]
        b = (
            np.r_[chart[ring, 0], inside[offset : offset + count], chart[ring, -1]]
            if count
            else chart[ring]
        )
        offset += count
        i = j = 0
        while i < len(a) - 1:
            if ring == 1 and i == 8:
                # Together with the two regular cells, four sectors meet
                # at the fixed commissure instead of two flattened ones.
                for _ in range(2):
                    cells.append([a[i], b[j + 2], b[j + 1], b[j]])
                    j += 2
            if join == i:
                cells.append([a[i], a[i + 1], a[i + 2], b[j]])
                i += 2
            else:
                cells.append([a[i], a[i + 1], b[j + 1], b[j]])
                i += 1
                j += 1
        if j != len(b) - 1:
            raise ValueError("Unmatched lip sector")
        rows.append(b)
    return rows, np.array(cells), inside, rim


def mouth_project(points, source, samples, side):
    """Barycentric transfer in a local oblique view, not across the lip slit."""
    import numpy as np

    screen = np.array([[side * 0.959, 0.284, 0], [0.0, 0.0, 1.0]])
    triangles = points[source] @ screen.T
    uv = samples @ screen.T
    e = (triangles[:, 1:] - triangles[:, :1]).swapaxes(-1, -2)
    dx = uv[:, None] - triangles[None, :, 0]
    w = np.einsum("tij,ntj->nti", np.linalg.inv(e), dx)
    weights = np.concatenate([1.0 - w.sum(2, keepdims=True), w], axis=2)
    w = np.clip(weights, 0.0, 1.0)
    w /= w.sum(2, keepdims=True)
    dist = np.linalg.norm(
        np.einsum("ntk,tkj->ntj", w, triangles) - uv[:, None], axis=-1
    )
    j = dist.argmin(1)
    return source[j], w[np.arange(len(j)), j], dist.min(1)


def mouth_seed(points, source, chart, rows, side):
    """Sample by arc length independently at the two motion endpoints."""
    import numpy as np

    result = []
    for row, indices in zip(chart[1:-1], rows[1:-1], strict=True):
        x = points[row]
        if len(indices) != len(row):
            arc = np.r_[0, np.cumsum(np.linalg.norm(np.diff(x, axis=0), axis=-1))]
            target = np.linspace(0, arc[-1], len(indices))
            x = np.stack([np.interp(target, arc, y) for y in x.T], 1)
        result.extend(x[1:-1])
    tri, w, _ = mouth_project(points, source, np.array(result), side)
    return np.einsum("nk,nkj->nj", w, points[tri])


def mouth_diagonals(endpoints, cells):
    """Choose one diagonal per quad, shared by the rest and speech poses."""
    import numpy as np

    def unit(v):
        return v / np.sqrt((v * v).sum(-1, keepdims=True) + 1.0e-16)

    def score(q):
        tri = q[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        cost = np.zeros(len(q))
        for p in endpoints:
            a, b, c = np.moveaxis(p[tri], 1, 0)
            n = unit(np.cross(b - a, c - a)).reshape(-1, 2, 3)
            d = unit(np.roll(p[tri], 1, axis=1) - p[tri])
            cross = np.cross(d, np.roll(d, 1, axis=1))
            sine = np.linalg.norm(cross, axis=-1).reshape(-1, 6).min(1)
            cost += 0.052 * np.maximum(0.51 - sine, 0) ** 2 + (
                (n[:, 0] - n[:, 1]) ** 2
            ).sum(1)
        return cost

    alternate = np.roll(cells, -1, axis=1)
    return score(alternate) < score(cells)
