"""Fit one level of a quad fork inside the fixed, assembled underside collar."""


def mark_chin_fork(obj, plan):
    guide = obj["section_guide"]
    cells = plan["cells"]
    # This point is derived, not a second editable control for the same
    # surface. Reject edits rather than silently dropping them in transfer.
    links = [obj.data.vertices[row[1]].co for row in cells]
    target = (links[0] + links[1] + links[2]) / 3
    if (obj.data.vertices[plan["pivot"]].co - target).length > 1e-7:
        raise ValueError("Rebuild the derived chin junction after cage edits")
    for row in cells:
        if not any(set(f.vertices) == set(row) for f in obj.data.polygons):
            raise ValueError("Chin cage changed since planning")
    if any(a[-1] != b[1] for a, b in zip(cells, cells[1:] + cells[:1])):
        raise ValueError("Inconsistent coarse strip")
    attr = guide.attributes.new("ChinFork", "INT", "FACE")
    if attr.name != "ChinFork":
        raise ValueError("Chin fork already marked")
    for tag, row in enumerate(plan["guide"], 1):
        (face,) = [f for f in guide.polygons if sorted(f.vertices) == row]
        attr.data[face.index].value = tag


def _fork_cells(ring, free):
    center, a, b, c, *faces = free
    mids = [a, b, c, a]
    cells = []
    for j, middle in enumerate(faces):
        left, m, r, s, t = (ring[(4 * j + k) % 12] for k in range(5))
        u, v = mids[j : j + 2]
        # Four child quads per coarse face, each starting at its original
        # corner. All four boundary spans now have an interior support.
        cells.extend(
            [
                [center, u, middle, v],
                [left, m, middle, u],
                [r, s, middle, m],
                [t, v, middle, s],
            ]
        )
    return cells


def _fork_split(quads, alternate):
    import numpy as np

    q = np.array(quads)
    if alternate:
        q = np.roll(q, 1, axis=1)
    return q[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)


def _fork_orient(cells, corners):
    import numpy as np

    # In collar order (before mirroring), front and underside have
    # opposite atlas winding. Do not lose a corner's support to fix UVs.
    uv = np.array([corners[i][0] for i in range(19)])
    sign = np.repeat([1, -1, 1], 4)
    t = uv[_fork_split(cells, False)]
    area = np.linalg.det(t[:, 1:] - t[:, :1]).reshape(-1, 2)
    if (area * sign[:, None] <= 1e-12).any():
        raise ValueError("Invalid primary UV winding on chin fork")


def _fork_fit(p, motion, cells, exterior, system):
    import numpy as np

    def hinges(other):
        uses = {}
        for row in np.vstack((exterior, _fork_split(cells, other))):
            for a, b, c in zip(row, np.roll(row, 1), np.roll(row, 2)):
                uses.setdefault(tuple(sorted((a, b))), []).append(c)
        return [
            [a, b, *pair]
            for (a, b), pair in uses.items()
            if len(pair) == 2 and min(a, b, *pair) < 7
        ]

    actual, opposite = hinges(False), hinges(True)
    edges = np.array(actual + opposite)
    coeff = np.repeat([1.0, 0.8], [len(actual), len(opposite)])
    dirs = np.broadcast_to(np.eye(3)[:, None, :], (3, len(p), 3))

    # Fit the 7 internal points jointly, not a row at a time. Both
    # poses and both choices of diagonal see the very same displacement.
    def terms(t):
        pos = p.copy()
        pos[:7] += t.reshape(7, 3)
        residual, jac = [], []
        for xyz in (pos, pos + motion):
            results = [system(xyz, edges, d) for d in dirs]
            a = results[0][0]
            m = np.stack([r[1][:, :7] for r in results], axis=2).reshape(len(a), 21)
            residual.extend((coeff * a, coeff * a * a * 3))
            jac.extend((m * coeff[:, None], m * (6 * a * coeff)[:, None]))
        tether = 0.18 * np.sqrt(2)
        return np.concatenate([*residual, tether * t]), np.vstack(
            [*jac, tether * np.eye(21)]
        )

    t = np.zeros(21)
    for _ in range(16):
        y, m = terms(t)
        step = np.linalg.solve(m.T @ m, -m.T @ y)
        if abs(step).max() < 1e-5:
            break
        for h in (1, 0.5, 0.25, 0.125, 0.0625):
            z, _ = terms(t + h * step)
            if z @ z < y @ y:
                t += h * step
                break
        else:
            break
    p[:7] += t.reshape(7, 3)
    for xyz in (p, p + motion):
        q = xyz[np.array(cells)]
        e = np.roll(q, -1, axis=1) - q
        cross = np.cross(e, np.roll(e, -1, axis=1))
        if (
            np.min(np.linalg.norm(e, axis=2)) < 1.5
            or np.min((cross * cross.sum(axis=1, keepdims=True)).sum(axis=2)) <= 0
        ):
            raise ValueError("Short or concave fitted chin cell")


