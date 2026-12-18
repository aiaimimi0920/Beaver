"""Sample the moving underside and its two authored shading sectors separately."""


def sole_controls(inside, drop, rim):
    """Local barycentric handles for the two long rows and the posterior pole."""
    import numpy as np

    start, bend, pole, wing, cap, rail, jaw, back, flank = inside
    left, right, tail, lower, far = drop
    post, heel, low, corner, toe = rim[[2, 4, 5, 7, 9]]
    hits = np.array(
        [
            [rail, start, bend],
            [tail, cap, lower],
            [wing, pole, post],
            [wing, back, low],
            [wing, far, tail],
            [toe, rail, far],
            [corner, jaw, flank],
            [low, back, heel],
            [low, flank, wing],
        ]
    )
    # First two barycentric weights and the hollow below the chord (mm).
    handles = np.array(
        [
            [0.31916, 0.51842, 0.13191],
            [0.19327, 0.59191, 0.13630],
            [0.33698, 0.55655, 0.12793],
            [0.90571, 0.02167, 0.12718],
            [0.12003, 0.87866, 0.12726],
            [0.08242, 0.72764, 0.09835],
            [0.04354, 0.88203, 0.12358],
            [0.21503, 0.77473, 0.13900],
            [0.05516, 0.92183, 0.00100],
        ]
    )
    # The atlas folds back along the underside. Projecting the skin handles
    # directly into it reverses the half-cell behind the first split normal.
    # Slide on the old chart instead; do not alter the silhouette or speech.
    atlas = hits.copy()
    atlas[[1, 3, 4, 6]] = [
        [left, bend, cap],
        [wing, far, tail],
        [right, far, rail],
        [jaw, far, wing],
    ]
    uv = np.array(
        [
            [0, 0.42],
            [0.2386, 0.4312],
            [0.0589, 0.9343],
            [0.8195, 0.0538],
            [0.0455, 0.9094],
            [0.0490, 0.7895],
            [0.9517, 0.0303],
            [0.2711, 0.7231],
            [0.0496, 0.9405],
        ]
    )

    def complete(pair):
        return np.column_stack((pair, 1 - pair.sum(1)))

    return hits, complete(handles[:, :2]), handles[:, 2], atlas, complete(uv)


def sole_material(
    source,
    target,
    inside,
    tags,
    samples,
    points,
    original,
    decoded,
    vertices,
    delta,
    uv2,
    faceuv,
    installed,
):
    """Keep the two fields at the shared fold, including the stationary rim."""
    import numpy as np

    hits, weights, depth, atlas, blend = samples
    old, new = tags
    normals, field, sectors = {}, {}, {}
    for tri, tag in zip(source, old, strict=True):
        sectors[frozenset(tri)] = tag
        for i, raw, n in zip(
            tri, original[tuple(tri)], decoded[tuple(tri)], strict=True
        ):
            v = np.array(raw[:])
            if (
                abs(normals.setdefault((i, tag), v) - v).max() > 1e-6
                or abs(field.setdefault((i, tag), n) - n).max() > 0.00015
            ):
                raise ValueError("Split within a chin normal sector")
    if not all(frozenset(row) in sectors for row in np.vstack((hits, atlas))):
        raise ValueError("Missing chin donor diagonal")
    xyz = np.einsum("ij,ijk->ik", weights, points[hits])
    xyz[:, 2] -= depth
    pos = (xyz / 1000).astype(np.float32)
    travel = np.array([[vertices[i][delta][:] for i in row] for row in hits])
    motion = np.einsum("ij,ijk->ik", weights, travel)
    for step in (0, 1):
        sheet = points[:, :2].copy()
        ids = np.unique(source)
        if step:
            sheet[ids] += np.array([vertices[i][delta][:2] for i in ids]) * 1000
        sheet[inside] = (pos + step * motion).astype(np.float32)[:, :2] * 1000
        if not (np.linalg.det(np.diff(sheet[target], axis=1)) < -1).all():
            raise ValueError("Inverted chin return")

    def unit(n):
        length = np.linalg.norm(n)
        if not 0.9 < length < 1.001:
            raise ValueError("Unstable chin lighting")
        return n / length

    start, bend, cap = inside[[0, 1, 4]]
    for i, j, w in ((start, bend, 0.58), (bend, cap, 0.80)):
        for tag in (1, 2):
            normals[i, tag] = unit((1 - w) * field[i, tag] + w * field[j, tag])
    for i, tri, w in zip(inside[2:], hits[2:], weights[2:], strict=True):
        tag = sectors[frozenset(tri)]
        n = unit(w @ np.array([field[j, tag] for j in tri]))
        normals[i, 1] = normals[i, 2] = n
    for tri, tag in zip(target, new, strict=True):
        key = frozenset(tri)
        if key in installed:
            raise ValueError("Duplicate chin triangle")
        installed[key] = {i: normals[i, tag] for i in tri}

    def transfer(uv, _):
        maps = np.array([[uv[i] for i in row] for row in atlas])
        maps = np.einsum("ij,ijkl->ikl", blend, maps)
        maps[:, uv2] = [faceuv(float(x), float(z) + 0.021) for x, _, z in pos]
        return pos, motion, maps

    return transfer
