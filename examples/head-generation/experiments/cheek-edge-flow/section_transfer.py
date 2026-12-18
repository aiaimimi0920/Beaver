"""One subdivision of a local quad chart, constrained by a separately fitted collar."""


def begin_section(members, report):
    import bpy
    from mathutils import Vector

    (obj,) = [o for o in members if "section_guide" in o]
    guide = obj["section_guide"]
    chart = obj.data
    info = report["experimental_authored_jaw_junction"]
    field = info["extent"] == "field"
    if field:
        _, (_, mid, _), (_, s, _), (turn, _, _) = info["grid"]
    else:
        (_, mid, _), (_, s, _), (turn,) = info["grid"]
    if info["extent"] not in ("guided", "field") or len(guide.vertices) != s:
        raise ValueError("Mismatched section guide")
    if any(
        (v.co - guide.vertices[v.index].co).length > 1e-7
        for v in list(chart.vertices)[:s]
    ):
        raise ValueError("Rebuild the guide after editing the protected collar")

    def mark(mesh, ids, count):
        attr = mesh.attributes.new("SectionFace", "INT", "FACE")
        found = [
            f
            for f in mesh.polygons
            if (ids.intersection(f.vertices) if field else ids <= set(f.vertices))
        ]
        if len(found) != count or attr.name != "SectionFace":
            raise ValueError("Ambiguous section guide")
        for f in found:
            attr.data[f.index].value = 1

    if field:
        mark(chart, {mid, s}, 6)
        mark(guide, {mid}, 6)
        (first, inner, _), (low, _, _), (shoulder, _, _), (_, lip, bridge) = info[
            "grid"
        ]
        span = {low, shoulder, turn, bridge}
        tags = guide.attributes["SectionFace"].data
        # Follow the cheek return onto the underside through its shared
        # shoulder/turn quad, including the next lower transverse section.
        (flank,) = [
            f
            for f in guide.polygons
            if {shoulder, turn} <= set(f.vertices) and mid not in f.vertices
        ]
        lower = flank.vertices[(list(flank.vertices).index(turn) - 1) % 4]
        (bottom,) = [
            f
            for f in guide.polygons
            if {lower, turn} <= set(f.vertices) and shoulder not in f.vertices
        ]
        heel = bottom.vertices[(list(bottom.vertices).index(lower) + 1) % 4]
        high = bottom.vertices[(list(bottom.vertices).index(heel) + 1) % 4]
        (base,) = [
            f
            for f in guide.polygons
            if {lower, heel} <= set(f.vertices) and turn not in f.vertices
        ]
        span.update([lower, heel])
        cross = [{first, inner}, {lip, high}, set(base.vertices) - {lower, heel}]
        for f in guide.polygons:
            if not tags[f.index].value and (
                span.intersection(f.vertices)
                or any(pair <= set(f.vertices) for pair in cross)
            ):
                tags[f.index].value = 2
    else:
        mark(chart, {s}, 3)
        mark(guide, {mid, turn}, 2)
    bpy.context.view_layer.update()
    ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    attr = ev.attributes["SectionFace"]
    cells = [tuple(f.vertices) for f in ev.polygons if attr.data[f.index].value]
    points = {i: Vector(ev.vertices[i].co) for face in cells for i in face}
    if len(cells) != (48 if field else 24) or any(len(f) != 4 for f in cells):
        raise ValueError("Unexpected mirrored subdivided chart")
    obj.data = guide
    del obj["section_guide"]
    return points, cells


def _section_loop(cells):
    oriented = {(a, b) for f in cells for a, b in zip(f, f[1:] + f[:1])}
    border = {i: j for i, j in oriented if (j, i) not in oriented}
    ring = [min(border)]
    for _ in range(len(border) - 1):
        ring.append(border[ring[-1]])
    if (
        border[ring[-1]] != ring[0]
        or len(set(ring)) != len(border)
        or len(border) not in (12, 20)
    ):
        raise ValueError("Expected a single section collar")
    return ring


