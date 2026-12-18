"""Use the long contour rail rather than a transverse cut on the jaw return."""


def jaw_split(q, cells, faces):
    """Find the saddle between the two jaw supports; never reroute a quad edge."""
    import numpy as np

    (cell,) = cells[np.isin(cells, q).all(1)]
    if len(set(q)) != 4 or set(cell[::2]) not in (set(q[::2]), set(q[1::2])):
        raise ValueError("Invalid jaw return cell")
    where = np.flatnonzero(np.isin(faces, q).all(1))
    if len(where) != 2 or set.intersection(*map(set, faces[where])) != set(q[1::2]):
        raise ValueError("Expected transverse jaw cut")
    if (np.isin(faces, q[::2]).sum(1) > 1).any():
        raise ValueError("Jaw diagonal already in use")
    # Keep one triangle in each original slot, including on the mirrored bank.
    # Blender anchors a split-normal space on the first incident face.
    (start,) = np.flatnonzero(np.isin(faces[where[0]], q[::2]))
    a, left, right = np.roll(faces[where[0]], -start)
    (b,) = set(q[::2]) - {a}
    return where, np.array([[a, left, b], [a, b, right]])


def finish_jaw_diagonal(data, crown, normals, install, split):
    """Re-cut the opposing saddles before split normals and expression keys."""
    import bmesh
    import numpy as np

    cells = np.array(crown["cells"])
    faces = np.array([p.vertices[:] for p in data.polygons])
    order = faces.copy()
    result = list(normals)
    receipts = []
    bm = bmesh.new()
    try:
        bm.from_mesh(data)
        bm.faces.index_update()
        bm.verts.index_update()
        vertices = list(bm.verts)
        layers = list(bm.loops.layers.uv.values())
        region = bm.faces.layers.int["NormalRegion"]
        delta = bm.verts.layers.float_vector["MouthOpenDelta"]
        # The old cut runs across the silhouette as the head turns. The
        # returning underside has the same issue for the opposite yaw.
        plans = []
        for panel, sole in zip(crown["jaw_envelope"], crown["chin_sole"], strict=True):
            side = panel["side"]
            if sole["side"] != side:
                raise ValueError("Mixed jaw banks")
            plans.append((side, 1, np.array(panel["flank"])[[2, 3, 5, 7]]))
            back, rear = np.array(panel["grid"])[-2:, -1]
            plans.append((side, 2, np.array([back, rear, *sole["rim"][2:0:-1]])))
        for side, tag, q in plans:
            where, target = split(q, cells, faces)
            if any(set(q).intersection(r["cell"]) for r in receipts) or set(
                q
            ).intersection(crown["hard"]):
                raise ValueError("Protected jaw support")
            directions = {}
            for slot in where:
                for j, i in enumerate(faces[slot]):
                    n = normals[3 * slot + j]
                    if not np.allclose(
                        directions.setdefault(i, n), n, rtol=0, atol=1e-5
                    ):
                        raise ValueError("Split jaw lighting")
            install(
                bm,
                vertices,
                region,
                delta,
                layers,
                faces[where],
                target,
                np.empty(0, dtype=int),
                q,
                lambda uv, tri: ((), (), ()),
                skin_tag=tag,
            )
            for slot, ids in zip(where, target, strict=True):
                face = bm.faces.get([vertices[i] for i in ids])
                if face is None or [v.index for v in face.verts] != ids.tolist():
                    raise ValueError("Mismatched jaw winding")
                face.index = int(slot)
                order[slot] = ids
                result[3 * slot : 3 * slot + 3] = [directions[i] for i in ids]
            receipts.append(
                {
                    "side": side,
                    "region": tag,
                    "cell": q.tolist(),
                    "slots": where.tolist(),
                }
            )
        if [r["side"] for r in receipts] != [-1, -1, 1, 1]:
            raise ValueError("Missing opposite jaw bank")
        bm.faces.sort(key=lambda f: f.index)
        bm.to_mesh(data)
        data.update()
        if not np.array_equal(order, [p.vertices[:] for p in data.polygons]):
            raise ValueError("Unexpected jaw export permutation")
    finally:
        bm.free()
    crown["jaw_diagonal"] = receipts
    return result