def _fork_side(bm, src, mark, side, system):
    import numpy as np

    region = bm.faces.layers.int["NormalRegion"]
    delta = bm.verts.layers.float_vector["MouthOpenDelta"]
    uv = list(bm.loops.layers.uv.values())
    if len(src) != 24 or any(len(f.verts) != 3 for f in src):
        raise ValueError("Unexpected chin transfer domain")
    vertices = {v for f in src for v in f.verts}

    def tags(v):
        return {f[mark] for f in v.link_faces if f in src}

    (start,) = [v for v in vertices if tags(v) == {1, 2, 3}]
    border = {}
    internal = set()
    for f in src:
        for loop in f.loops:
            if len(loop.edge.link_faces) != 2:
                raise ValueError("Unexpected open chin patch")
            if set(loop.edge.link_faces) <= set(src):
                internal.add(loop.edge)
            else:
                i, j = loop.vert, loop.link_loop_next.vert
                if side < 0:
                    i, j = j, i
                border[i] = j
    ring = [start]
    for _ in range(11):
        ring.append(border[ring[-1]])
    if border[ring[-1]] != start or len(set(ring)) != 12:
        raise ValueError("Invalid chin collar")
    ring = ring[4:] + ring[:4]
    # Walk the original front/bottom UV ridge. Keep all its split roles
    # at their original indices for downstream normal and morph drivers.
    ridge = [start]
    for _ in range(4):
        (nxt,) = [
            e.other_vert(ridge[-1])
            for e in ridge[-1].link_edges
            if e in internal
            and {f[mark] for f in e.link_faces} == {1, 2}
            and e.other_vert(ridge[-1]) not in ridge
        ]
        ridge.append(nxt)
    if ridge[-1] != ring[4]:
        raise ValueError("Lost front lip of chin fork")
    (third,) = [v for v in vertices - set(ring) if tags(v) == {2, 3}]
    center = ridge[2]
    rest = sorted(vertices - set(ring) - set(ridge) - {third}, key=lambda v: v.index)
    free = [center, third, ridge[3], ridge[1], *rest]
    if len(free) != 7 or any(set(v.link_faces) - set(src) for v in free):
        raise ValueError("Non-local chin fork")
    outer = {f for v in ring for f in v.link_faces} - set(src)
    order = (
        free
        + ring
        + sorted({v for f in outer for v in f.verts} - vertices, key=lambda v: v.index)
    )
    index = {v: i for i, v in enumerate(order)}
    exterior = [
        [index[v] for v in f.verts] for f in sorted(outer, key=lambda f: f.index)
    ]
    cells = _fork_cells(list(range(7, 19)), list(range(7)))
    lap = np.zeros((19, 19))
    for row in cells:
        for i, j in zip(row, row[1:] + row[:1]):
            lap[i, j] = lap[j, i] = -1
    lap -= np.diag(lap.sum(axis=1))
    w = np.linalg.solve(lap[:7, :7], -lap[:7, 7:])
    p = np.array([tuple(v.co) for v in order]) * 1000
    motion = np.array([tuple(v[delta]) for v in order]) * 1000
    for channel in (p, motion):
        channel[:7] = w @ channel[7:19]
    corners = {}
    for f in src:
        for loop in f.loops:
            row = np.array([tuple(loop[layer].uv) for layer in uv])
            if not np.array_equal(corners.setdefault(index[loop.vert], row), row):
                raise ValueError("Unexpected UV split inside chin fork")
    for j in (1, 4, 5, 6):
        corners[j] = np.mean([corners[i] for i in np.flatnonzero(lap[j] < 0)], axis=0)
    _fork_orient(cells, corners)
    _fork_fit(p, motion, cells, exterior, system)
    for i, v in enumerate(free):
        v.co = p[i] / 1000
        v[delta] = motion[i] / 1000
    material = src[0].material_index
    for f in src:
        bm.faces.remove(f)
    for e in sorted(internal, key=lambda e: e.index):
        bm.edges.remove(e)
    for k, row in enumerate(_fork_split(cells, False)):
        tri = row if side > 0 else row[::-1]
        f = bm.faces.new([order[j] for j in tri])
        f[region] = 1 if 8 <= k < 16 else 2
        f.smooth = True
        f.material_index = material
        for loop in f.loops:
            for layer, value in zip(uv, corners[index[loop.vert]], strict=True):
                loop[layer].uv = value
    return {
        "side": side,
        "ring": [v.index for v in ring],
        "free": [v.index for v in free],
        "cells": [[order[i].index for i in row] for row in cells],
    }