def _section_map(points, cells, target, fixed):
    import numpy as np

    ring = _section_loop(cells)
    if len(ring) != len(fixed):
        raise ValueError("Mismatched collar lengths")

    def cost(offset):
        return sum(
            (points[i] - target[fixed[(j + offset) % len(fixed)]]).length_squared
            for j, i in enumerate(ring)
        )

    offset = min(range(len(ring)), key=cost)
    aligned = fixed[offset:] + fixed[:offset]
    free = sorted(set(points) - set(ring))
    n = len(free)
    if n != (15 if len(ring) == 20 else 7):
        raise ValueError("Unexpected chart interior")
    # Positive discrete harmonic coordinates over the authored quad edges.
    # Solve once for the fitted displacement and all per-vertex channels.
    index = {i: n for n, i in enumerate(free + ring)}
    laplace = np.zeros((n, len(index)))
    for f in cells:
        for i, j in zip(f, f[1:] + f[:1]):
            if i in free:
                laplace[index[i], index[j]] = -1
    for j in range(n):
        laplace[j, j] = -laplace[j].sum()
    weights = np.linalg.solve(laplace[:, :n], -laplace[:, n:])
    if weights.min() < 0 or not np.allclose(weights.sum(axis=1), 1):
        raise ValueError("Invalid section coordinates")
    fitted = weights @ np.array([tuple(target[j]) for j in aligned])
    return dict(zip(ring, aligned)), free, weights, fitted


def _section_bending(faces, interior):
    """Fit height over the local tangent plane; include outside tangents."""
    import numpy as np

    edges = {e for f in faces for e in f.edges}
    neighborhood = {f for e in edges for f in e.link_faces}
    vertices = list(interior) + sorted(
        {v for f in neighborhood for v in f.verts} - set(interior),
        key=lambda v: v.index,
    )
    index = {v: i for i, v in enumerate(vertices)}
    p = np.array([tuple(v.co) for v in vertices])
    center = p.mean(axis=0)
    _, _, axes = np.linalg.svd(p - center, full_matrices=False)
    q = (p - center) @ axes.T
    slope = {}
    for f in neighborhood:
        ids = [index[v] for v in f.verts]
        delta = np.diff(np.eye(len(p))[ids], axis=0)
        slope[f] = np.linalg.solve(delta @ q[:, :2], delta)
    rows = []
    for edge in edges:
        a, b = edge.link_faces
        rows.extend(slope[a] - slope[b])
    matrix = np.array(rows)
    n = len(interior)
    height, _, rank, _ = np.linalg.lstsq(
        matrix[:, :n], -matrix[:, n:] @ q[n:, 2], rcond=None
    )
    if rank != n:
        raise ValueError("Unconstrained cheek section")
    for i, v in enumerate(interior):
        v.co = p[i] + axes[2] * (height[i] - q[i, 2])


