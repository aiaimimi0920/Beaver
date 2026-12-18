"""Install the planned anterior quads and retain the same-run fit cage, not an object."""


def install_section(shell, report):
    import bmesh
    from mathutils import Vector

    info = report["experimental_authored_jaw_junction"]
    field = info["extent"] == "field"
    grid = info["grid"]
    if field:
        from itertools import pairwise

        _, (low, mid, _), (shoulder, s, wave), (turn, lip, bridge) = grid
        cells = [
            (a[k], b[k], b[k + 1], a[k + 1])
            for a, b in pairwise(grid)
            for k in range(2)
        ]
    else:
        (low, mid, bridge), (shoulder, s, lip), (turn,) = grid
        cells = (
            (low, shoulder, s, mid),
            (mid, s, lip, bridge),
            (shoulder, turn, lip, s),
        )
    guide = shell.data
    if len(guide.vertices) != s or report["surface_subdivision_levels"] != 1:
        raise ValueError("Expected one subdivision of the sparse anterior section")
    chart = guide.copy()
    chart.name = "Anterior section editable"
    bm = bmesh.new()
    try:
        bm.from_mesh(chart)
        bm.verts.ensure_lookup_table()
        v = list(bm.verts)
        edge = bm.edges.get((v[mid], v[turn]))
        if not edge or len(edge.link_faces) != 2 or not edge.is_manifold:
            raise ValueError("Lost front support span")
        src = list(v[mid].link_faces if field else edge.link_faces)
        tag = bm.faces.layers.int["NormalRegion"]
        sizes = [3, 3, 4, 4, 4, 4] if field else [4, 4]
        if any(f[tag] != 1 for f in src) or sorted(len(f.verts) for f in src) != sizes:
            raise ValueError("Unexpected front fan")
        pos = Vector(info["support"])
        pos.z += report["head_assembly_y_offset_m"]
        support = bm.verts.new(pos, v[mid])
        v.append(support)
        uv = list(bm.loops.layers.uv.values())
        # Both removed faces belong to the same chart. Use the actual skin
        # footprint, not an unwrap of the whole object.
        samples = {
            l.vert: [l[layer].uv.copy() for layer in uv] for f in src for l in f.loops
        }
        samples[support] = [
            (u + w) * 0.5 for u, w in zip(samples[v[shoulder]], samples[v[lip]])
        ]
        delta = bm.verts.layers.float_vector["MouthOpenDelta"]
        support[delta] = (v[shoulder][delta] + v[lip][delta]) * 0.5
        if field:
            samples[support] = [
                (u + w + y) / 3
                for u, w, y in zip(
                    samples[v[shoulder]], samples[v[lip]], samples[v[wave]]
                )
            ]
            support[delta] = (v[shoulder][delta] + v[lip][delta] + v[wave][delta]) / 3
        smooth = src[0].smooth
        template = src[0].material_index
        removed = (
            [
                e
                for e in v[mid].link_edges
                if e.other_vert(v[mid]) not in (v[low], v[grid[0][1]], v[grid[1][2]])
            ]
            if field
            else [edge]
        )
        for face in src:
            bm.faces.remove(face)
        for e in removed:
            if e.link_faces:
                raise ValueError("Unexpected shared span")
            bm.edges.remove(e)
        for ids in cells:
            face = bm.faces.new([v[i] for i in ids])
            face.material_index = template
            face[tag] = 1
            face.smooth = smooth
            for loop in face.loops:
                for layer, coord in zip(uv, samples[loop.vert]):
                    loop[layer].uv = coord
        bm.faces.sort(key=lambda f: f[tag])
        bm.normal_update()
        bm.to_mesh(chart)
    finally:
        bm.free()
    chart.update()
    if (
        len(chart.polygons) != len(guide.polygons) + (0 if field else 1)
        or chart.validate()
    ):
        raise ValueError("Invalid anterior section")
    shell["section_guide"] = guide
    shell["front_surface_face_count"] += 0 if field else 1
    shell.data = chart
