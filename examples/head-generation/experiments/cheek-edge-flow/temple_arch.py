"""Ease the temple into the brow and outer canthus without retiming the blink."""


def arch_stations(table, active, follow, hard, protected):
    """Continue four rays above the seam; leave the last canthus pivot in place."""
    import numpy as np

    grid = table[4:11, 2:6]
    if not np.array_equal(grid.ravel(), active):
        raise ValueError("Temporal arch lost its crossing")
    brow = []
    for a, b in table[7:11, 5:7]:
        c = follow(a, b)
        brow.append([b, c, follow(b, c)])
    brow = np.asarray(brow)
    # The outermost line borders the stationary brow seam. Check the
    # crossing from the interior line without walking through a hard post.
    for a, b, c, d in brow[:, :2].T:
        if follow(a, b) != c or follow(b, c) != d:
            raise ValueError("Broken brow crossing")
    corner = table[3::-1, 2:6]
    pivot = corner[3, 0]
    ids = np.r_[grid.ravel(), brow.ravel(), corner[:3].ravel(), corner[3, 1:]]
    if (
        len(set(ids)) != 55
        or pivot in ids
        or hard.intersection(ids)
        or np.isin(ids, protected).any()
    ):
        raise ValueError("Overlapping or protected arch support")
    return ids


def arch_controls():
    """Relative displacements in mm. One solve across all three adjoining charts."""
    import numpy as np

    # Seven transverse rays, including the eleven descending upper-lid handles.
    arch = [
        [-0.01723828, 0.05858341, -0.01906065],
        [-0.05159243, 0.01055766, 0.00157715],
        [0.10601419, 0.05490418, 0.07483270],
        [0.10290399, 0.11056422, 0.05827021],
        [0.01264610, 0.03052172, -0.04291565],
        [-0.04631554, 0.00414253, -0.11660007],
        [0.05697806, 0.02159420, -0.06806792],
        [0.05361551, 0.06499907, -0.10377910],
        [0.02587656, 0.01396476, -0.04733390],
        [-0.02582017, -0.01493550, -0.12015271],
        [-0.05521776, -0.12200963, 0.00856584],
        [0.00571980, -0.12736782, 0.04426855],
        [0.00513532, 0.01472280, -0.01521298],
        [-0.07620616, -0.00266520, -0.16255169],
        [-0.16737374, -0.05020327, -0.17315422],
        [-0.11469277, -0.20414852, 0.07540212],
        [0.00078343, -0.00216230, 0.00544508],
        [0.01470376, -0.02289119, -0.05447385],
        [-0.06628302, -0.00179259, -0.09214487],
        [-0.15606717, -0.07695794, 0.00225278],
        [0.00043822, -0.00191455, 0.00237247],
        [0.03349873, -0.02842870, 0.04960413],
        [0.08968210, -0.00333166, -0.01375860],
        [-0.14972543, -0.08219538, 0.05047870],
        [0.00126380, -0.01240165, 0.02003672],
        [-0.00389534, -0.03380562, 0.06309904],
        [0.05190392, -0.03708503, 0.05539991],
        [0.03683775, -0.05000785, 0.02952776],
    ]
    # Continue across the brow. Do not straighten the seam itself.
    brow = [
        [0.01143313, -0.14511507, 0.11935263],
        [0.07128919, -0.02242519, 0.14304869],
        [0.06157747, 0.01448214, -0.00468700],
        [-0.15399474, -0.12191681, 0.05048181],
        [-0.01881395, -0.08471204, 0.04811919],
        [0.00122913, -0.04044743, 0.01735994],
        [-0.11584160, -0.03879827, 0.08523524],
        [-0.01815983, 0.05693548, -0.02287604],
        [0.01574871, 0.07988840, -0.05875112],
        [0.04146707, -0.05678106, 0.06865159],
        [0.10299889, 0.02258708, -0.02600383],
        [0.09837484, 0.03376844, -0.03410849],
    ]
    # Four outer-corner returns; the fourth starts one station later.
    corner = [
        [-0.02057014, 0.01056273, -0.01751488],
        [-0.01608832, -0.03196002, 0.08518272],
        [0.12427609, 0.05503160, 0.17661701],
        [0.12366827, 0.12858462, 0.13545537],
        [-0.02664098, 0.02904752, 0.01872914],
        [-0.01463002, -0.03485167, 0.09289280],
        [0.09626615, 0.03014215, 0.16836989],
        [0.11781596, 0.09973911, 0.16062222],
        [0.00321567, 0.03063496, -0.00067967],
        [0.00675346, -0.02052100, 0.02465565],
        [-0.00026215, -0.06170359, 0.05520312],
        [0.07445158, 0.01688125, 0.07115005],
        [-0.00028917, -0.00855949, -0.00770012],
        [-0.01500083, -0.05372414, -0.00123247],
        [0.04326300, -0.01685439, -0.02272170],
    ]
    return np.array(arch + brow + corner)


