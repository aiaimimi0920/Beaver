"""Ease the four front columns into the underside while keeping the tip and outer hinge fixed."""


def roll_stations(jaw, fan, cells, follow, protected):
    """Recover the front from opposite edges, including the pinned shoulder hinge."""
    import numpy as np

    grid = np.asarray(jaw["grid"])
    rim = np.asarray(fan["rim"])
    if grid.shape != (4, 4) or rim.shape != (28,) or jaw["side"] != fan["side"]:
        raise ValueError("Incomplete chin roll chart")
    near = [follow(j, i) for i, j in grid[:2].T]
    top = [follow(i, j) for i, j in zip(grid[0], near, strict=True)]
    if top != rim[2:6].tolist():
        raise ValueError("Chin roll missed the lower fan")
    rows = np.vstack((top, near, grid))
    if np.unique(rows).size != rows.size:
        raise ValueError("Overlapping chin roll rails")
    for row in (*rows, *rows.T):
        for i, j, k in zip(row, row[1:], row[2:]):
            if follow(i, j) != k:
                raise ValueError("Broken chin roll crossing")
    # The outer end of the near row also drives the hinge at the three-way
    # landing. Leave it fixed instead of pulling the shoulder around the tip.
    ids = np.r_[near[:3], grid.ravel(), top[0]]
    if protected.intersection(ids):
        raise ValueError("Protected chin roll station")
    owners = cells[np.isin(cells, ids).any(1)]
    if len(owners) != 32 or not np.array_equal(
        (owners[:, :, None] == ids).sum((0, 1)), [4] * 18 + [5, 4]
    ):
        raise ValueError("Changed chin roll incidence")
    quads = set(map(frozenset, owners))
    for upper, lower in zip(rows, rows[1:]):
        for j in range(3):
            if frozenset((*upper[j : j + 2], *lower[j : j + 2])) not in quads:
                raise ValueError("Missing chin roll cell")
    return ids


def roll_handles():
    """Symmetric rest offsets in millimetres, not absolute vertex positions."""
    import numpy as np

    # Three near supports, the four transverse rows of the underside,
    # then the innermost station of the fan. Keep these in chart order.
    return np.array(
        [
            [0.178534955, -0.049050876, 0.120050633],
            [-0.025902985, -0.019618735, 0.054151010],
            [-0.011830909, 0.024710263, 0.009669131],
            [0.152535001, 0.073257441, -0.022755560],
            [0.062860622, 0.095760081, -0.018657051],
            [-0.001179873, 0.033565064, 0.009224779],
            [-0.002262218, 0.005530043, 0.004790529],
            [0.173184953, 0.012024475, -0.019802355],
            [0.177098738, 0.104338452, -0.016485096],
            [0.090480827, 0.088957970, 0.016903829],
            [0.016943927, 0.018957988, 0.005490336],
            [0.022430404, -0.093681831, -0.026563550],
            [-0.026863173, -0.150141148, -0.033915276],
            [-0.062330665, -0.012897945, -0.037415064],
            [-0.100124876, -0.005278136, -0.047403122],
            [0.002653605, 0.003564951, -0.015185526],
            [-0.007335929, 0.036052623, 0.009638314],
            [0.001884585, -0.036104263, -0.025063010],
            [0.005351634, 0.004069097, -0.017102970],
            [0.113496735, 0.040920044, -0.020601839],
        ]
    )


def finish_chin_roll(data, crown, offsets, calibration, faceuv, network, tools):
    """Apply both banks before shape construction; do not change relative keys."""
    import numpy as np
    from semantic_eye_runtime import closure_delta

    routes, shape, stations, handles, notch, install = tools
    if data.shape_keys or "malar_weave" not in crown or "chin_roll" in crown:
        raise ValueError("Expected the finished weave before shape keys")
    cells = np.asarray(crown["cells"])
    hard = set(crown["hard"])
    follow = routes(network(cells, hard)[0])
    xyz = np.array([v.co[:] for v in data.vertices]) * 1000
    motion = (
        np.array([v.vector[:] for v in data.attributes["MouthOpenDelta"].data]) * 1000
    )
    faces = np.array([p.vertices[:] for p in data.polygons])
    tags = np.array([r.value for r in data.attributes["NormalRegion"].data])
    panels, result = [], xyz.copy()
    protected = hard.union(offsets, *(row["active"] for row in crown["chin_shoulder"]))
    shift = handles()
    for side, jaw, fan in zip(
        (-1, 1), crown["jaw_polish"], crown["chin_fan"], strict=True
    ):
        ids = stations(jaw, fan, cells, follow, protected)
        mask = np.isin(faces, ids).any(1)
        if (
            side != jaw["side"]
            or not (side * xyz[ids, 0] > 0).all()
            or mask.sum() != 62
            or (tags[mask] == 1).sum() != 31
            or (tags[mask] == 2).sum() != 31
        ):
            raise ValueError("Changed chin roll skin banks")
        if side < 0:
            first = xyz[ids]
        elif np.linalg.norm(first * [-1, 1, 1] - xyz[ids], axis=1).max() > 0.02:
            raise ValueError("Asymmetric chin roll banks")
        result[ids] = shape(xyz[ids], motion[ids], shift * [side, 1, 1])
        travel = np.linalg.norm(result[ids] - xyz[ids], axis=1)
        if (
            not 0 < travel.min() <= travel.max() < 0.24
            or not (side * result[ids, 0] > 0).all()
            or any(
                closure_delta(x, z + 0.021, "skin", calibration)
                for p in (xyz, result)
                for x, _, z in p[ids] / 1000
            )
        ):
            raise ValueError("Unstable chin roll")
        panels.append(
            {"side": side, "active": ids.tolist(), "max_mm": float(travel.max())}
        )
    # Include every exported cut. The lower envelope can switch banks in
    # oblique views; its full projected sweep is checked on the exported mesh.
    skin = faces[np.isin(tags, (1, 2))]
    for side in (-1, 1):
        for t in (0.0, 0.5, 1.0):
            before, after = [notch(p + t * motion, skin, side) for p in (xyz, result)]
            if after < before - 1e-8:
                raise ValueError("Chin roll introduced a silhouette notch")
    ids = np.concatenate([row["active"] for row in panels])
    install(data, faces, result / 1000, ids, faceuv)
    return panels
