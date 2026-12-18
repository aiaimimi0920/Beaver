"""Join the paired triangular fans before mirror and subdivision, not their export diagonals."""


def build_surface_cage(shell):
    import bmesh

    mesh = shell.data
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        region = bm.faces.layers.int["NormalRegion"]
        delta = bm.verts.layers.float_vector["MouthOpenDelta"]
        crease = bm.edges.layers.float.get("crease_edge")
        pairs = []
        for edge in bm.edges:
            faces = list(edge.link_faces)
            if len(faces) != 2 or not all(
                len(f.verts) == 3 and f[region] == 1 for f in faces
            ):
                continue
            apex, shoulder = sorted(edge.verts, key=lambda v: -len(v.link_edges))
            if len(apex.link_edges) != 6:
                continue
            if (
                not edge.smooth
                or edge.seam
                or (crease and edge[crease])
                or any(v.is_boundary for f in faces for v in f.verts)
            ):
                raise ValueError("Protected fan at surface transition")
            pairs.append((apex, shoulder, edge))
        if not pairs or len({v for a, b, _ in pairs for v in (a, b)}) != 2 * len(pairs):
            raise ValueError("No independent paired fans")
        stats = []
        for a, b, edge in pairs:
            # The old shoulder lay almost exactly on the line between the
            # two wing corners. Lower the wings rather than pinching
            # the much narrower ring above the shoulder.
            for wing in {v for f in edge.link_faces for v in f.verts} - {a, b}:
                fraction = 0.21
                for layer in bm.loops.layers.uv.values():
                    ua, ub = (
                        {tuple(l[layer].uv) for l in v.link_loops} for v in (a, wing)
                    )
                    if len(ua) != 1 or len(ub) != 1:
                        raise ValueError("A joined fan cannot cross UV islands")
                    uv = [x + (y - x) * fraction for x, y in zip(ub.pop(), ua.pop())]
                    for loop in wing.link_loops:
                        loop[layer].uv = uv
                wing.co = wing.co.lerp(a.co, fraction)
                wing[delta] = wing[delta].lerp(a[delta], fraction)
            stats.append(
                {
                    "pair": [a.index, b.index],
                    "guide": [
                        sorted(v.index for v in f.verts) for f in edge.link_faces
                    ],
                    "wings": sorted(
                        v.index
                        for v in {v for f in edge.link_faces for v in f.verts} - {a, b}
                    ),
                }
            )
        bmesh.ops.dissolve_edges(bm, edges=[e for _, _, e in pairs], use_verts=False)
        bm.normal_update()
        for a, b, _ in pairs:
            (q,) = set(a.link_faces) & set(b.link_faces)
            if (
                len(q.verts) != 4
                or q[region] != 1
                or any(
                    (l.link_loop_next.vert.co - l.vert.co)
                    .cross(l.link_loop_prev.vert.co - l.vert.co)
                    .dot(q.normal)
                    <= 0
                    for l in q.loops
                )
            ):
                raise ValueError("Non-convex joined cage")
        bm.faces.sort(key=lambda f: f[region])
        bm.to_mesh(mesh)
        mesh.update()
        shell["front_surface_face_count"] -= len(stats)
        guide = shell["section_guide"]
        tags = guide.attributes.new("SurfaceFan", "INT", "FACE")
        for i, plan in enumerate(stats, 1):
            for ids in plan["guide"]:
                (face,) = [f for f in guide.polygons if sorted(f.vertices) == ids]
                tags.data[face.index].value = i
        return stats
    finally:
        bm.free()


def transfer_surface_cage(mesh, report, prior, chart):
    """Rebuild the four subcells only after the perimeter has consumed its guide."""
    import bmesh
    import numpy as np

    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        tags = bm.faces.layers.int["SurfaceFan"]
        region = bm.faces.layers.int["NormalRegion"]
        delta = bm.verts.layers.float_vector["MouthOpenDelta"]
        layers = list(bm.loops.layers.uv.values())
        original = list(bm.verts)
        patches = []
        for tag in range(1, len(report["surface_cage"]) + 1):
            for side in (-1, 1):
                src = [
                    f for f in bm.faces if f[tags] == tag and f.verts[0].co.x * side > 0
                ]
                if len(src) != 12 or any(f[region] != 1 for f in src):
                    raise ValueError("Missing subdivided transition fan")
                border = {}
                samples = {}
                for f in src:
                    for l in f.loops:
                        if not set(l.edge.link_faces) <= set(src):
                            border[l.vert] = l.link_loop_next.vert
                        row = np.array([tuple(l[u].uv) for u in layers])
                        if not np.array_equal(samples.setdefault(l.vert, row), row):
                            raise ValueError("UV island crosses the transition")
                ring = [min(border, key=lambda v: v.co.z)]
                for _ in range(7):
                    ring.append(border[ring[-1]])
                inner = set(samples) - set(ring)
                if (
                    len(set(ring)) != 8
                    or border[ring[-1]] != ring[0]
                    or len(inner) != 3
                ):
                    raise ValueError("Unexpected transition collar")
                center = min(
                    inner, key=lambda v: (v.co - (ring[0].co + ring[4].co) / 2).length
                )
                material = src[0].material_index
                edges = {
                    e for f in src for e in f.edges if set(e.link_faces) <= set(src)
                }
                for f in src:
                    bm.faces.remove(f)
                for edge in sorted(edges, key=lambda e: e.index):
                    bm.edges.remove(edge)
                for v in inner - {center}:
                    bm.verts.remove(v)
                # The collar already belongs to crossing rows. Start the
                # common solve from their fitted positions, not a local inset.
                center.co = np.mean([tuple(v.co) for v in ring], axis=0)
                center[delta] = np.mean([tuple(v[delta]) for v in ring], axis=0)
                samples[center] = np.mean([samples[v] for v in ring], axis=0)
                for i in range(0, 8, 2):
                    row = [ring[i], ring[i + 1], center, ring[i - 1]]
                    patches.append(row)
                    # The wings span the longer diagonal. Cut between their
                    # supports to avoid needle triangles on the return.
                    if i in (2, 6):
                        row = row[1:] + row[:1]
                    for corners in (row[:3], [row[2], row[3], row[0]]):
                        face = bm.faces.new(corners)
                        face.smooth, face.material_index, face[region] = (
                            True,
                            material,
                            1,
                        )
                        for loop in face.loops:
                            for layer, value in zip(
                                layers, samples[loop.vert], strict=True
                            ):
                                loop[layer].uv = value
        bm.faces.layers.int.remove(tags)
        bm.verts.index_update()
        report["surface_retired"] = [
            i for i, v in enumerate(original) if not v.is_valid
        ]
        if [v.index for v in original if v.is_valid] != list(range(len(bm.verts))):
            raise ValueError("Surface cage did not preserve survivor order")
        remapped = {(original[i].index, r): n for (i, r), n in prior.items()}
        prior.clear()
        prior.update(remapped)

        def reindex(row):
            row[:] = [original[i].index for i in row]

        for row in chart:
            reindex(row)
        for panel in report["ear_panel"]:
            for key in ("free", "rim"):
                reindex(panel[key])
        for plan in report["chin_fork_transfer"]:
            for row in [plan["ring"], plan["free"], *plan["cells"]]:
                reindex(row)
        for section in report["section_transfer"]:
            reindex(section["field"]["joins"])
        chart.extend([v.index for v in row] for row in patches)
        bm.normal_update()
        bm.to_mesh(mesh)
        mesh.update()
    finally:
        bm.free()