def transfer_chin_fork(mesh, system):
    import bmesh

    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        mask = bm.faces.layers.int["ChinFork"]
        stats = []
        for side in (-1, 1):
            src = [f for f in bm.faces if f[mask] and side * f.verts[0].co.x > 0]
            stats.append(_fork_side(bm, src, mask, side, system))
        bm.faces.layers.int.remove(mask)
        bm.normal_update()
        bm.to_mesh(mesh)
        mesh.update()
        return stats
    finally:
        bm.free()


def shade_chin_fork(mesh, plans, normals, sleeves=()):
    import numpy as np
    from mathutils import Vector

    # Extend the assembled collar normal field across the physical area of
    # bilinear child quads. Integrate both tangent directions at 2x2 Gauss
    # points; no export diagonal participates in the normal stencil.
    axis = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]])
    for plan in plans:
        # Both ends of the underside strip need the same derivative as
        # their neighbours. Include its four border spans, but keep the
        # front lip and the intentionally split chin ridge out of the solve.
        strip = plan["ring"][:5]
        active = plan["free"] + strip
        cells = plan["cells"]
        if sleeves:
            (sleeve,) = [p for p in sleeves if p["side"] == plan["side"]]
            # The front four quads and their hub no longer exist. Integrate
            # the real replacement quads which touch the retained underside.
            active = [i for i in active if i not in sleeve["inside"]]
            cells = (
                cells[:4]
                + cells[8:]
                + [q for q in sleeve["cells"] if set(q).intersection(active)]
            )
        inside = {i for q in cells for i in q}
        sectors = [set(q) for q in cells]
        focus = set(active)
        halo = []
        regions = mesh.attributes["NormalRegion"]
        for face in mesh.polygons:
            row = list(face.vertices)
            if not focus.intersection(row) or any(q.issuperset(row) for q in sectors):
                continue
            if len(row) != 3 or regions.data[face.index].value not in (1, 2):
                raise ValueError("Chin strip reaches outside the skin")
            halo.append(row)
        edge = {i for row in halo for i in row}
        if sleeves:
            order = active + sorted((inside | edge) - focus)
        else:
            order = active + plan["ring"][5:] + sorted(edge - inside)
        index = {v: i for i, v in enumerate(order)}
        positions = np.array([tuple(mesh.vertices[i].co) for i in order])
        energy = np.zeros((len(order), len(order)))

        def contribute(
            cell, basis, weight, *, index=index, positions=positions, energy=energy
        ):
            ids = [index[i] for i in cell]
            tangent = positions[ids].T @ basis
            metric = tangent.T @ tangent
            energy[np.ix_(ids, ids)] += (
                basis
                @ np.linalg.inv(metric)
                @ basis.T
                * np.sqrt(np.linalg.det(metric))
                * weight
            )

        for cell in cells:
            for sample in axis / np.sqrt(3):
                basis = axis * (1 + axis * sample)[:, ::-1] / 4
                contribute(cell, basis, 1)
        linear = np.array([[-1, -1], [1, 0], [0, 1]])
        for face in halo:
            contribute(face, linear, 0.5)
        n = len(active)
        boundary = np.array([tuple(normals[i]) for i in order[n:]])
        field = np.linalg.solve(energy[:n, :n], -energy[:n, n:] @ boundary)
        for i, value in zip(active, field, strict=True):
            direction = Vector(value).normalized()
            if direction.dot(normals[i]) <= 0:
                raise ValueError("Reversed chin quad normal")
            normals[i] = direction
