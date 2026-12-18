"""Preserve the two sides of the chin crease and both banks of the underside."""


def mental_light(
    points,
    faces,
    tags,
    decoded,
    corners,
    position,
    order,
    plans,
    free,
    subdivisions,
    hits,
    weights,
):
    import numpy as np

    def unit(n):
        length = np.linalg.norm(n, axis=-1, keepdims=True)
        if not (length > 0.65).all():
            raise ValueError("Incompatible lower-face lighting donors")
        return n / length

    def arc(xyz):
        s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(xyz, axis=0), axis=1))]
        return s / s[-1]

    raw = np.asarray(corners, float).reshape(-1, 3, 3)
    normals = decoded.reshape(-1, 3, 3)
    output = np.empty((*order.shape, 3))
    output[: len(faces)] = raw
    # The outer neighbours move too, but never borrow an oral bag normal.
    carried = np.zeros_like(position)
    carried[free] = unit(np.einsum("ni,nij->nj", weights, normals[hits]))
    mask = np.isin(faces, free)
    output[: len(faces)][mask] = carried[faces[mask]]
    owned = np.zeros_like(order, dtype=bool)
    owned[: len(faces)] = mask
    for plan in plans:
        original = {}
        for k in plan.slots:
            for i, n in zip(faces[k], normals[k], strict=True):
                key = (i, tags[k])
                if np.linalg.norm(original.setdefault(key, n) - n) > 0.0003:
                    raise ValueError("Split within one lower-face lighting sector")

        # New samples on the original polylines interpolate the two sides
        # independently. At the front heel four fans share one position.
        for line in subdivisions:
            if line[0] not in plan.rim or line[-1] not in plan.rim:
                continue
            start, end = (original[i, 2] for i in (line[0], line[-1]))
            for i, n in zip(
                line[1:-1], unit(np.linspace(start, end, len(line))[1:-1]), strict=True
            ):
                original[i, 2] = n

        # Transfer the old normal break by arc length along the *material*
        # fold. A fold diagonal is never an extra edge in the source cage.
        old = arc(points[plan.seam])
        mapped = arc(position[plan.fold])
        new = mapped[1:-1]
        # Match both endpoints of the authored sharp run by arclength.
        # The rest of the atlas fold may be completely smooth.
        ends = [plan.seam.index(i) for i in (plan.partition[0], plan.partition[-1])]
        start, end = abs(mapped[:, None] - old[ends]).argmin(axis=0)
        plan.split_normal = plan.fold[start : end + 1]
        # The fold continues past the end of the actual split-normal line.
        # A codec-sized difference on the smooth part is not another fan.
        for i in plan.seam:
            if np.linalg.norm(original[i, 1] - original[i, 2]) < 0.00015:
                original[i, 2] = original[i, 1]
        for tag in (1, 2):
            line = np.array([original[i, tag] for i in plan.seam])
            field = unit(np.column_stack([np.interp(new, old, d) for d in line.T]))
            for i, n in zip(plan.fold[1:-1], field, strict=True):
                original[i, tag] = n

        fold = set(plan.fold[1:-1])
        for k, tri, tag in zip(plan.target, plan.tri, plan.tags, strict=True):
            for j, i in enumerate(tri):
                output[k, j] = (
                    original[i, tag]
                    if i in fold or not carried[i].any()
                    else carried[i]
                )
        owned[plan.target] = True

    # Encode by (station, target direction), not by station: the UV and
    # centre partitions must not be averaged by the one-fan quantizer.
    groups, ids = np.unique(
        np.column_stack((order[owned], output[owned])), axis=0, return_inverse=True
    )
    label = np.full(order.shape, -1)
    label[owned] = ids.ravel()
    return list(map(tuple, output.reshape(-1, 3))), label, np.arange(len(groups))
