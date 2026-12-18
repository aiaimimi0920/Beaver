"""Complete the static malar-to-ear crossing without cutting the adjacent crease."""


def crossing_cell(panel, side, hard, fragments):
    """Enter the three-triangle fan through the old malar step's pinned edge."""
    import numpy as np

    rim = panel["rim"]
    if side not in (-1, 1) or side != panel["side"] or len(rim) != 11:
        raise ValueError("Unknown lateral malar bank")
    v, u = rim[-1], rim[0]
    matches = [tri for tri in fragments if v in tri and u in tri]
    if len(matches) != 1 or matches[0].shape != (3, 3):
        raise ValueError("Missing or ambiguous malar fan")
    faces = matches[0][:, ::side]

    def across(i, j):
        row, col = np.where((faces == i) & (np.roll(faces, -1, axis=1) == j))
        if len(row) != 1:
            raise ValueError("Broken malar fan winding")
        return faces[row[0], (col[0] + 2) % 3]

    # Keep (v, u, x) as the terminal triangle. Only the other two
    # sectors share the x-z diagonal; it must not become a through edge.
    x = across(v, u)
    z = across(v, x)
    y = across(z, x)
    if len({u, v, x, y, z}) != 5 or hard.intersection(faces.flat) != {v, u}:
        raise ValueError("Changed malar crease or overlapping sector")
    return np.array([v, x, y, z])[::side]


def crossing_stations(cell, side, cells, follow, hard):
    """Recover the two transverse lines and the six-point vertical from their crossings."""
    import numpy as np

    v, x, y, z = cell[::side]
    low, high = follow(z, y), follow(y, z)
    back, rear = follow(x, y), follow(v, z)
    (foot,) = cells[np.isin(cells, [x, y, low]).sum(1) == 3]
    (near,) = set(foot) - {x, y, low}
    below, above = follow(y, low), follow(z, high)
    lower, upper = follow(near, low), follow(back, rear)
    ids = np.array([x, y, z, low, high, back, rear, near, below, above, lower, upper])
    if (
        len(set(ids)) != 12
        or hard.intersection(ids)
        or v not in hard
        or follow(lower, back) != rear
        or follow(high, z) != y
        or follow(upper, rear) != back
        or not np.array_equal((cells[:, :, None] == ids).sum((0, 1)), [3] + [4] * 11)
    ):
        raise ValueError("Incomplete lateral malar crossing")
    return ids


def crossing_handles():
    """Joint fit on both banks, in mm relative to each bank's own undeformed skin."""
    import numpy as np

    # Open corner, two crossings, vertical neighbours, two rear tangents,
    # front foot, vertical supports and two outer supports, in chart order.
    return np.array(
        [
            [-0.178447085, -1.587992609, -0.117354393],
            [-0.137672528, -1.196594172, -0.071784461],
            [-0.037563869, -0.198692761, -0.016254416],
            [-0.077990784, -0.360048889, -0.121087486],
            [0.065217970, -0.226077417, 0.257863847],
            [-0.020553651, 0.111398902, -0.036339713],
            [-0.053232395, -0.212323569, -0.066341197],
            [-0.087293247, -0.655142838, -0.085263607],
            [-0.001691951, 0.066092390, 0.010730645],
            [0.034048980, -0.092090815, 0.147514374],
            [-0.019521897, 0.050132704, -0.083864153],
            [0.130110016, -0.074903729, 0.492711455],
        ]
    )


