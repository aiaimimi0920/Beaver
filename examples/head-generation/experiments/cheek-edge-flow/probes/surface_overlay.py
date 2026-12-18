"""Bound geometric drift by overlaying two moving triangulations in one chart."""

import numpy as np


def directed_rim(faces):
    """One oriented disk, not a collection of loops or overlapping faces."""
    segments = np.vstack([faces[:, [i - 1, i]] for i in range(3)])
    oriented = set(map(tuple, segments))
    assert len(oriented) == len(segments) and (segments[:, 0] != segments[:, 1]).all()
    ring = oriented - {(b, a) for a, b in oriented}
    nxt = dict(ring)
    assert ring and len(nxt) == len(ring) and set(nxt.values()) == set(nxt)
    v = first = min(nxt)
    for _ in range(len(ring)):
        assert v in nxt
        v = nxt.pop(v)
    assert not nxt and v == first
    return ring


def edges(faces):
    rim = directed_rim(faces)
    line = np.unique(
        np.sort(np.vstack([faces[:, [i - 1, i]] for i in range(3)]), axis=1), axis=0
    )
    assert len(np.unique(faces)) - len(line) + len(faces) == 1
    return line, np.array(sorted(rim))


def det(x, y):
    return x[..., 0] * y[..., 1] - x[..., 1] * y[..., 0]


def crossings(p, q):
    """Intersections of two edge networks. Collinear overlaps end on vertices."""
    a, b = np.moveaxis(p, 1, 0)
    c, d = np.moveaxis(q, 1, 0)
    both = (np.minimum(a, b)[:, None] <= np.maximum(c, d)) & (
        np.maximum(a, b)[:, None] >= np.minimum(c, d)
    )
    i, j = np.where(both.all(2))
    u, v, h = b[i] - a[i], d[j] - c[j], c[j] - a[i]
    area = det(u, v)
    nonzero = area != 0.0
    r = det(h, v)[nonzero] / area[nonzero]
    s = det(h, u)[nonzero] / area[nonzero]
    keep = (r >= 0) & (r <= 1) & (s >= 0) & (s <= 1)
    return i[nonzero][keep], j[nonzero][keep], r[keep], s[keep]


def simple_ring(xy, rim):
    """Nonadjacent boundary segments must not cross or touch, including end-on."""
    p = xy[rim]
    a, b = np.moveaxis(p, 1, 0)
    u = b - a
    disjoint = ~(rim[:, None, :, None] == rim[None, :, None, :]).any((2, 3))
    i, j, _, _ = crossings(p, p)
    assert not disjoint[i, j].any()
    # Check collinear contact too. Distinct vertices on an opposite segment
    # invalidate the chart even if no transverse intersections were found.
    ids = np.unique(rim)
    v = xy[ids][None] - a[:, None]
    t = (u[:, None] * v).sum(-1) / (u * u).sum(-1, keepdims=True)
    inner = ~(rim[:, None, :] == ids[None, :, None]).any(-1)
    assert not (inner & (t >= 0) & (t <= 1) & (abs(det(u[:, None], v)) < 1e-9)).any()


def overlay_max(left, right, faces, lines, frame):
    """The depth difference is affine on every convex cell in the overlay."""
    co = np.stack([left, right])
    xy = co @ frame[:2].T
    # Keep a common origin even when the first local ID is an interior point.
    xy -= xy[0, 0].copy()
    depth = co @ frame[2]
    error = 0.0
    for k, source in enumerate(faces):
        tri = xy[k, source]
        samples = np.unique(faces[1 - k])
        basis = tri[:, 1:] - tri[:, :1]
        signed = np.linalg.det(basis)
        assert np.all(signed * np.sign(signed[0]) > 1.0e-8)
        uv = (xy[1 - k, samples] - tri[:, :1]) @ np.linalg.inv(basis)
        weights = np.concatenate((1 - uv.sum(2, keepdims=True), uv), axis=2)
        hit = weights.min(2).argmax(0)
        bary = weights[hit, np.arange(len(samples))]
        assert bary.min() > -1.0e-8
        z = np.einsum("ij,ij->i", bary, depth[k, source[hit]])
        error = max(error, float(abs(z - depth[1 - k, samples]).max()))

    a, b = lines
    i, j, r, s = crossings(xy[0, a], xy[1, b])

    def height(z, t):
        return z[:, 0] * (1 - t) + z[:, 1] * t

    if len(i):
        diff = height(depth[0, a[i]], r) - height(depth[1, b[j]], s)
        error = max(error, float(abs(diff).max()))
    return error


def drift_bound(a, b, triangles, side, steps=128, *, frontal=False):
    """Lift the fixed-pose bound to all speech weights by the triangle velocity."""
    assert steps > 0 and side in (-1, 1)
    if frontal:
        u, v = np.array([[side * 0.959, 0.284, 0], [0, 0, 1.0]])
    else:
        u, v = np.array([[0, 1.0, 0], [side, 0, 1.0]])
    ray = np.cross(u, v)
    frame = np.stack((u, v, ray / np.linalg.norm(ray)))
    (old, rim), (new, other) = map(edges, triangles)
    np.testing.assert_array_equal(rim, other)
    np.testing.assert_array_equal(a.points[rim], b.points[rim])
    np.testing.assert_array_equal(a.moves[:, rim], b.moves[:, rim])
    np.testing.assert_array_equal(np.unique(triangles[0]), np.unique(triangles[1]))
    ids = np.unique(triangles)
    assert all(not d.moves[1:, ids].any() for d in (a, b))
    start, finish = [d.points[ids] for d in (a, b)]
    va, vb = [d.moves[0, ids] for d in (a, b)]
    faces = [np.searchsorted(ids, f) for f in triangles]
    lines = [np.searchsorted(ids, f) for f in (old, new)]
    boundary = np.searchsorted(ids, rim)
    return track_bound(start, finish, va, vb, faces, lines, boundary, frame, steps)


def track_bound(start, finish, va, vb, faces, lines, boundary, frame, steps):
    """Bound the common-rim surfaces even if one disk has fewer interior vertices."""
    assert steps > 0
    np.testing.assert_array_equal(start[boundary], finish[boundary])
    np.testing.assert_array_equal(va[boundary], vb[boundary])
    errors = []
    for t in np.linspace(0.0, 1.0, steps + 1):
        x, y = start + t * va, finish + t * vb
        simple_ring(x @ frame[:2].T, boundary)
        errors.append(overlay_max(x, y, faces, lines, frame))
    # Translate both patches at the same speed; this does not change their
    # distance. Every point travels no faster than its fastest triangle vertex.
    center = (np.maximum(va, vb).max(0) + np.minimum(va, vb).min(0)) * 0.5
    speed = sum(np.linalg.norm(v - center, axis=1).max() for v in (va, vb))
    pad = float(speed / (2 * steps))
    return {
        "samples": len(errors),
        "neutral_mm": errors[0],
        "open_mm": errors[-1],
        "overlay_peak_mm": max(errors),
        "between_mm": pad,
        "continuous_upper_mm": max(errors) + pad + 1.0e-7,
    }
