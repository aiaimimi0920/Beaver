"""Settle the three upper mouth tracks into the cheek without changing speech."""


def wing_stations(wing, index, cells, follow, protected):
    """Trace both directions. The fifth spoke at the far border is not a through line."""
    import numpy as np

    q = index[wing["grid"]]
    if q.shape != (5, 11) or len(set(q.flat)) != 55 or q.min() < 0:
        raise ValueError("Missing mouth wing grid")
    for line in (*q[:4], *q.T):
        if any(follow(a, b) != c for a, b, c in zip(line, line[1:], line[2:])):
            raise ValueError("Broken mouth wing crossing")
    ids = np.r_[q[0, 1:8], q[1:3, :9].ravel(), q[3, :8], q[4, :7]]
    if (
        protected.intersection(ids)
        or not set(ids) <= set(index[wing["active"]])
        or not np.array_equal(index[wing["inside"]], q[1:4, 3:8].ravel())
        or not np.array_equal(np.bincount(cells.ravel())[ids], 4 + (ids == q[4, 4]))
    ):
        raise ValueError("Changed mouth wing pole or protected support")
    return ids


def wing_handles():
    """Joint relative rest offsets (mm) in the order of the five crossing rows."""
    import numpy as np

    return np.array(
        [
            [-0.01647368, -0.01035974, 0.05070519],
            [-0.03899007, 0.00166479, 0.03257938],
            [-0.05120931, 0.00076578, 0.04529116],
            [-0.08538359, -0.04608713, 0.07200296],
            [-0.10827874, -0.0767028, 0.11360398],
            [-0.06222881, -0.06182764, 0.07126896],
            [-0.02707306, -0.0241541, 0.03679981],
            [0.00570031, 0.00151873, 0.12776648],
            [-0.04021928, -0.02224518, 0.20975663],
            [-0.01117941, -0.01381948, 0.22981222],
            [-0.00636309, -0.00913933, 0.18886915],
            [-0.11623669, -0.04447328, 0.11998176],
            [-0.16013842, -0.07141803, 0.09686474],
            [-0.12417222, -0.06049938, -0.01545956],
            [-0.02845016, -0.00113906, -0.05747707],
            [-0.01676199, -0.01233455, -0.00733204],
            [-0.02849977, -0.01485318, 0.08929041],
            [0.01496918, -0.00856189, 0.16304799],
            [-0.00896823, -0.02747261, 0.2068062],
            [-0.00371152, -0.04161149, 0.16917683],
            [-0.14153073, -0.07610017, 0.1033101],
            [-0.16327274, -0.08052218, -0.04030356],
            [-0.12779582, -0.02340058, -0.19941078],
            [-0.07725747, 0.00432959, -0.19184956],
            [-0.00754616, 0.00210553, -0.07351833],
            [-0.03505761, -0.0027141, 0.10772785],
            [0.02529968, 0.00274302, 0.19263451],
            [0.06252126, -0.01497698, 0.22515613],
            [0.03549009, -0.02709639, 0.16422287],
            [-0.15700583, -0.05983348, 0.06332219],
            [-0.05793069, -0.02496049, -0.08161815],
            [-0.00069863, 0.04396227, -0.23304799],
            [-0.05195558, 0.01317799, -0.12331679],
            [-0.04121469, 0.00251929, 0.02867393],
            [-0.02373904, 0.01920679, 0.04887528],
            [0.00774937, 0.02917582, 0.05378123],
            [-0.03691167, 0.01242035, 0.00756947],
            [-0.09944177, 0.00066038, -0.15236282],
            [-0.10334637, -0.06718224, -0.09274304],
            [-0.01743204, -0.02371289, -0.1014195],
        ]
    )


def finish_wing_turn(
    data, bands, crown, corners, offsets, calibration, faceuv, network, tools
):
    """Fit the material surface before building the three relative keys."""
    from functools import partial

    import numpy as np
    from semantic_eye_runtime import closure_delta

    routes, shape, stations, handles, paint, project, decode, quantize, calibrate = (
        tools
    )
    if "medial_fan" not in crown or "wing_turn" in crown:
        raise ValueError("Unexpected mouth wing stage")
    index = np.full(crown["source_vertices"], -1)
    live = np.delete(np.arange(len(index)), crown["retired"])
    index[live] = np.arange(len(live))
    cells, hard = np.asarray(crown["cells"]), set(crown["hard"])
    follow = routes(network(cells, hard)[0])
    xyz = np.array([v.co[:] for v in data.vertices])
    points = xyz * 1000
    faces = np.array([f.vertices[:] for f in data.polygons])
    skin = np.array([r.value == 1 for r in data.attributes["NormalRegion"].data])
    mouth = data.attributes["MouthOpenDelta"].data
    normals = decode(data, corners)
    result = corners.copy()
    panels = []
    for side, plan, lower, course in zip(
        (-1, 1),
        bands["upper_wing"],
        bands["lower_arc"],
        bands["cheek_course"],
        strict=True,
    ):
        if not side == plan["side"] == lower["side"] == course["side"]:
            raise ValueError("Mixed mouth wing banks")
        protected = hard.union(offsets, index[lower["active"]], index[course["inside"]])
        ids = stations(plan, index, cells, follow, protected)
        mask = np.isin(faces, ids).any(1)
        if not skin[mask].all() or hard.intersection(faces[mask].flat):
            raise ValueError("Mouth wing crossed a protected edge")
        old = points[ids]
        speech = np.array([mouth[i].vector[:] for i in ids]) * 1000
        if side < 0:
            first = old
        elif np.linalg.norm(first * [-1, 1, 1] - old, axis=1).max() > 0.02:
            raise ValueError("Asymmetric mouth wings")
        new = shape(old, speech, handles() * [side, 1, 1])
        lengths = np.linalg.norm(new - old, axis=1)
        if (
            not 0 < lengths.min() <= lengths.max() < 0.25
            or not (side * new[:, 0] > 0).all()
            or any(
                closure_delta(x, z + 0.021, "skin", calibration)
                for x, _, z in np.vstack((old, new)) / 1000
            )
        ):
            raise ValueError("Unstable mouth wing support")
        paint(
            data,
            result,
            normals,
            faces,
            points,
            ids,
            new / 1000,
            side,
            project,
            faceuv,
            expected=105,
        )
        for i, coord in zip(ids, new / 1000, strict=True):
            data.vertices[i].co = coord
        panels.append(
            {"side": side, "active": ids.tolist(), "max_mm": float(lengths.max())}
        )
    data.update()
    free = np.concatenate([r["active"] for r in panels])

    def encoded(directions):
        return decode(data, directions)

    fine = partial(quantize, fine=True)
    result, quality = fine(result, faces, free, encoded)
    rim = calibrate(result, normals, faces, skin, free, hard, encoded, fine)
    crown["wing_turn"] = {"panels": panels, "shading": quality, "rim": rim}
    return result
