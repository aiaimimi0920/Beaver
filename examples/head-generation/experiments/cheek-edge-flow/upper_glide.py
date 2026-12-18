"""Share closure across the upper arch without moving the lash-side rail."""


def glide_stations(active, motion, hard, protected):
    """Stay on the seven posts of the arch, one full row clear of contact."""
    import numpy as np

    live = np.flatnonzero(motion.any(1))
    # Continue the moving wedge outward over its stationary shoulders.
    # The final four supports are on the two outermost posts.
    selected = np.r_[live, 4, 5, 9, 10, 13, 14, 0, 1, 2, 6]
    if (
        len(set(active)) != 55
        or not np.array_equal(live, [8, 12, 16, 17, 20, 21, 22, 24, 25, 26, 27])
        or (motion[live, 2] >= 0).any()
        or hard.intersection(active)
        or np.isin(active, protected).any()
    ):
        raise ValueError("Upper glide crossed a protected rail or changed blink mask")
    return selected


def glide_handles():
    """Rest and extra closure in mm, in positive-bank post order."""
    import numpy as np

    rest = [
        [0.02203668, 0.04264133, -0.08604750],
        [-0.01766092, 0.01088523, -0.04926241],
        [-0.00252202, 0.00233557, -0.00687341],
        [-0.00838393, 0.00698988, -0.00574622],
        [0.01383723, -0.00172493, 0.02293725],
        [-0.04195163, -0.00537948, -0.00277743],
        [-0.02774333, -0.01562483, 0.00357323],
        [0.00578057, 0.00143443, 0.01472667],
        [0.02452639, -0.00053388, 0.01454654],
        [-0.01193556, 0.01036619, -0.02967226],
        [0.00194087, -0.00299315, -0.00152724],
        # Stationary supports: same endpoint adjustment at every weight.
        [0.00506239, 0.01181718, -0.07066489],
        [-0.00375336, -0.00600192, -0.06323854],
        [-0.00922669, 0.02036071, -0.04838310],
        [0.00399856, 0.02156284, -0.03218239],
        [-0.00054647, 0.01083025, -0.04841234],
        [0.00061333, -0.00984129, 0.00994694],
        [-0.00408727, 0.00858525, -0.02889002],
        [-0.01449493, -0.00142526, -0.02033234],
        [0.00200402, 0.00161920, -0.00629980],
        [-0.01024158, -0.02922654, -0.02463792],
    ]
    blink = [
        [-0.04074806, -0.01586521, -0.04013889],
        [-0.04053425, -0.00467243, -0.05741296],
        [-0.01399249, 0.00652196, 0.00932511],
        [-0.03926393, 0.00052452, -0.07323646],
        [-0.03763774, -0.03913476, 0.02638352],
        [0.00219407, -0.03829420, -0.03913823],
        [-0.02933522, -0.03173109, -0.01127919],
        [-0.01384703, -0.04982818, 0.04341550],
        [0.00989544, -0.03490744, 0.00182626],
        [-0.01440068, -0.02820505, -0.02190370],
        [0.00178816, 0.00582013, -0.00609202],
    ]
    return np.array([rest, blink + [[0.0, 0.0, 0.0]] * 10])


def finish_upper_glide(data, crown, offsets, calibration, faceuv, tools):
    """Preserve painted charts and the original active set of both shape keys."""
    import numpy as np
    from semantic_eye_runtime import closure_delta

    stations, handles, controls, install = tools
    hard = set(crown["hard"])
    xyz = np.array([v.co[:] for v in data.vertices])
    faces = np.array([f.vertices[:] for f in data.polygons])
    skin = np.array([r.value == 1 for r in data.attributes["NormalRegion"].data])
    mouth = data.attributes["MouthOpenDelta"].data
    panels, updates = [], []
    change = handles()

    def lift(v):
        return np.array(
            [closure_delta(x, z + 0.021, "skin", calibration) for x, _, z in v]
        )

    for side, arch, lower, malar in zip(
        (-1, 1),
        crown["temple_arch"],
        crown["lid_junction"]["panels"],
        crown["malar_step"]["panels"],
        strict=True,
    ):
        if not side == arch["side"] == lower["side"] == malar["side"]:
            raise ValueError("Mixed upper glide banks")
        protected = np.r_[lower["active"], np.ravel(malar["cells"])]
        area = np.asarray(arch["active"])
        old = xyz[area]
        field = np.array([offsets.get(i, (0.0, 0.0, 0.0)) for i in area], float)
        field[:, 2] += lift(old)
        motion = (old + field).astype(np.float32).astype(float) - old
        selected = stations(area, motion, hard, protected)
        ids = area[selected]
        mask = np.isin(faces, ids).any(1)
        if (
            mask.sum() != 64
            or not skin[mask].all()
            or hard.intersection(faces[mask].flat)
            or (side * xyz[faces[mask], 0] <= 0).any()
        ):
            raise ValueError("Upper glide left the active skin")
        rest, shifts, delta = controls(
            old * 1000, motion * 1000, selected, change, [side, 1, 1], lift, upper=True
        )
        speech = np.array([mouth[i].vector[:] for i in ids])
        base = (rest - xyz[ids]) * 1000
        if (
            np.linalg.norm(base, axis=1).max() >= 0.125
            or np.linalg.norm(delta, axis=1).max() >= 0.125
            or np.linalg.norm(base + delta, axis=1).max() >= 0.14
            or any(
                not np.array_equal((p + speech).astype(np.float32), p)
                for p in (xyz[ids], rest)
            )
        ):
            raise ValueError("Unstable upper glide")
        updates.append((ids, rest, shifts))
        panels.append(
            {"side": side, "active": ids.tolist(), "key_delta_mm": delta.tolist()}
        )
    for ids, rest, shifts in updates:
        xyz[ids] = rest
        offsets.update(zip(ids.tolist(), shifts.tolist(), strict=True))
    install(data, faces, xyz, np.concatenate([r[0] for r in updates]), faceuv)
    return panels
