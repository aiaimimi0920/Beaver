"""Preserve the guide's projected-area margin throughout MouthOpen."""


def _section_pose_data(faces, delta):
    import numpy as np

    vertices = sorted({v for f in faces for v in f}, key=lambda v: v.index)
    index = {v: i for i, v in enumerate(vertices)}
    tri = np.array([[index[v] for v in f] for f in faces])
    p = np.array([tuple(v.co) for v in vertices])
    d = np.array([tuple(v[delta]) for v in vertices])
    return tri, p, d


def _section_area(tri, p, d):
    import numpy as np

    a, b, c = np.moveaxis(p[tri], 1, 0)
    x, y, z = np.moveaxis(d[tri], 1, 0)
    u, v, e, f = b - a, c - a, y - x, z - x
    n = np.cross(u, v)
    scale = np.sum(n * n, axis=1)
    if np.min(scale) <= 1e-24:
        raise ValueError("Degenerate section triangle")
    n /= scale[:, None]
    linear = np.sum(n * (np.cross(e, v) + np.cross(u, f)), axis=1)
    quad = np.sum(n * np.cross(e, f), axis=1)
    t = np.where(linear + quad < 0.0, 1.0, 0.0)
    inside = (quad > 0) & (linear < 0) & (-linear < 2 * quad)
    t[inside] = -linear[inside] / (2 * quad[inside])
    return 1 + t * (linear + t * quad)


def section_margin(src, delta):
    return float(_section_area(*_section_pose_data(src, delta)).min())
