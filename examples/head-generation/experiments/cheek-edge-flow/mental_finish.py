"""Generate the uninterrupted lower-face cage before creating any shape keys."""


def finish_mentum(data, crown, corners, offsets, calibration, faceuv, tools):
    import numpy as np

    (
        charts,
        chart,
        layout,
        surface,
        fit,
        cuts,
        keys,
        maps,
        atlas,
        lighting,
        install,
        decode,
        quantize,
    ) = tools
    network, sample, _, _, _ = fit
    if data.shape_keys:
        raise ValueError("The oral cage must precede all expression keys")
    before = np.array([v.co[:] for v in data.vertices])
    points = before * 1000
    faces = np.array([f.vertices[:] for f in data.polygons])
    tags = np.array([x.value for x in data.attributes["NormalRegion"].data])
    skin = np.flatnonzero(np.isin(tags, [1, 2]))
    hard = set(crown["hard"])
    plans, kept = charts(points, faces, tags, crown, (), network, lower=chart)

    motion = np.array([a.vector[:] for a in data.attributes["MouthOpenDelta"].data])
    motion = ((before + motion).astype(np.float32).astype(float) - before) * 1000
    grid, free, rest, delta, subdivisions = layout(
        points, motion, faces, plans, kept, hard, sample
    )
    if np.isin(faces[~np.isin(tags, [1, 2])], free).any():
        raise ValueError("Lower face controls overlap the oral bag or accessory")
    result, state, costs = surface(
        points, motion, faces[skin], plans, grid, free, rest, delta, fit
    )
    position = (result / 1000).astype(np.float32).astype(float)
    opened = (
        (position + (state / 1000).astype(np.float32)).astype(np.float32).astype(float)
    )
    count = cuts(
        position * 1000,
        plans,
        len(faces),
        opened=opened * 1000,
        subdivisions=subdivisions,
    )
    order = np.empty((count, 3), int)
    labels = np.empty(count, int)
    order[: len(faces)], labels[: len(tags)] = faces, tags
    for plan in plans:
        order[plan.target], labels[plan.target] = plan.tri, plan.tags
    if len(np.unique(order)) != len(position):
        raise ValueError("Lost a lower face sample")

    # Project on the original generated skin, not on data already written by
    # the opposite side. The fixed subdivisions use exact edge interpolation.
    hit, w = sample(points, faces[skin], position[free] * 1000)
    hits = skin[hit]
    split, pairs, fractions = [], [], []
    for line in subdivisions:
        for j, i in enumerate(line[1:-1], 1):
            t = j / (len(line) - 1)
            split.append(i)
            pairs.append([line[0], line[-1], line[-1]])
            fractions.append([1 - t, t, 0.0])
            if line[0] in hard and line[-1] in hard:
                hard.add(i)
    active = np.r_[free, split]
    donor, weights = np.vstack((faces[hits], pairs)), np.vstack((w, fractions))
    empty = np.empty(0, int)
    tex = maps(
        data,
        faces,
        tags,
        points,
        position,
        active,
        empty,
        empty,
        donor,
        weights,
        plans,
        faceuv,
        atlas,
    )
    keys(
        data,
        before,
        position,
        active,
        empty,
        donor,
        weights,
        order[labels == 1],
        offsets,
        calibration,
    )
    directions, fans, codes = lighting(
        points,
        faces,
        tags,
        decode(data, corners),
        corners,
        position,
        order,
        plans,
        free,
        subdivisions,
        hits,
        w,
    )
    install(
        data,
        plans,
        order,
        position,
        active,
        state[active] / 1000,
        tex,
        donor,
        weights,
        subdivisions=subdivisions,
        shading_cuts=[(a.partition, a.split_normal) for a in plans],
    )
    directions, shading = quantize(
        directions, fans, codes, lambda v: decode(data, v), fine=True
    )

    cells = grid.tolist()
    paths, coupled = network(cells, hard)
    crown.update(cells=cells, paths=len(paths), coupled=len(coupled), hard=sorted(hard))
    crown["mentum"] = {
        "source_vertices": len(points),
        "free": free.tolist(),
        "subdivisions": subdivisions,
        "cost": costs,
        "shading": shading,
        "panels": [
            {
                "side": a.side,
                "rim": a.rim,
                "rows": a.rows,
                "sole": a.sole,
                "old_slots": a.slots.tolist(),
                "slots": a.target.tolist(),
                "fold": a.fold,
                "split_normal": a.split_normal,
            }
            for a in plans
        ],
    }
    return directions