def finish_malar_crossing(
    data, crown, corners, offsets, calibration, faceuv, network, tools
):
    """Claim two existing cuts per side, then resample the stationary support."""
    from functools import partial

    import numpy as np
    from semantic_eye_runtime import closure_delta

    (
        unclaimed,
        routes,
        find,
        stations,
        handles,
        paint,
        project,
        decode,
        quantize,
        rim,
    ) = tools
    if data.shape_keys or "chin_roll" not in crown or "malar_crossing" in crown:
        raise ValueError("Expected finished chin before lateral crossing")
    faces = np.array([p.vertices[:] for p in data.polygons])
    skin = np.array([r.value == 1 for r in data.attributes["NormalRegion"].data])
    old, hard = crown["cells"], set(crown["hard"])
    tri = faces[skin]
    fragments = [tri[list(group)] for group in unclaimed(tri, old)[0]]
    additions = [
        find(row, side, hard, fragments)
        for row, side in zip(crown["malar_step"]["panels"], (-1, 1), strict=True)
    ]
    cells = np.vstack([old, *additions])
    before, _ = network(old, hard)
    paths, pairs = network(cells, hard)
    if (
        len(paths) != len(before) + 8
        or len(pairs) != crown["coupled"] + 10
        or not set(before) <= set(paths)
    ):
        raise ValueError("Lost a through station at the malar crossing")
    follow = routes(paths)
    xyz = np.array([v.co[:] for v in data.vertices])
    motion = data.attributes["MouthOpenDelta"].data
    normals = decode(data, corners)
    result = corners.copy()
    panels, anchors = [], set()
    coords = xyz.copy()

    def transfer(points, source, samples, side):
        # This bank is almost edge-on in the frontal projection. Transfer
        # lighting and both authored UVs through the same side-view donor.
        donor, weights = project(points, source, samples)
        gap = samples - np.einsum("ij,ijk->ik", weights, points[donor])
        if not np.all(abs(gap[:, 0]) < 0.025):
            raise ValueError("Malar crossing left its support surface")
        return donor, weights, np.linalg.norm(gap[:, 1:], axis=1)

    for side, cell in zip((-1, 1), additions, strict=True):
        ids = stations(cell, side, cells, follow, hard)
        mask = np.isin(faces, ids).any(1)
        bank = np.unique(faces[mask])
        locked = hard.intersection(bank)
        if (
            len(bank) != 29
            or len(locked) != 5
            or not skin[mask].all()
            or (xyz[bank, 0] * side <= 0).any()
        ):
            raise ValueError("Changed malar support")
        anchors.update(locked)
        if side < 0:
            mirrored = xyz[ids] * [-1, 1, 1]
        elif np.linalg.norm(xyz[ids] - mirrored, axis=1).max() > 0.00005:
            raise ValueError("Mismatched malar banks")
        coords[ids] = ((xyz[ids] * 1000 + handles() * [side, 1, 1]) / 1000).astype(
            np.float32
        )
        # The speech field has a sub-ULP tail here. At both positions, check
        # the stored key endpoints, including the blink field's residual.
        speech = np.array([motion[i].vector[:] for i in bank])
        for pos in (xyz[bank], coords[bank]):
            blink = np.array([offsets.get(i, (0.0, 0.0, 0.0)) for i in bank], float)
            blink[:, 2] += [
                closure_delta(x, z + 0.021, "skin", calibration) for x, _, z in pos
            ]
            if any(
                not np.array_equal((pos + shift).astype(np.float32), pos)
                for shift in (speech, blink)
            ):
                raise ValueError("Malar crossing entered an active shape key")
        paint(
            data,
            result,
            normals,
            faces,
            xyz * 1000,
            ids,
            coords[ids],
            side,
            transfer,
            faceuv,
            expected=39,
            max_chord=0.012,
        )
        panels.append({"side": side, "cell": cell.tolist(), "active": ids.tolist()})

    free = np.concatenate([p["active"] for p in panels])
    for i in free:
        data.vertices[i].co = coords[i]
    data.update()
    encoded = partial(decode, data)
    fine = partial(quantize, fine=True)
    result, quality = fine(result, faces, free, encoded)
    border = rim(
        result, normals, faces, skin, free, hard, encoded, fine, anchors=anchors
    )
    crown.update(cells=cells.tolist(), paths=len(paths), coupled=len(pairs))
    crown["malar_crossing"] = {"panels": panels, "shading": quality, "rim": border}
    return result
