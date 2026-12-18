"""Reconstruct continuous shading from the fitted ear-panel gradients."""


def panel_gradient(points, faces, source, free, *, scale=1, reference=None):
    """Match normal derivatives across hinges unfolded into their own tangent plane."""
    from collections import defaultdict

    import numpy as np

    adjacency = defaultdict(list)
    for i, j, k in faces:
        for a, b, c in ((i, j, k), (j, k, i), (k, i, j)):
            adjacency[tuple(sorted((a, b)))].append(c)

    def jump(p, a, b, pair):
        row = {}
        ab = p[b] - p[a]
        length = ab @ ab
        for c in pair:
            ac = p[c] - p[a]
            t = (ab @ ac) / length
            height = np.linalg.norm(ac - t * ab)
            row[c] = 1 / height
            row[a] = row.get(a, 0) - (1 - t) / height
            row[b] = row.get(b, 0) - t / height
        return row

    rows, support = [], []
    for (a, b), pair in adjacency.items():
        if len(pair) != 2 or not free.intersection((a, b, *pair)):
            continue
        row = jump(points, a, b, pair)
        rows.append(row)
        # Local retension must not change the smoothing length of a whole
        # chart. Freeze the ruler only; all derivatives use the fitted skin.
        ruler = row if reference is None else jump(reference, a, b, pair)
        support.append(1 / max(abs(v) for v in ruler.values()))
    ids = sorted(free) + sorted({i for r in rows for i in r} - free)
    n = len(free)
    mat = np.array([[r.get(i, 0) for i in ids] for r in rows])
    # One physical sample interval converts a derivative jump back into a
    # normal difference, balancing it against the original geometric normals.
    mat *= np.median(support) * scale
    base = np.array([source[i] for i in ids])
    a = mat[:, :n]
    result = base[:n] - np.linalg.solve(a.T @ a + np.eye(n), a.T @ (mat @ base))
    result /= np.linalg.norm(result, axis=1)[:, None]
    return dict(zip(ids[:n], result, strict=True))


def shade_ear_panel(mesh, regions, corners, panels, anchors):
    import numpy as np
    from mathutils import Vector

    free = {i for panel in panels for i in panel["free"] + panel["rim"]} - anchors
    if len(free) != 26:
        raise ValueError("Unexpected ear-panel anchor count")
    source = {}
    faces = []
    points = np.array([tuple(v.co) for v in mesh.vertices]) * 1000
    selected = []
    for f in mesh.polygons:
        if regions.data[f.index].value != 1:
            if free.intersection(f.vertices):
                raise ValueError("Panel spans more than one normal region")
            continue
        faces.append(tuple(f.vertices))
        for loop in f.loop_indices:
            i = mesh.loops[loop].vertex_index
            normal = corners[loop]
            prev = source.setdefault(i, tuple(normal))
            if i in free:
                if prev != tuple(normal):
                    raise ValueError("Panel touches a split normal")
                selected.append((i, loop))
    result = panel_gradient(points, faces, source, free)
    angles = np.degrees(
        np.arccos(np.clip([source[i] @ v for i, v in result.items()], -1, 1))
    )
    if not np.max(angles) < 10:
        raise ValueError("Excessive panel normal correction")
    for i, loop in selected:
        corners[loop] = Vector(result[i])
    return {"stations": len(result), "max_degrees": float(max(angles))}
