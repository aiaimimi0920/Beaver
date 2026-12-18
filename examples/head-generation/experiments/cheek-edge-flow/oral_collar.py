"""Close the subdivided lip to the original cavity without welding nearby stations."""


def _oral_boundary(bm, region, tag, reverse=False):
    boundary = {}
    for f in bm.faces:
        if f[region] != tag:
            continue
        for loop in f.loops:
            if loop.edge.is_boundary:
                a, b = loop.vert, loop.link_loop_next.vert
                if reverse:
                    a, b = b, a
                if a in boundary:
                    raise ValueError("Branched oral border")
                boundary[a] = b
    return boundary


def _oral_rings(bm, region):
    skin = _oral_boundary(bm, region, 1, reverse=True)
    mouth = _oral_boundary(bm, region, 10)
    if len(mouth) != 30:
        raise ValueError("Expected the thirty-station oral bag")
    first = min(mouth, key=lambda v: v.index)
    start = min(skin, key=lambda v: (v.co - first.co).length_squared)

    def walk(edges, seed, count):
        ring = [seed]
        for _ in range(count - 1):
            ring.append(edges[ring[-1]])
        if len(set(ring)) != count or edges[ring[-1]] != seed:
            raise ValueError("Unexpected oral ring")
        return ring

    inside = walk(mouth, first, len(mouth))
    outside = walk(skin, start, 2 * len(mouth))
    if (
        max((v.co - w.co).length for v, w in zip(inside, outside[::2], strict=True))
        > 0.0015
    ):
        raise ValueError("Lip correspondence failed")
    return outside, inside


def join_oral_collar(mesh, section_margin):
    import bmesh

    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        region = bm.faces.layers.int["NormalRegion"]
        delta = bm.verts.layers.float_vector["MouthOpenDelta"]
        layers = list(bm.loops.layers.uv.values())
        lip, bag = _oral_rings(bm, region)
        # Reuse the coarse edge as a recessed transition. The guide's
        # first two rings have a one-to-one connection in authored order.
        second = sorted(
            {e.other_vert(v) for v in bag for e in v.link_edges} - set(bag),
            key=lambda v: v.index,
        )
        if len(second) != len(bag) or any(
            bm.edges.get((v, w)) is None for v, w in zip(bag, second)
        ):
            raise ValueError("No matching oral depth stations")
        template = bag[0].link_faces[0]
        uv = {
            v: [l[layer].uv.copy() for layer in layers]
            for v in bag
            for l in v.link_loops
        }
        channel = next(i for i, layer in enumerate(layers) if layer.name == "UVMap")
        center = sum((uv[v][channel] for v in bag), uv[bag[0]][channel] * 0) / len(bag)
        for i, (v, w) in enumerate(zip(bag, second)):
            a = lip[2 * i]
            v.co = a.co.lerp(w.co, 0.5)
            v[delta] = a[delta].lerp(w[delta], 0.5)
            # Continue the oral swatch, not the skin island.
            uv[a] = uv[v]
            uv[lip[2 * i + 1]] = [
                (x + y) * 0.5 for x, y in zip(uv[v], uv[bag[(i + 1) % len(bag)]])
            ]
        strip = []
        for i, v in enumerate(bag):
            w = bag[(i + 1) % len(bag)]
            a, m, b = [lip[(2 * i + j) % len(lip)] for j in range(3)]
            # Unroll onto a ribbon within this single colour swatch.
            # Split the UV at longitude zero, never the physical vertices.
            ribbon = {
                a: (i, 0),
                m: (i + 0.5, 0),
                b: (i + 1, 0),
                v: (i, 1),
                w: (i + 1, 1),
            }
            for tri in [(a, m, v), (m, b, w), (m, w, v)]:
                f = bm.faces.new(tri, template)
                f[region] = 10
                f.smooth = template.smooth
                strip.append(f)
                for l in f.loops:
                    for layer, value in zip(layers, uv[l.vert]):
                        l[layer].uv = value
                    s, t = ribbon[l.vert]
                    l[layers[channel]].uv = (
                        center.x + 0.016 * (s / len(bag) - 0.5),
                        center.y + 0.005 * (t - 0.5),
                    )
        if any(
            not e.is_manifold or not e.is_contiguous for f in strip for e in f.edges
        ):
            raise ValueError("Open or reversed oral transition")
        floor = section_margin([f.verts for f in bm.faces if f[region] == 10], delta)
        if not floor > 0:
            raise ValueError(f"Unstable mouth bridge: {floor}")
        # A speaking tongue follows the lip aperture rather than the
        # entire jaw excursion. Keep its neutral geometry and rear clearance.
        tongue = {v for f in bm.faces if f[region] == 11 for v in f.verts}
        if not tongue or any({f[region] for f in v.link_faces} != {11} for v in tongue):
            raise ValueError("Missing isolated tongue")
        front = min(v.co.y for v in tongue)
        rear = max(v.co.y for v in tongue)
        for v in tongue:
            t = (rear - v.co.y) / (rear - front)
            d = v[delta].copy()
            d.y -= 0.005 * t
            d.z *= 1 - 0.60 * t
            v[delta] = d
        bm.normal_update()
        bm.to_mesh(mesh)
        return {"lip": len(lip), "inner": len(bag), "added": len(strip), "floor": floor}
    finally:
        bm.free()
        mesh.update()
