"""Reweave the compressed cells below the ear bridge before UV2 and normals."""


def _panel_chart(bm, region, tag):
    """Walk the old fan by face adjacency, not vertex ids or a coordinate box."""
    seams = [e for e in bm.edges if {f[region] for f in e.link_faces} == {1, tag}]
    if len(seams) != 2:
        raise ValueError("Missing or ambiguous ear bridge")
    seam = min(seams, key=lambda e: sum(v.co.z for v in e.verts))
    heel, root = sorted(seam.verts, key=lambda v: v.co.z)

    def across(x, y, prev=None):
        edge = bm.edges.get((x, y))
        (f,) = [
            f for f in edge.link_faces if f[region] == 1 and prev not in list(f.verts)
        ]
        (v,) = set(f.verts) - {x, y}
        return v

    # Follow the single open strip toward the chin and then traverse
    # the rail under the lobe to the next longitudinal cheek section.
    rim = [root, heel]
    for _ in range(4):
        (nxt,) = [
            e.other_vert(rim[-1])
            for e in rim[-1].link_edges
            if e.is_boundary
            and e.link_faces[0][region] == 1
            and e.other_vert(rim[-1]) not in rim
        ]
        rim.append(nxt)
    h, g, f, e, d, c = reversed(rim)
    upper = across(d, c)
    top = across(c, upper, d)
    high = across(top, upper, c)
    relief = across(high, upper, top)
    middle = across(high, relief, upper)
    mid = across(high, middle, relief)
    lower = across(mid, middle, high)
    low = across(mid, lower, middle)
    base = across(low, lower, mid)
    fixed = [h, g, f, e, d, c, top, high, mid, low, base]
    free = [lower, middle, upper, relief]
    src = {face for v in free for face in v.link_faces}
    if (
        len(src) != 17
        or len(set(fixed + free)) != 15
        or {v for face in src for v in face.verts} != set(fixed + free)
        or any(face[region] != 1 or len(face.verts) != 3 for face in src)
    ):
        raise ValueError("Unrecognized ear fan")
    # Retire the redundant short longitudinal interval and spend that
    # station halfway across the long span between the two inner rails.
    quads = [
        (h, g, lower, base),
        (g, f, middle, lower),
        (f, e, upper, middle),
        (d, c, top, upper),
        (lower, middle, mid, low),
        (middle, upper, high, mid),
    ]
    cells = []
    for i, (a, b, x, y) in enumerate(quads):
        if i == 4:
            cells.extend(
                [(a, b, relief), (b, x, relief), (x, y, relief), (y, a, relief)]
            )
        else:
            cells.extend([(a, b, x), (a, x, y)])
    cells.extend([(e, d, upper), (upper, top, high), (base, lower, low)])
    if tag == 147:
        cells = [t[::-1] for t in cells]
    return src, free, fixed, cells, (lower, mid)


def _panel_fit(faces, free, delta, system, region):
    import numpy as np

    edges = {
        e
        for f in faces
        for e in f.edges
        if e.is_manifold and all(t in faces or t[region] == 1 for t in e.link_faces)
    }
    outer = {v for e in edges for f in e.link_faces for v in f.verts} - set(free)
    verts = free + sorted(outer, key=lambda v: v.index)
    index = {v: i for i, v in enumerate(verts)}
    rows = []
    for e in sorted(edges, key=lambda e: sorted(v.index for v in e.verts)):
        a, b = e.verts
        c, d = [next(v for v in f.verts if v not in (a, b)) for f in e.link_faces]
        rows.append([index[v] for v in (a, b, c, d)])
    hinges = np.array(rows)
    p = np.array([tuple(v.co) for v in verts]) * 1000
    move = np.array([tuple(v[delta]) for v in verts]) * 1000
    normal = np.linalg.svd(p - p.mean(axis=0), full_matrices=False)[2][-1]
    directions = np.broadcast_to(normal, p.shape)
    n = len(free)

    def residual(offset):
        pos = p.copy()
        pos[:n] += offset[:, None] * normal
        terms = [system(q, hinges, directions) for q in (pos, pos + move)]
        return np.concatenate([a for a, _ in terms] + [0.08 * offset]), np.vstack(
            [j[:, :n] for _, j in terms] + [0.08 * np.eye(n)]
        )

    shift = np.zeros(n)
    r, j = residual(shift)
    start = float(r @ r)
    for _ in range(8):
        step = np.linalg.solve(j.T @ j, -j.T @ r)
        if max(abs(step)) < 1e-5:
            break
        trial, grad = residual(shift + step)
        if trial @ trial >= r @ r:
            break
        shift += step
        r, j = trial, grad
    for v, x in zip(free, shift, strict=True):
        v.co = tuple(np.array(v.co) + x * normal / 1000)
    return [start, float(r @ r)]


def weave_ear_panel(mesh, system, margin):
    import bmesh
    import numpy as np

    bm = bmesh.new()
    report = []
    try:
        bm.from_mesh(mesh)
        region = bm.faces.layers.int["NormalRegion"]
        delta = bm.verts.layers.float_vector["MouthOpenDelta"]
        layers = list(bm.loops.layers.uv.values())
        crease = bm.edges.layers.float.get("crease_edge")
        for tag in (147, 148):
            src, free, fixed, cells, (a, b) = _panel_chart(bm, region, tag)
            inner = {
                e
                for f in src
                for e in f.edges
                if set(e.link_faces) <= src and e.is_manifold
            }
            if any(e.seam or not e.smooth or (crease and e[crease] > 0) for e in inner):
                raise ValueError("Protected internal panel edge")

            def contour(faces):
                edges = {
                    (v, w) for face in faces for v, w in zip(face, face[1:] + face[:1])
                }
                return {(v, w) for v, w in edges if (w, v) not in edges}

            before = contour([list(f.verts) for f in src])
            if len(before) != 11 or before != contour(cells):
                raise ValueError("Changed ear-panel winding or contour")
            uv = {}
            for f in src:
                for loop in f.loops:
                    u = np.array([tuple(loop[layer].uv) for layer in layers])
                    if not np.allclose(
                        uv.setdefault(loop.vert, u), u, atol=1e-7, rtol=0
                    ):
                        raise ValueError("Internal UV seam on ear panel")
            relief = free[-1]
            relief.co = a.co.lerp(b.co, 0.5)
            relief[delta] = (a[delta] + b[delta]) * 0.5
            uv[relief] = (uv[a] + uv[b]) * 0.5
            ((smooth, material),) = {(f.smooth, f.material_index) for f in src}
            for f in sorted(src, key=lambda face: face.index):
                bm.faces.remove(f)
            for e in sorted(inner, key=lambda edge: edge.index):
                bm.edges.remove(e)
            created = []
            for tri in cells:
                f = bm.faces.new(tri)
                f.smooth, f.material_index, f[region] = smooth, material, 1
                created.append(f)
                for loop in f.loops:
                    for layer, value in zip(layers, uv[loop.vert], strict=True):
                        loop[layer].uv = value
            cost = _panel_fit(created, free, delta, system, region)
            bm.normal_update()
            floor = margin(cells, delta)
            if floor < 0.95 or any(
                f.normal.x * (1 if tag == 148 else -1) <= 0 for f in created
            ):
                raise ValueError("Unstable lobe panel")
            report.append(
                {
                    "tag": tag,
                    "free": [v.index for v in free],
                    "rim": [v.index for v in fixed],
                    "cost": cost,
                    "area_floor": floor,
                }
            )
        bm.to_mesh(mesh)
    finally:
        bm.free()
    mesh.update()
    return report
