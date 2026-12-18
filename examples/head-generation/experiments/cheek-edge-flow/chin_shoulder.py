"""Fit the two shoulders of the lower fan without blunting the centre crease."""


def shoulder_stations(fan, cells, follow, protected):
    """Resolve the three-way landing by its two crossing rows and its incident quads."""
    import numpy as np

    inner, rim = np.asarray(fan["inside"]), np.asarray(fan["rim"])
    if inner.shape != (33,) or rim.shape != (28,):
        raise ValueError("Missing complete chin fan")
    ids = np.r_[
        inner[[18, 19, 23, 17, 16, 20, 21, 15, 22]], rim[[7, 8, 6, 9, 5, 4, 10]]
    ]
    if len(set(ids)) != 16 or protected.intersection(ids):
        raise ValueError("Chin shoulder overlaps a protected station")
    # Do not extend through the pole as if it were an ordinary four-way knot.
    for route in (
        (10, 1, 2, 7),
        (11, 3, 2, 6),
        (4, 3, 0),
        (0, 1, 5, 15),
        (11, 9, 10),
        (9, 10, 12),
        (9, 11, 13, 14),
        (12, 5, 6),
    ):
        for i, j, k in zip(route, route[1:], route[2:]):
            if follow(ids[i], ids[j]) != ids[k]:
                raise ValueError("Broken chin shoulder crossing")
    owners = cells[np.isin(cells, ids).any(1)]
    if len(owners) != 25 or not np.array_equal(
        (owners[:, :, None] == ids).sum((0, 1)),
        [3, 4, 4, 4, 3, 4, 5, 5] + [4] * 8,
    ):
        raise ValueError("Changed chin shoulder valence")
    center = {frozenset(q) for q in owners if ids[0] in q}
    if center != {
        frozenset(ids[q]) for q in ([0, 1, 2, 3], [0, 1, 9, 10], [0, 3, 11, 9])
    }:
        raise ValueError("Unexpected chin landing")
    return ids


def shoulder_handles():
    """Joint rest displacements (mm) of nine inside and seven perimeter knots."""
    import numpy as np

    return np.array(
        [
            [0.02565620, 0.13298463, -0.17570848],
            [-0.02578737, 0.07078007, -0.10662709],
            [0.00920922, 0.10755785, -0.09652369],
            [0.22082690, 0.08918582, 0.04796281],
            [0.24138944, 0.01563642, 0.02314880],
            [-0.11003508, 0.09097501, -0.13492562],
            [-0.07466956, 0.07910647, -0.12965074],
            [0.02383213, -0.00854911, -0.10104253],
            [-0.00245082, 0.01827802, -0.08777684],
            # Continuation around the rim, not another row of the underside.
            [0.03540190, 0.12650116, -0.18114572],
            [0.06798103, 0.13744777, -0.11058718],
            [0.07708079, 0.10785806, -0.10935613],
            [-0.02283453, 0.09465250, -0.10403777],
            [0.01446594, 0.02100086, -0.01292893],
            [0.03077015, -0.01387720, -0.01949583],
            [-0.02144797, -0.01051186, -0.01980912],
        ]
    )


def finish_chin_shoulder(data, crown, offsets, calibration, faceuv, network, tools):
    """Preserve both speech endpoints' difference, the painted UVs and hard edges."""
    import numpy as np
    from semantic_eye_runtime import closure_delta

    routes, shape, stations, handles, install = tools
    cells = np.asarray(crown["cells"])
    hard = set(crown["hard"])
    follow = routes(network(cells, hard)[0])
    xyz = np.array([v.co[:] for v in data.vertices])
    faces = np.array([f.vertices[:] for f in data.polygons])
    skin = np.array([v.value == 1 for v in data.attributes["NormalRegion"].data])
    mouth = data.attributes["MouthOpenDelta"].data
    panels = []
    for side, fan, jaw in zip(
        (-1, 1), crown["chin_fan"], crown["jaw_polish"], strict=True
    ):
        if side != fan["side"] or side != jaw["side"]:
            raise ValueError("Mixed chin banks")
        protected = hard.union(
            offsets, np.ravel(jaw["grid"]), jaw["flank"], jaw["rear"], jaw["oblique"]
        )
        ids = stations(fan, cells, follow, protected)
        mask = np.isin(faces, ids).any(1)
        if (
            mask.sum() != 47
            or not skin[mask].all()
            or hard.intersection(faces[mask].flat)
        ):
            raise ValueError("Chin shoulder left the facial skin")
        old = xyz[ids] * 1000
        speech = np.array([mouth[i].vector[:] for i in ids]) * 1000
        if side < 0:
            first = old
        elif np.linalg.norm(first * [-1, 1, 1] - old, axis=1).max() > 0.02:
            raise ValueError("Asymmetric chin shoulders")
        new = shape(old, speech, handles() * [side, 1, 1])
        length = np.linalg.norm(new - old, axis=1)
        if (
            not 0 < length.min() <= length.max() < 0.25
            or not (side * new[:, 0] > 0).all()
            or any(
                closure_delta(x, z + 0.021, "skin", calibration)
                for x, _, z in np.vstack((old, new)) / 1000
            )
        ):
            raise ValueError("Unstable chin shoulder")
        xyz[ids] = new / 1000
        panels.append(
            {"side": side, "active": ids.tolist(), "max_mm": float(length.max())}
        )
    install(data, faces, xyz, np.concatenate([r["active"] for r in panels]), faceuv)
    return panels