def preserve_blink(old, shifts, handles, lift, shape):
    """Apply the change to *both* Blender endpoints, including zero-motion skin."""
    import numpy as np

    before = np.array(shifts, dtype=float)
    before[:, 2] += lift(old)
    motion = (old + before).astype(np.float32).astype(float) - old
    new = shape(old * 1000, motion * 1000, handles) / 1000
    new = new.astype(np.float32).astype(float)
    after = motion.copy()
    after[:, 2] -= lift(new)
    check = after.copy()
    check[:, 2] += lift(new)
    if not np.array_equal((new + check).astype(np.float32).astype(float) - new, motion):
        raise ValueError("Blink displacement changed on an arch station")
    return new, after, motion


def finish_temple_arch(
    data, bands, crown, offsets, calibration, faceuv, network, tools
):
    """Install on the compact skin before the shape builder; no change to lashes or lips."""
    import numpy as np
    from semantic_eye_runtime import closure_delta

    routes, shape, chart, stations, controls, preserve, install = tools
    hard = set(crown["hard"])
    follow = routes(network(crown["cells"], hard)[0])
    index = np.full(crown["source_vertices"], -1)
    live = np.delete(np.arange(len(index)), crown["retired"])
    index[live] = np.arange(len(live))
    xyz = np.array([v.co[:] for v in data.vertices])
    faces = np.array([f.vertices[:] for f in data.polygons])
    skin = np.array([r.value == 1 for r in data.attributes["NormalRegion"].data])
    mouth = data.attributes["MouthOpenDelta"].data
    handles = controls()
    panels, updates = [], []

    def lift(v):
        return np.array(
            [closure_delta(x, z + 0.021, "skin", calibration) for x, _, z in v]
        )

    for side in (-1, 1):
        (orbit,) = [
            r["orbit"]
            for r in bands["insets"]
            if "orbit" in r and side * xyz[index[r["orbit"]["strip"][0][0]], 0] > 0
        ]
        upper, lower, step = [
            next(r for r in crown[stage]["panels"] if r["side"] == side)
            for stage in ("temporal_arc", "orbit_finish", "malar_step")
        ]
        _, table, _ = chart(orbit, index, follow, hard, lower["active"], step["cells"])
        protected = np.r_[
            index[orbit["locked"]], lower["active"], np.ravel(step["cells"])
        ]
        ids = stations(table, upper["active"], follow, hard, protected)
        mask = np.isin(faces, ids).any(1)
        if (
            mask.sum() != 144
            or not skin[mask].all()
            or (xyz[faces[mask], 0] * side <= 0).any()
        ):
            raise ValueError("Arch left the temple skin")
        old = xyz[ids]
        original = [offsets.get(i, (0.0, 0.0, 0.0)) for i in ids]
        new, shifts, motion = preserve(
            old, original, handles * [side, 1, 1], lift, shape
        )
        speech = np.array([mouth[i].vector[:] for i in ids])
        moving = motion.any(1)
        travel = np.linalg.norm(new - old, axis=1) * 1000
        if (
            moving.sum() != 11
            or moving[28:].any()
            or (motion[moving, 2] >= 0).any()
            or not 0 < travel.min() <= travel.max() < 0.25
            or any(
                not np.array_equal((p + speech).astype(np.float32), p)
                for p in (old, new)
            )
        ):
            raise ValueError("Unstable temporal arch or crossed expression field")
        if side < 0:
            first = old, motion
        elif any(
            np.linalg.norm(a * [-1, 1, 1] - b, axis=1).max() * 1000 >= bound
            for a, b, bound in zip(first, (old, motion), (0.025, 0.001), strict=True)
        ):
            raise ValueError("Mismatched arch handles")
        panels.append(
            {"side": side, "active": ids.tolist(), "max_mm": float(travel.max())}
        )
        updates.append((ids, new, shifts))

    # The face shader projects UV2 in the frontal plane. Keep both painted
    # layers, the split normals and the corner order on the original loops.
    for ids, new, shifts in updates:
        xyz[ids] = new
        offsets.update(zip(ids.tolist(), shifts.tolist(), strict=True))
    install(data, faces, xyz, np.concatenate([r[0] for r in updates]), faceuv)
    return panels
