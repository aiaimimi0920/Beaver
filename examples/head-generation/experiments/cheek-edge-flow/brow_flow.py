"""Install the staggered brow reduction on the original generated skin."""


def finish_brow_flow(
    data, crown, corners, offsets, calibration, faceuv, network, tools
):
    """Preserve every old vertex slot and every face slot outside the reduction."""
    import bmesh
    import numpy as np
    from semantic_eye_runtime import closure_delta

    chart, handles, project, decode, quantize, install = tools
    if data.shape_keys or [p["side"] for p in crown["panels"]] != [-1, 1]:
        raise ValueError("Expected both compact brow banks before the expression fit")
    points = np.array([v.co[:] for v in data.vertices])
    faces = np.array([p.vertices[:] for p in data.polygons])
    cells = np.array(crown["cells"])
    hard = set(crown["hard"])
    encoded = decode(data, corners).reshape(-1, 3, 3)
    result, order = list(corners), faces.copy()
    panels, removed, woven = [], set(), []
    active, rim = [], set()
    bm = bmesh.new()
    try:
        bm.from_mesh(data)
        bm.verts.index_update()
        bm.faces.index_update()
        vertices = list(bm.verts)
        region = bm.faces.layers.int["NormalRegion"]
        delta = bm.verts.layers.float_vector["MouthOpenDelta"]
        layers = list(bm.loops.layers.uv.values())
        uv2 = [layer.name for layer in layers].index("UV2")

        def lift(p):
            x, _, z = p
            return closure_delta(float(x), float(z) + 0.021, "skin", calibration)

        def write(plan, side):
            nonlocal order
            ids, src = plan.active, plan.before
            if hard.intersection(ids) or set(active).intersection(ids):
                raise ValueError("Brow reached a protected station")
            # Confirm the complete donor disk, not just the new diamonds,
            # stays on skin with zero displacement at both key endpoints.
            for i in np.unique(src):
                residual = np.array(offsets.get(i, (0.0, 0.0, 0.0)))
                residual[2] += lift(points[i])
                if vertices[i][delta].length or not np.array_equal(
                    (points[i] + residual).astype(np.float32), points[i]
                ):
                    raise ValueError(f"Moving source in brow disk: {i}")

            # All controls are offsets in a shallow tangent plane. Mid-edge
            # seeds and the final displacement both land on the old surface.
            mm = points * 1000
            samples, weights = project(mm, src, mm[plan.seeds].mean(axis=1))
            seeds = np.einsum("ni,nij->nj", weights, mm[samples])
            seed_ids = ids.copy()
            seed_ids[np.isin(ids, plan.added)] -= plan.added[0] - len(points)
            u, v = handles().T
            trial = np.vstack((mm, seeds))[seed_ids] + np.stack(
                (side * u / 1.045, 0.285 * u, v), axis=1
            )
            hits, w = project(mm, src, trial)
            xyz = np.einsum("ni,nij->nj", w, mm[hits])
            coords = (xyz / 1000).astype(np.float32)
            if (coords[:, 0] * side <= 0).any():
                raise ValueError("Brow crossed the center fold")
            for i, p in zip(ids.tolist(), coords, strict=True):
                value = lift(p)
                if value or i in offsets:
                    offsets[i] = (0.0, 0.0, -value)

            # A centerline vertex has two different normal fans. Read only
            # this side's loops; preserve the exact old input on its rim.
            original, field = {}, {}
            for k in np.r_[plan.drop, plan.fixed]:
                for j, i in enumerate(faces[k]):
                    n, raw = encoded[k, j], corners[3 * k + j]
                    if np.max(abs(field.setdefault(i, n) - n)) > 0.00015:
                        raise ValueError("Split encoded normals on one brow bank")
                    if not np.allclose(
                        original.setdefault(i, raw), raw, rtol=0, atol=1e-6
                    ):
                        raise ValueError("Discontinuous brow shading")
            shaded = np.array([[field[i] for i in row] for row in hits])
            new = np.einsum("ni,nij->nj", w, shaded)
            new /= np.linalg.norm(new, axis=1, keepdims=True)
            original.update(zip(ids, map(tuple, new), strict=True))

            def transfer(uv, _):
                samples = np.array([[uv[i] for i in row] for row in hits])
                maps = np.einsum("ni,nijk->njk", w, samples)
                maps[:, uv2] = [
                    faceuv(float(x), float(z) + 0.021) for x, _, z in coords
                ]
                return coords, np.zeros_like(coords), maps

            target = np.vstack((faces[plan.fixed], plan.cuts))
            install(
                bm,
                vertices,
                region,
                delta,
                layers,
                src,
                target,
                ids,
                plan.rim,
                transfer,
            )
            extra = len(plan.cuts) - len(plan.drop)
            slots = np.r_[plan.fixed, plan.drop, len(order) : len(order) + extra]
            order = np.vstack((order, plan.cuts[-extra:]))
            order[slots] = target
            result.extend([None] * (3 * extra))
            for slot, tri in zip(slots, target, strict=True):
                face = bm.faces.get([vertices[i] for i in tri])
                if face is None or [v.index for v in face.verts] != tri.tolist():
                    raise ValueError("Brow disk changed winding")
                face.index = int(slot)
                result[3 * slot : 3 * slot + 3] = [original[i] for i in tri]

            active.extend(ids.tolist())
            rim.update(plan.rim - hard)
            removed.update(plan.removed.tolist())
            woven.extend(plan.grid.tolist())
            panels.append(
                {
                    "side": side,
                    "active": ids.tolist(),
                    "appended": plan.added.tolist(),
                    "rows": [list(map(int, row)) for row in plan.rows],
                    "cells": plan.grid.tolist(),
                    "replaced_slots": plan.drop.tolist(),
                }
            )

        for panel in crown["panels"]:
            write(chart(panel, cells, faces, len(vertices)), panel["side"])
        if len(removed) != 72 or any(v.index != i for i, v in enumerate(vertices)):
            raise ValueError("Brow banks overlapped or changed vertex order")
        bm.faces.sort(key=lambda f: f.index)
        bm.to_mesh(data)
        data.update()
        if not np.array_equal(order, [p.vertices[:] for p in data.polygons]):
            raise ValueError("Unexpected brow export permutation")
    finally:
        bm.free()
    # A stationary neighbour can still acquire a different fan frame.
    # Anchor the affected smooth fans to their *decoded* previous direction,
    # never averaging the two sides of the protected center fold.
    ring = np.array(sorted(rim))
    old = np.isin(faces, ring)
    _, first, groups = np.unique(faces[old], return_index=True, return_inverse=True)
    target = encoded[old][first]
    if np.max(abs(target[groups] - encoded[old])) > 1e-6:
        raise ValueError("Split brow support outside the center fold")
    loops = np.flatnonzero(np.isin(order.ravel(), ring))
    indices = np.searchsorted(ring, order.ravel()[loops])
    error = np.zeros(len(ring))
    distance = np.linalg.norm(decode(data, result)[loops] - target[indices], axis=1)
    np.maximum.at(error, indices, distance)
    adjust = error > 0.0001
    for i, j in zip(loops, indices, strict=True):
        if adjust[j]:
            result[i] = tuple(target[j])
    result, shading = quantize(
        result, order, np.r_[active, ring[adjust]], lambda v: decode(data, v), fine=True
    )
    shading["support_fans"] = int(adjust.sum())
    final = woven + np.delete(cells, sorted(removed), axis=0).tolist()
    paths, coupled = network(final, hard)
    crown.update(cells=final, paths=len(paths), coupled=len(coupled))
    crown["brow_flow"] = {"panels": panels, "shading": shading}
    return result
