"""Certify a positive gap from a skin patch to other parts during a linear blink."""

import numpy as np


def projection_gap(a, b):
    """Fixed separating directions for two triangles over a whole weight interval.

    Each vertex projection is affine in the *same* time variable. A direction
    separating every vertex pair at both ends is therefore valid throughout.
    Midpoint geometry only suggests axes: failure to find one is not contact.
    """
    x, y = a.mean(1), b.mean(1)
    u, v = (np.roll(t, -1, 1) - t for t in (x, y))

    def normal(edges):
        return np.cross(edges[:, 0], edges[:, 1])[:, None]

    def closest(first, second, edges):
        delta = second[:, :, None] - first[:, None]
        length = (edges**2).sum(-1)
        if not (length > 0).all():
            raise ValueError("Degenerate edge in clearance sweep")
        t = np.einsum("ijkl,ikl->ijk", delta, edges) / length[:, None]
        return (delta - t.clip(0, 1)[..., None] * edges[:, None]).reshape(-1, 9, 3)

    pairs = np.cross(u[:, :, None], v[:, None]).reshape(-1, 9, 3)
    axes = np.concatenate(
        (normal(u), normal(v), pairs, closest(x, y, u), closest(y, x, v)), 1
    )
    axes /= np.maximum(np.linalg.norm(axes, axis=2, keepdims=True), 1e-14)
    left, right = (np.einsum("imal,ikl->imka", p, axes) for p in (a, b))
    forward = (left.min(-1) - right.max(-1)).min(1)
    reverse = (right.min(-1) - left.max(-1)).min(1)
    return np.maximum(forward, reverse).max(1)


def certify(a, b, clearance, depth=10):
    """Bounds have shape (pair, endpoint, corner, XYZ). Subdivide only unresolved pairs."""
    if not clearance > 0 or a.shape != b.shape or a.shape[1:] != (2, 3, 3):
        raise ValueError("Invalid clearance inputs")
    count = 0

    def split(t):
        m = t.mean(1)
        return np.stack((t[:, 0], m, m, t[:, 1]), 1).reshape(-1, 2, 3, 3)

    for level in range(depth + 1):
        gap = projection_gap(a, b)
        count += len(gap)
        pending = ~(gap >= clearance)
        if not pending.any():
            return {"intervals": count, "max_depth": level}
        # Never turn an inconclusive sweep into a success. Bound memory
        # even on malformed geometry with many coincident sheets.
        if level == depth or pending.sum() > 4096:
            raise ValueError(f"Uncertified {clearance} mm separation at depth {level}")
        a, b = split(a[pending]), split(b[pending])


def skin_clearance(d, patch, side, clearance):
    """Conservative all-key box rejection, then the actual local eyelid channel."""
    other = ~np.isin(d.tags, (1, 2))
    components = d.faces[other]
    lo = d.points + np.minimum(d.moves, 0).sum(0)
    hi = d.points + np.maximum(d.moves, 0).sum(0)

    def swept(tri):
        return lo[tri].min(1), hi[tri].max(1)

    lower, upper = swept(patch)
    start, end = swept(components)
    box = np.maximum(lower[:, None] - end, start - upper[:, None])
    i, j = np.where((box < clearance).all(-1))
    if not len(i):
        raise ValueError("Missing periocular neighbours")
    key = 1 if side < 0 else 2
    ids = np.unique(np.r_[patch[i].ravel(), components[j].ravel()])
    assert not d.moves[[0, 3-key]][:, ids].any()
    assert (side * d.points[ids, 0] > 0).all()
    pose = np.stack((d.points, d.points + d.moves[key]), axis=1)
    proof = certify(
        pose[patch[i]].swapaxes(1, 2), pose[components[j]].swapaxes(1, 2), clearance
    )
    return {
        "mm_lower_bound": clearance,
        "tested_pairs": len(i),
        "box_separated": len(patch) * len(components) - len(i),
        "regions": np.unique(d.tags[other][j]).tolist(),
        **proof,
    }
