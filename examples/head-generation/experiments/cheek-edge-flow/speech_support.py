"""Preserve the volume of the lip support as it rolls under the aperture."""


def _speech_solve(p, q, hinges, faces, n, field_system, roll=False):
    import numpy as np

    base = q.copy()
    depth = np.broadcast_to([0.0, 1.0, 0.0], p.shape)
    height = np.broadcast_to([0.0, 0.0, 1.0], p.shape)
    neutral = field_system(p, hinges, depth)[0]
    shoulder = 1.5 * np.percentile(abs(neutral), 90)
    samples = ((0.125, 0.35), (0.375, 0.55), (0.625, 0.7), (1.0, 1.0))
    release = {}
    for t, _ in samples:
        original = abs(field_system(p + t * (base - p), hinges, depth)[0])
        weight = np.clip((original - 0.6 * shoulder) / (0.4 * shoulder), 0, 1)
        release[t] = original if roll else np.minimum(shoulder, original), weight / t
    a, b, c = np.moveaxis(p[faces], 1, 0)
    norm = np.cross(b - a, c - a)
    norm /= np.sum(norm**2, axis=1)[:, None]

    def facing(pos):
        a, b, c = np.moveaxis(pos[faces], 1, 0)
        normal = np.cross(b - a, c - a)
        scale = np.linalg.norm(normal, axis=1)[:, None]
        unit = normal / scale
        dot = (unit * axis).sum(axis=1)
        return dot, (axis - dot[:, None] * unit) / scale

    if roll:
        # Bound material rotation as well as fold angles. The two measures
        # can move in opposite directions during compression.
        axis = norm / np.linalg.norm(norm, axis=1)[:, None]
        target = np.minimum(0.994, 0.85 * facing(base)[0] + 0.15)

    def system(q):
        # Work in mm. Keep a soft prior on the authored movement and the
        # neutral hinge profile, relaxing the latter as the lip stretches.
        residual = [0.24 * (q - base)[:n, 1:].T.ravel()]
        jacobian = [0.24 * np.eye(2 * n)]
        for t, w in samples:
            posed = p + t * (q - p)
            ang, g = field_system(posed, hinges, depth)
            _, h = field_system(posed, hinges, height)
            residual.append(w * (ang - neutral * (1 - 0.28 * t)))
            gradient = t * np.c_[g[:, :n], h[:, :n]]
            jacobian.append(w * gradient)
            # At the corners some creases already unwind on opening.
            # Penalize excess bend per unit travel so that late poses
            # cannot dominate the initial release. Keep a full-open cap.
            limit, weight = release[t]
            if roll:
                # Preserve the release of individual high-curvature edges.
                bound = np.maximum(np.percentile(limit, 90) - 0.03, limit - 0.022 * t)
                over = abs(ang) > bound
                residual.append(5 / t * (abs(ang[over]) - bound[over]))
                jacobian.append(5 / t * np.sign(ang[over])[:, None] * gradient[over])
            active = (abs(ang) > limit) & (weight > 0)
            if t == 1:
                steep = abs(ang) > shoulder
                residual.append(ang[steep] - np.sign(ang[steep]) * shoulder)
                jacobian.append(gradient[steep])
            residual.append(
                weight[active] * (ang[active] - np.sign(ang[active]) * limit[active])
            )
            jacobian.append(weight[active, None] * gradient[active])
        # Log strain gives a compressed triangle progressively more weight
        # than a stretched one. Its gradient includes both free axes.
        a, b, c = np.moveaxis(q[faces], 1, 0)
        ratio = np.sum(np.cross(b - a, c - a) * norm, axis=1)
        if ratio.min() <= 0:
            return None
        J = np.zeros((len(a), len(p), 2))
        if roll:
            dot, grad = facing(q)
            steep = dot < target
            J[np.arange(len(a))[:, None], faces] = np.cross(
                np.stack((b - c, c - a, a - b), axis=1), grad[:, None, :]
            )[:, :, 1:]
            residual.append(9 * (dot[steep] - target[steep]))
            jacobian.append(9 * np.c_[J[:, :n, 0], J[:, :n, 1]][steep])
        J[np.arange(len(a))[:, None], faces] = np.cross(
            np.stack((b - c, c - a, a - b), axis=1), norm[:, None, :]
        )[:, :, 1:]
        if roll:
            small = ratio < 0.49
            residual.append(20 * (ratio[small] - 0.49))
            jacobian.append(20 * np.c_[J[:, :n, 0], J[:, :n, 1]][small])
        residual.append(0.23 * np.log(ratio))
        jacobian.append(0.23 * np.c_[J[:, :n, 0], J[:, :n, 1]] / ratio[:, None])
        return np.concatenate(residual), np.vstack(jacobian)

    state = system(q)
    if state is None:
        raise ValueError("Invalid input lip deformation")
    for _ in range(10):
        res, A = state
        step = np.linalg.solve(A.T @ A, -A.T @ res)
        if np.max(abs(step)) < 1e-4:
            break
        for scale in (1, 0.5, 0.25, 0.125):
            test = q.copy()
            test[:n, 1:] += scale * step.reshape(2, -1).T
            result = system(test)
            if result and result[0] @ result[0] < res @ res:
                q, state = test, result
                break
        else:
            break
    return q


