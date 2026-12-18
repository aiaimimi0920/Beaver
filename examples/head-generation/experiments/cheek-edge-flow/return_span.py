"""Join the long underside return to its two existing inner support stations."""


def bridge_return_span(mesh):
    import bmesh

    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        region = bm.faces.layers.int["NormalRegion"]
        delta = bm.verts.layers.float_vector["MouthOpenDelta"]
        layers = list(bm.loops.layers.uv.values())
        stats = []
        for side in (-1, 1):
            # One long uncovered span beside the cheek-to-underside transition.
            (span,) = [
                e
                for e in bm.edges
                if e.is_boundary
                and e.link_faces[0][region] == 2
                and all(0.035 < side * v.co.x < 0.055 for v in e.verts)
                and e.calc_length() > 0.014
            ]
            b, c = sorted(span.verts, key=lambda v: side * v.co.x)

            def neighbor(v, span=span):
                (adjacent,) = [
                    e.other_vert(v) for e in v.link_edges if e.is_boundary and e != span
                ]
                return adjacent

            a, d = neighbor(b), neighbor(c)
            face = span.link_faces[0]
            (m,) = [v for v in face.verts if v not in (b, c)]
            diagonal = bm.edges.get((b, m))
            (inside,) = [f for f in diagonal.link_faces if f != face]
            (l,) = [v for v in inside.verts if v not in (b, m)]
            if inside[region] != 2 or not diagonal.smooth or diagonal.seam:
                raise ValueError("Unexpected underside seam")
            corners = {}
            for f in (face, inside):
                for loop in f.loops:
                    uv = [loop[layer].uv.copy() for layer in layers]
                    if corners.setdefault(loop.vert, uv) != uv:
                        raise ValueError("UV seam across underside strip")
            # Cubic Hermite midpoint, with the two unit secants averaged
            # at either end. Opening the mouth straightens the transition;
            # carry the posed chord, not the resting bulge, into that pose.
            h = span.calc_length()
            mid = (b.co + c.co) * 0.5
            bow = ((b.co - a.co).normalized() - (d.co - c.co).normalized()) * (h / 16)
            j = bm.verts.new(mid + bow, b)
            j[delta] = (b[delta] + c[delta]) * 0.5 - bow
            corners[j] = [
                (u + v) * 0.5 for u, v in zip(corners[b], corners[c], strict=True)
            ]
            material = face.material_index
            order = list(face.verts)
            reverse = order[(order.index(b) + 1) % 3] != c
            for old in sorted([face, inside], key=lambda f: f.index):
                bm.faces.remove(old)
            bm.edges.remove(diagonal)
            # Strip b-j-m-l and terminal transition j-c-m. The outer
            # sample now has two distinct spokes onto its inner support.
            for tri in [(b, j, l), (j, m, l), (j, c, m)]:
                f = bm.faces.new(tri[::-1] if reverse else tri)
                f[region] = 2
                f.smooth = True
                f.material_index = material
                for loop in f.loops:
                    for layer, value in zip(layers, corners[loop.vert], strict=True):
                        loop[layer].uv = value
            stats.append({"side": side, "mm": 1000 * h, "bow_mm": 1000 * bow.length})
        bm.normal_update()
        bm.to_mesh(mesh)
        mesh.update()
        return stats
    finally:
        bm.free()
