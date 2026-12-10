"""Retopologize lower-pinna diagonals without touching the insertion or rim."""


def ear_triangle_quality(p, q, r):
    u, v = q - p, r - p
    total = u.length_squared + v.length_squared + (q - r).length_squared
    return 3.4641016151377544 * u.cross(v).length / max(total, 1e-20)


def retopo_lower_pinna(data, roots, bridge):
    import bmesh

    bm = bmesh.new()
    bm.from_mesh(data)
    bm.verts.ensure_lookup_table()
    bm.normal_update()
    region = bm.faces.layers.int["NormalRegion"]
    mouth = bm.verts.layers.float_vector.get("MouthOpenDelta")
    if mouth is None:
        bm.free()
        raise ValueError("Missing expression delta for ear retopology")
    uv_layers = tuple(bm.loops.layers.uv.values())
    pins = {bm.verts[i] for i in set(bridge).union(*map(set, roots))}
    anchors = [bm.verts[ids[0]].co.copy() for ids in roots]
    avoided = set()
    edits = []
    ear_only = {v for v in bm.verts if v.link_faces and
                all(f[region] in (47, 48, 147, 148, 157, 158) for f in v.link_faces)}

    def proposals():
        for edge in bm.edges:
            if not edge.is_manifold or edge.seam or not edge.smooth:
                continue
            f, g = tuple(edge.link_faces)
            if (len(f.verts) != 3 or len(g.verts) != 3 or f[region] not in (47, 48, 147, 148, 157, 158)
                    or f[region] != g[region] or f.material_index != g.material_index
                    or f.smooth != g.smooth or f.normal.dot(g.normal) < .80):
                continue
            a, b = tuple(edge.verts)
            c = next(v for v in f.verts if v not in (a, b))
            d = next(v for v in g.verts if v not in (a, b))
            verts = {a, b, c, d}
            if (len(verts) != 4 or verts & (pins | avoided) or not verts <= ear_only
                    or bm.edges.get((c, d)) is not None):
                continue
            anchor = anchors[0 if a.co.x < 0 else 1]
            if any(not (-.010 < v.co.z - anchor.z < .028) or
                   not (.001 < abs(v.co.x) - abs(anchor.x) < .042) or
                   abs(v.co.y - anchor.y) > .027 for v in verts):
                continue
            avg = (f.normal + g.normal).normalized()
            if not all(
                ((q - p).cross(r - p)).dot(avg) > 1e-11 and
                ((q1 - p1).cross(r1 - p1)).dot(avg) > 1e-11
                for p, q, r, p1, q1, r1 in [
                    (p.co, q.co, r.co, p.co + p[mouth], q.co + q[mouth], r.co + r[mouth])
                    for p, q, r in ((c, d, a), (d, c, b))
                ]
            ):
                # Swap a/b when the diagonal runs in the other direction.
                a, b = b, a
                if any((q.co - p.co).cross(r.co - p.co).dot(avg) <= 1e-11 or
                       ((q.co + q[mouth]) - (p.co + p[mouth])).cross(
                         (r.co + r[mouth]) - (p.co + p[mouth])).dot(avg) <= 1e-11
                       for p, q, r in ((c, d, a), (d, c, b))):
                    continue
            if (c.co - d.co).length < .001:
                continue
            q0 = min(ear_triangle_quality(*[v.co for v in face.verts]) for face in (f, g))
            q1 = min(ear_triangle_quality(c.co, d.co, a.co),
                     ear_triangle_quality(d.co, c.co, b.co))
            if q1 < q0 + .055:
                continue
            corners = {}
            consistent = True
            for face in (f, g):
                for loop in face.loops:
                    colors = tuple(loop[layer].uv.copy() for layer in uv_layers)
                    if loop.vert in corners and any((x-y).length > 1e-6
                                                    for x, y in zip(corners[loop.vert], colors)):
                        consistent = False
                    corners[loop.vert] = colors
            if consistent:
                yield q1 - q0, edge, verts, corners, f[region], f.material_index, f.smooth, avg

    try:
        while len(edits) < 32:
            candidate = max(proposals(), default=None, key=lambda row: row[0])
            if candidate is None:
                break
            gain, edge, verts, corners, tag, material, smooth, normal = candidate
            avoided.update(verts)
            replacement = bmesh.utils.edge_rotate(edge, False)
            if replacement is None:
                continue
            bm.normal_update()
            for face in replacement.link_faces:
                if face.normal.dot(normal) <= .35:
                    raise ValueError("Lower-pinna diagonal would invert its patch")
                face[region], face.material_index, face.smooth = tag, material, smooth
                for loop in face.loops:
                    for layer, uv in zip(uv_layers, corners[loop.vert]):
                        loop[layer].uv = uv
            edits.append(gain)
        if edits:
            bm.to_mesh(data)
            data.update()
    finally:
        bm.free()
    return {"flipped_diagonals": len(edits),
            "min_quality_gain": min(edits, default=0.), "positions_unchanged": True}