def _tongue_caps(bm, region):
    uv = bm.loops.layers.uv["UVMap"]
    tongue = [f for f in bm.faces if f[region] == 11]
    caps = [
        f
        for f in tongue
        if abs(f.normal.z) > 0.999999 and len({v.co.z for v in f.verts}) == 1
    ]
    if len(caps) != 28:
        raise ValueError("Expected two planar tongue caps")
    # Use the same solid swatch, splitting only the two planar ends.
    coords = [loop[uv].uv.copy() for f in tongue for loop in f.loops]
    u, v = [(min(x) + max(x)) * 0.5 for x in zip(*coords)]
    for sign in (-1, 1):
        faces = [f for f in caps if f.normal.z * sign > 0]
        ring = {w for f in faces for w in f.verts}
        if len(ring) != 16 or len(faces) != 14:
            raise ValueError("Unexpected tongue pole")
        x, y = [(min(a) + max(a)) * 0.5 for a in zip(*(w.co.xy for w in ring))]
        radius = max(((w.co.x - x) ** 2 + (w.co.y - y) ** 2) ** 0.5 for w in ring)
        for f in faces:
            for loop in f.loops:
                pt = loop.vert.co
                loop[uv].uv = (
                    u + 0.0004 * (pt.x - x) / radius,
                    v + sign * (0.0003 + 0.00029 * (pt.y - y) / radius),
                )
    return len(caps)


def support_speech(mesh, field_system, margin, roll=False):
    import bmesh
    import numpy as np

    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bm.normal_update()
        region = bm.faces.layers.int["NormalRegion"]
        delta = bm.verts.layers.float_vector["MouthOpenDelta"]
        lip = {v for v in bm.verts if {f[region] for f in v.link_faces} == {1, 10}}
        if len(lip) != 60:
            raise ValueError("Expected a complete lip aperture")
        width = max(abs(v.co.x) for v in lip)
        top = min(v.co.z for v in lip)
        travel = min(v[delta].z for v in lip)
        # The corner fans mediate the opposite upper and lower lip motion.
        # Keep their early opening trajectory instead of pulling on the upper lip.
        corners = [max(lip, key=lambda v: side * v.co.x) for side in (-1, 1)]
        pinned = {v for c in corners for f in c.link_faces for v in f.verts}

        def eligible(v):
            return (
                abs(v.co.x) < 1.45 * width
                and (abs(v.co.x) > 1e-7 or (roll and v.co.z > 1.549))
                and v not in pinned
                and top - 1.4 * width < v.co.z < top
                and v[delta].z < travel / 6
                and all(f[region] == 1 for f in v.link_faces)
                and all(e.is_manifold for e in v.link_edges)
            )

        active = set()
        front = lip
        while front:
            front = {e.other_vert(v) for v in front for e in v.link_edges}
            front = {v for v in front - active if eligible(v)}
            active.update(front)
        free = sorted(active, key=lambda v: v.index)
        faces = sorted({f for v in free for f in v.link_faces}, key=lambda f: f.index)
        hinges = sorted(
            {
                e
                for f in faces
                for e in f.edges
                if e.is_manifold
                and all(g[region] == 1 for g in e.link_faces)
                and any(abs(v.co.x) > 1e-7 for v in e.verts)
            },
            key=lambda e: e.index,
        )
        fixed = {v for e in hinges for f in e.link_faces for v in f.verts} - active
        ordered = free + sorted(fixed, key=lambda v: v.index)
        ids = {v: i for i, v in enumerate(ordered)}
        rows = []
        for e in hinges:
            ends = [next(v for v in f.verts if v not in e.verts) for f in e.link_faces]
            rows.append([ids[v] for v in [*e.verts, *ends]])
        p = np.array([tuple(v.co) for v in ordered]) * 1000
        q = p + np.array([tuple(v[delta]) for v in ordered]) * 1000
        tri = np.array([[ids[v] for v in f.verts] for f in faces])
        solved = _speech_solve(p, q, np.array(rows), tri, len(free), field_system, roll)
        triangles = [f.verts for f in faces]
        floor = margin(triangles, delta)
        for i, v in enumerate(free):
            v[delta] = (solved[i] - p[i]) / 1000
        result = margin(triangles, delta)
        if not result > floor > 0:
            raise ValueError(f"Lost lip support: {floor} -> {result}")
        caps = 0 if roll else _tongue_caps(bm, region)
        bm.to_mesh(mesh)
        return {
            "support": len(free),
            "faces": len(faces),
            "floor": [floor, result],
            "caps": caps,
            "mm": float(np.max(np.linalg.norm(solved - q, axis=1))),
        }
    finally:
        bm.free()
        mesh.update()