def fit_section(mesh, chart, section_margin, solve=None):
    import bmesh
    import numpy as np

    points, cells = chart
    field = len(cells) == 48
    bm = bmesh.new()
    stats = []
    try:
        bm.from_mesh(mesh)
        mask = bm.faces.layers.int["SectionFace"]
        region = bm.faces.layers.int["NormalRegion"]
        uv = list(bm.loops.layers.uv.values())
        delta = bm.verts.layers.float_vector["MouthOpenDelta"]
        bm.verts.ensure_lookup_table()
        original = list(bm.verts)
        for side in (-1, 1):
            src = [f for f in bm.faces if f[mask] == 1 and side * f.verts[0].co.x > 0]
            quads = [f for f in cells if side * points[f[0]].x > 0]
            if len(src) != (44 if field else 16) or any(
                f[region] != 1 or len(f.verts) != 3 for f in src
            ):
                raise ValueError("The fitter changed the section domain")
            boundary = _section_loop([tuple(v.index for v in f.verts) for f in src])
            margin = section_margin([f.verts for f in src], delta)
            xyz = {i: points[i] for f in quads for i in f}
            fitted = {i: original[i].co.copy() for i in boundary}
            pairs, free, w, positions = _section_map(xyz, quads, fitted, boundary)
            vertex = {i: original[j] for i, j in pairs.items()}
            fixed = list(vertex.values())
            interior = sorted(
                {v for f in src for v in f.verts} - set(fixed), key=lambda v: v.index
            )
            if len(interior) != (13 if field else 3) or any(
                set(v.link_faces) - set(src) for v in interior
            ):
                raise ValueError("Nonlocal section removal")
            # Preserve existing indices for the ear-normal map and shape drivers.
            corners = {
                l.vert: np.array([tuple(l[u].uv) for u in uv])
                for f in src
                for l in f.loops
            }
            new_uv = np.einsum("ij,jkl->ikl", w, np.array([corners[v] for v in fixed]))
            moves = w @ np.array([tuple(v[delta]) for v in fixed])
            for k, i in enumerate(free):
                v = (
                    interior[k]
                    if k < len(interior)
                    else bm.verts.new(positions[k], fixed[0])
                )
                v.co = positions[k]
                v[delta] = moves[k]
                corners[v] = new_uv[k]
                vertex[i] = v
            smooth, material = src[0].smooth, src[0].material_index
            internal = {
                e for f in src for e in f.edges if set(e.link_faces) <= set(src)
            }
            for f in src:
                bm.faces.remove(f)
            for e in internal:
                bm.edges.remove(e)
            created, radial = [], []
            for ids in quads:
                # If the all-locked corner would violate the MouthOpen
                # margin, span it from its interior support instead.
                locked = [i in pairs for i in ids]
                use_support = False
                if sum(locked) == 3:
                    pivot = locked.index(False)
                    ids = ids[pivot:] + ids[:pivot]
                    use_support = (
                        section_margin([[vertex[i] for i in ids[1:]]], delta) < margin
                    )
                f = bm.faces.new([vertex[i] for i in ids])
                f.smooth, f.material_index, f[region] = smooth, material, 1
                for l in f.loops:
                    for layer, value in zip(uv, corners[l.vert]):
                        l[layer].uv = value
                (radial if use_support else created).append(f)
            bmesh.ops.triangulate(bm, faces=radial, quad_method="FIXED")
            bmesh.ops.triangulate(bm, faces=created, quad_method="BEAUTY")
            tris = {
                f
                for v in vertex.values()
                for f in v.link_faces
                if set(f.verts) <= set(vertex.values())
            }
            if len(tris) != len(quads) * 2:
                raise ValueError("Incomplete fitted patch")
            _section_bending(tris, [vertex[i] for i in free])
            if field:
                bm.verts.index_update()
                for f in tris:
                    f[mask] = 1
                field_result = solve(bm, mask, region, delta, side)
            floor = section_margin([f.verts for f in tris], delta)
            if not floor >= margin > 0:
                raise ValueError(
                    f"Section reduced MouthOpen area margin: {floor} vs {margin}"
                )
            bm.normal_update()
            for f in tris:
                if f.calc_area() < 1e-10 or f.normal.x * side <= 0:
                    raise ValueError(
                        f"Reversed fitted patch {side}, {f.normal}, {[tuple(v.co) for v in f.verts]}"
                    )
            stats.append(
                {
                    "side": side,
                    **({"field": field_result} if field else {}),
                    "pose": {"guide_floor": margin, "fit_floor": floor},
                    "quads": len(quads),
                    "free": len(free),
                    "min_edge_mm": 1000
                    * min(e.calc_length() for f in tris for e in f.edges),
                }
            )
        bm.faces.layers.int.remove(mask)
        bm.to_mesh(mesh)
    finally:
        bm.free()
    mesh.update()
    return stats
