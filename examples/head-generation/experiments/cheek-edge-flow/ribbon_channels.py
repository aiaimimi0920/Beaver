"""Advect the authored expression endpoints, lighting fans and atlas at generation time."""


def ribbon_keys(
    data, before, position, free, fixed, donor, weights, upper, offsets, calibration
):
    import numpy as np
    from semantic_eye_runtime import closure_delta

    def lift(xyz):
        return np.array(
            [closure_delta(x, z + 0.021, "skin", calibration) for x, _, z in xyz]
        )

    # Preserve the displacement actually representable in a Blender float key,
    # not a second application of its analytic closure at the new location.
    prior = np.zeros_like(before)
    for i, shift in offsets.items():
        prior[i] = shift
    prior[:, 2] += lift(before)
    prior = (before + prior).astype(np.float32).astype(float) - before
    moved = np.r_[free, fixed]
    delta = np.vstack((np.einsum("ni,nij->nj", weights, prior[donor]), prior[fixed]))
    on_skin = np.isin(moved, upper)
    present = position[moved]
    delta = (present + delta).astype(np.float32).astype(float) - present
    if delta[~on_skin].any() or delta[present[:, 0] == 0].any():
        raise ValueError("Blink support left the independent skin")
    delta[:, 2] -= lift(present)
    for i, d, skin in zip(moved.tolist(), delta, on_skin, strict=True):
        offsets.pop(i, None)
        if skin and d.any():
            offsets[i] = tuple(d)
    source = np.empty((len(before), 3), np.float32)
    data.attributes["MouthOpenDelta"].data.foreach_get("vector", source.ravel())
    return np.einsum("ni,nij->nj", weights, source[donor])


def ribbon_maps(
    data,
    faces,
    tags,
    points,
    position,
    free,
    fixed,
    brow,
    donor,
    weights,
    plans,
    faceuv,
    atlas,
):
    import numpy as np

    if list(data.uv_layers.keys()) != ["UVMap", "UV2", "DetailUV"]:
        raise ValueError("Unknown skin texture layout")
    raw = []
    for layer in data.uv_layers:
        xy = np.empty((len(data.loops), 2), np.float32)
        layer.data.foreach_get("uv", xy.ravel())
        raw.append(xy.reshape(-1, 3, 2))
    loops = np.stack(raw, axis=2)
    skin = np.isin(tags, [1, 2])
    original = np.zeros((len(points), 3, 2))
    original[faces[skin]] = loops[skin]
    if not np.array_equal(original[faces[skin]], loops[skin]):
        raise ValueError("Split atlas on a continuous skin ribbon")
    uv = np.zeros((len(position), 3, 2))
    uv[: len(points)] = original
    uv[free] = np.einsum("ni,nijk->njk", weights, original[donor])
    atlas(points, position * 1000, original, uv, plans, tags)
    changed = np.r_[free, fixed, brow]
    uv[changed, 1] = [faceuv(x, z + 0.021) for x, _, z in position[changed]]
    mask = np.isin(faces, np.r_[free, fixed]) & skin[:, None]
    loops[mask] = uv[faces[mask]]
    ink = np.isin(faces, brow)
    loops[:, :, 1][ink] = uv[faces[ink], 1]
    result = np.empty(
        (sum(len(a.tri) - len(a.slots) for a in plans) + len(faces), 3, 3, 2),
        np.float32,
    )
    result[: len(faces)] = loops
    for plan in plans:
        result[plan.target] = uv[plan.tri]
    # Check unchanged neighbours too: a sliding rim can cross the next
    # exterior atlas edge even if every triangle of the new panel is valid.
    remaining = np.flatnonzero(mask.any(1))
    outside = np.setdiff1d(remaining, np.concatenate([a.slots for a in plans]))
    a, b = original[faces[outside], 0], result[outside, :, 0]
    if not (
        np.linalg.det(a[:, 1:] - a[:, :1]) * np.linalg.det(b[:, 1:] - b[:, :1]) > 0
    ).all():
        raise ValueError("Ribbon moved across an adjoining texture edge")
    return result


def ribbon_light(
    before,
    corners,
    decoded,
    faces,
    tags,
    plans,
    free,
    fixed,
    brow,
    hits,
    weights,
    field,
    count,
):
    import numpy as np

    def unit(n):
        return n / np.linalg.norm(n, axis=-1, keepdims=True)

    def transport(x, n):
        # Inverse transpose of the actual loft. At the centre the two
        # one-sided derivatives belong to distinct lighting fans.
        d = np.eye(3) * 0.01
        p = x.copy()
        mid = abs(x[:, 0]) < 0.011
        p[mid, 0] = np.copysign(0.011, n[mid, 0])
        jac = np.stack([(field(p + h) - field(p - h)) / 0.02 for h in d], axis=1)
        return unit(np.linalg.solve(jac, n[:, :, None])[:, :, 0])

    raw = np.asarray(corners, float).reshape(-1, 3, 3)
    output = np.empty((count, 3, 3))
    output[: len(faces)] = raw
    # Source corners are selected by triangle, not by unsplit vertex:
    # the forehead axis and both ear roots have different banks.
    xyz = np.einsum("ni,nij->nj", weights, before[faces[hits]])
    n = np.einsum("ni,nij->nj", weights, decoded.reshape(-1, 3, 3)[hits])
    active = np.zeros((max(len(before), max(free) + 1), 3))
    active[free] = transport(xyz, n)
    moved = np.r_[fixed, brow]
    mask = np.isin(faces, moved) & np.isin(tags, [1, 2, 29, 46])[:, None]
    output[: len(faces)][mask] = transport(before[faces[mask]], raw[mask])
    vary = np.isin(faces, free)
    output[: len(faces)][vary] = active[faces[vary]]
    # Read all rim fans before replacing any slots in the shared array.
    bank = output[: len(faces)].copy()
    for plan in plans:
        ids = plan.original
        rim = {}
        for i, v in zip(ids.ravel(), bank[plan.slots].reshape(-1, 3), strict=True):
            if np.linalg.norm(rim.setdefault(i, v) - v) > 0.0003:
                raise ValueError("Ambiguous normals inside ribbon bank")
        output[plan.target] = [
            [active[i] if active[i].any() else rim[i] for i in row] for row in plan.tri
        ]
    return list(map(tuple, output.reshape(-1, 3)))
