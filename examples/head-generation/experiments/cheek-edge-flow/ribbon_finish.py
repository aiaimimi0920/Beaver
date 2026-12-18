"""One transactional generation pass for the upper face, side wall and lower turn."""


def install_ribbons(
    data,
    plans,
    order,
    position,
    free,
    delta,
    maps,
    donor,
    weights,
    *,
    subdivisions=(),
    shading_cuts=(),
):
    from itertools import pairwise

    import bmesh
    import numpy as np

    source = np.empty((len(data.vertices), 4), np.float32)
    data.color_attributes["Color"].data.foreach_get("color", source.ravel())
    colors = np.einsum("ni,nij->nj", weights, source[donor])
    bm = bmesh.new()
    try:
        bm.from_mesh(data)
        bm.verts.index_update()
        bm.faces.index_update()
        vertices, polys = list(bm.verts), list(bm.faces)
        group = bm.edges.layers.int["FacialCreaseGroup"]
        crease = bm.edges.layers.float["crease_edge"]
        region = bm.faces.layers.int["NormalRegion"]
        accent = bm.faces.layers.int["AccentNormalZone"]
        shift = bm.verts.layers.float_vector["MouthOpenDelta"]
        tint = bm.verts.layers.float_color["Color"]
        source = [polys[k] for plan in plans for k in plan.slots]
        ((material, smooth, zone),) = {
            (f.material_index, f.smooth, f[accent]) for f in source
        }
        edges = {e for f in source for e in f.edges}
        target = {
            tuple(sorted((i, j)))
            for plan in plans
            for a, b, c in plan.tri
            for i, j in ((a, b), (b, c), (c, a))
        }
        split = {tuple(sorted((line[0], line[-1]))): line for line in subdivisions}
        inherited = []

        def shading_edges(line):
            for i, j in pairwise(line):
                e = bm.edges.get((vertices[i], vertices[j]))
                if (
                    e is None
                    or not e.is_manifold
                    or e.seam
                    or e[group]
                    or e[crease]
                    or {f[region] for f in e.link_faces} != {1, 2}
                ):
                    raise ValueError("Invalid lower face normal partition")
                yield e

        # Only the explicitly sourced chin_sole splits may be moved to
        # a different line. Never weaken the general tagged-edge guard.
        for old, new in shading_cuts:
            if len(new) < 2:
                raise ValueError("Collapsed chin normal partition")
            for e in shading_edges(old):
                if e.smooth or not set(e.link_faces).issubset(source):
                    raise ValueError("Missing sharp edge inside the chin disk")
                e.smooth = True
        for face in source:
            bm.faces.remove(face)
        for e in edges:
            pair = tuple(sorted(v.index for v in e.verts))
            if e.link_faces or pair in target:
                continue
            if pair in split:
                # Only a declared, exactly subdivided boundary edge can carry
                # its authored attributes over to two or more child edges.
                line = split.pop(pair)
                inherited.append((line, e.seam, e.smooth, e[group], e[crease]))
            elif e.seam or e[group] or e[crease] or not e.smooth:
                raise ValueError(f"A ribbon would erase a tagged edge: {pair}")
            bm.edges.remove(e)
        if split or len(inherited) != len(subdivisions):
            raise ValueError("Missing or repeated source subdivision")
        # Reuse the aggregate pool of *interior* slots; nobody outside the
        # union is reindexed. New samples inherit the shell vertex group.
        example = vertices[plans[0].bottom[1]]
        for x in position[len(vertices) :]:
            vertices.append(bm.verts.new(x, example))
        bm.verts.index_update()
        if any(v.index != k for k, v in enumerate(vertices)):
            raise ValueError("Unstable skin slot order")
        for vertex, co in zip(vertices, position, strict=True):
            vertex.co = co
        for i, motion, color in zip(free, delta, colors, strict=True):
            vertices[i][shift] = motion
            vertices[i][tint] = color
        for plan in plans:
            for k, tri, tag in zip(plan.target, plan.tri, plan.tags, strict=True):
                face = bm.faces.new([vertices[i] for i in tri])
                face[region], face[accent] = int(tag), zone
                face.material_index, face.smooth, face.index = material, smooth, int(k)
        for line, seam, smooth_edge, tag, strength in inherited:
            for i, j in pairwise(line):
                edge = bm.edges.get((vertices[i], vertices[j]))
                if edge is None:
                    raise ValueError("Missing subdivision child")
                edge.seam, edge.smooth = seam, smooth_edge
                edge[group], edge[crease] = tag, strength
        for _, new in shading_cuts:
            for e in shading_edges(new):
                e.smooth = False
        bm.faces.sort(key=lambda f: f.index)
        bm.to_mesh(data)
    finally:
        bm.free()
    data.update()
    if not np.array_equal(order, [p.vertices[:] for p in data.polygons]):
        raise ValueError("Unexpected triangle permutation in ribbon export")
    for k, layer in enumerate(data.uv_layers):
        layer.data.foreach_set("uv", maps[:, :, k].ravel())
    data.update()


def finish_ribbons(data, crown, corners, offsets, calibration, faceuv, tools):
    import numpy as np

    (
        charts,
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
    field, _, _, _, _, _, network, _ = fit
    if data.shape_keys or [a["side"] for a in crown["panels"]] != [-1, 1]:
        raise ValueError("Both crown banks must be present before creating morphs")
    before = np.array([v.co[:] for v in data.vertices])
    points = before * 1000
    faces = np.array([f.vertices[:] for f in data.polygons])
    tags = np.array([x.value for x in data.attributes["NormalRegion"].data])
    group = data.attributes["FacialCreaseGroup"].data
    creases = [tuple(e.vertices) for e in data.edges if group[e.index].value == 2]
    hard = set(crown["hard"])
    plans, kept = charts(points, faces, tags, crown, creases, network)
    size = layout(plans, len(points), hard)
    grid = np.vstack([kept, *[a.cells for a in plans]])
    result, free, fixed, brow, hits, weights, cost = surface(
        points, faces, tags, plans, grid, size, fit
    )
    position = (result / 1000).astype(np.float32).astype(float)
    count = cuts(position * 1000, plans, len(faces))
    order = np.empty((count, 3), int)
    order[: len(faces)] = faces
    labels = np.empty(count, int)
    labels[: len(tags)] = tags
    for a in plans:
        order[a.target], labels[a.target] = a.tri, a.tags
    if len(np.unique(order)) != size:
        raise ValueError("Lost a ribbon sample")
    donor = faces[hits]
    tex = maps(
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
    )
    delta = keys(
        data,
        before,
        position,
        free,
        fixed,
        donor,
        weights,
        order[labels == 1],
        offsets,
        calibration,
    )
    directions = lighting(
        points,
        corners,
        decode(data, corners),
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
    )
    install(data, plans, order, position, free, delta, tex, donor, weights)
    directions, shading = quantize(
        directions, order, free, lambda v: decode(data, v), fine=True
    )
    cells = grid.tolist()
    paths, coupled = network(cells, hard)
    crown.update(cells=cells, paths=len(paths), coupled=len(coupled))
    crown["continuous_ribbons"] = {
        "source_vertices": len(points),
        "free": free.tolist(),
        "loft": fixed.tolist(),
        "brows": brow.tolist(),
        "cost": cost,
        "shading": shading,
        "panels": [
            {
                "name": a.name,
                "side": a.side,
                "rim": a.rim,
                "rows": a.rows,
                "old_slots": a.slots.tolist(),
                "slots": a.target.tolist(),
                "tips": a.tips.tolist(),
                "fold": a.fold,
            }
            for a in plans
        ],
    }
    return directions
