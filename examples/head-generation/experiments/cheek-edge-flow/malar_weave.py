"""Rejoin the broken malar rails before building the absolute blink endpoints."""


def finish_malar_weave(
    data, crown, corners, offsets, calibration, faceuv, network, tools
):
    from functools import partial

    import bmesh
    import numpy as np
    from semantic_eye_runtime import closure_delta

    (
        routes,
        shape,
        chart,
        handles,
        endpoints,
        split,
        paint,
        project,
        decode,
        quantize,
        calibrate,
        install,
    ) = tools
    if data.shape_keys or "upper_relay" not in crown or "malar_weave" in crown:
        raise ValueError("Expected the finished lid banks before shape keys")
    cells = np.asarray(crown["cells"])
    hard = set(crown["hard"])
    paths, _ = network(cells, hard)
    follow = routes(paths)
    xyz = np.array([v.co[:] for v in data.vertices])
    faces = np.array([p.vertices[:] for p in data.polygons])
    skin = np.array([v.value == 1 for v in data.attributes["NormalRegion"].data])
    mouth = data.attributes["MouthOpenDelta"].data
    normals = decode(data, corners)
    order, result = faces.copy(), corners.copy()
    plans, panels = [], []
    anchors = set()

    def lift(points):
        return np.array(
            [closure_delta(x, z + 0.021, "skin", calibration) for x, _, z in points]
        )

    for side, row in zip((-1, 1), crown["lid_junction"]["panels"], strict=True):
        if row["side"] != side:
            raise ValueError("Mixed malar banks")
        plans.append(chart(row["active"], side, cells, faces, hard, follow, split))
    free = np.concatenate([p.active for p in plans])
    if len(set(free)) != 56 or len({p.removed for p in plans}) != 2:
        raise ValueError("Overlapping malar disks")

    for side, plan, other in zip((-1, 1), plans, plans[::-1], strict=True):
        ids = plan.active
        mask = np.isin(faces, ids).any(1)
        rim = np.setdiff1d(faces[mask], ids)
        locked = hard.intersection(rim)
        if (
            len(rim) != 24
            or len(locked) != 4
            or not plan.protected <= locked
            or not skin[mask].all()
            or not mask[plan.slots].all()
            or (xyz[faces[mask], 0] * side <= 0).any()
        ):
            raise ValueError("Changed malar support ring")
        anchors.update(locked)
        speech = np.array([mouth[i].vector[:] for i in ids])
        local = np.array([offsets.get(i, (0.0, 0.0, 0.0)) for i in ids])
        coords, shift, delta = endpoints(
            xyz[ids], xyz[other.active], speech, local, side, handles(), lift, shape
        )
        # The last two samples slide across the old chart, so compare their
        # lighting to the surface at the new location, not to the old slot.
        paint(
            data,
            result,
            normals,
            faces,
            xyz * 1000,
            ids,
            coords,
            side,
            project,
            faceuv,
            expected=78,
            max_chord=0.17,
        )
        for i, p in zip(ids, coords, strict=True):
            data.vertices[i].co = p
        offsets.update(zip(ids.tolist(), shift.tolist(), strict=True))
        order[plan.slots] = plan.cuts
        panels.append(
            {
                "side": side,
                "active": ids.tolist(),
                "rim": plan.rim.tolist(),
                "neighbor": plan.neighbor.tolist(),
                "removed": plan.removed,
                "cells": plan.woven.tolist(),
                "slots": plan.slots.tolist(),
                "key_delta_mm": delta.tolist(),
                "max_rest_mm": float(
                    np.linalg.norm((coords - xyz[ids]) * 1000, axis=1).max()
                ),
            }
        )

    # The old octagon and the adjacent diagonal form one ten-corner disk.
    # Leave the other 70 triangles in each transfer stencil untouched.
    bm = bmesh.new()
    try:
        bm.from_mesh(data)
        bm.verts.index_update()
        bm.faces.index_update()
        vertices = list(bm.verts)
        region = bm.faces.layers.int["NormalRegion"]
        motion = bm.verts.layers.float_vector["MouthOpenDelta"]
        layers = list(bm.loops.layers.uv.values())
        for plan in plans:
            ring = np.union1d(plan.rim, plan.neighbor)
            slots = np.flatnonzero(np.isin(faces, ring).all(1))
            if len(slots) != 8 or not set(plan.slots) <= set(slots):
                raise ValueError("Unknown malar disk boundary")
            install(
                bm,
                vertices,
                region,
                motion,
                layers,
                faces[slots],
                order[slots],
                np.empty(0, dtype=int),
                ring,
                lambda uv, tri: ((), (), ()),
                keep_matching=True,
            )
            # Map both the requested and the previously decoded normal by
            # corner identity before scoring a changed split-normal frame.
            lookup = {}
            for k in slots:
                for j, v in enumerate(faces[k]):
                    i = 3 * k + j
                    lookup[v] = result[i], normals[i].copy()
            for k in plan.slots:
                tri = order[k]
                face = bm.faces.get([vertices[i] for i in tri])
                if face is None or [v.index for v in face.verts] != tri.tolist():
                    raise ValueError("Changed malar winding")
                face.index = int(k)
                for j, v in enumerate(tri):
                    result[3 * k + j], normals[3 * k + j] = lookup[v]
        bm.faces.sort(key=lambda f: f.index)
        bm.to_mesh(data)
        data.update()
        if not np.array_equal(order, [p.vertices[:] for p in data.polygons]):
            raise ValueError("Malar weave changed face order")
    finally:
        bm.free()

    def encoded(directions):
        return decode(data, directions)

    fine = partial(quantize, fine=True)
    result, quality = fine(result, order, free, encoded)
    rim = calibrate(
        result, normals, order, skin, free, hard, encoded, fine, anchors=anchors
    )
    woven = cells.tolist()
    for plan in sorted(plans, key=lambda p: p.removed, reverse=True):
        woven[plan.removed : plan.removed + 1] = plan.woven.tolist()
    updated, pairs = network(woven, hard)
    if len(updated) != len(paths) + 20 or not set(paths) <= set(updated):
        raise ValueError("Malar weave displaced an existing through station")
    crown.update(cells=woven, paths=len(updated), coupled=len(pairs))
    crown["malar_weave"] = {"panels": panels, "shading": quality, "rim": rim}
    return result
