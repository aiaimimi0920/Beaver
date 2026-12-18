"""Carry the lower blink across three cheek rails without moving the contact edges."""


def lateral_stations(active, woven, follow, hard, protected):
    """Recover the nine outer posts and check both directions across the old weave."""
    import numpy as np

    if len(active) != 63 or len(set(active)) != 63:
        raise ValueError("Missing orbital junction")
    grid = np.asarray(active[:27]).reshape(9, 3)
    for line in [*grid, *grid.T]:
        if any(follow(a, b) != c for a, b, c in zip(line, line[1:], line[2:])):
            raise ValueError("Broken lateral crossing")
    # The second and third supports share six posts with the cheek landing.
    overlap = set(grid.flat).intersection(woven)
    if overlap != set(grid[1:7, 1:].flat):
        raise ValueError("Changed lateral landing")
    if hard.intersection(grid.flat) or np.isin(grid, protected).any():
        raise ValueError("Protected lateral support")
    return grid.ravel()


def lateral_handles(points, blink, side):
    """Relative rest and blink corrections in mm. Each post runs from lid to cheek."""
    import numpy as np

    if (
        not (points[:, 0] * side > 0).all()
        or not (np.diff(points[:, 0].reshape(9, 3) * side, axis=0) < 0).all()
        or not (np.diff(points[:, 2].reshape(9, 3), axis=1) < 0).all()
        or not (blink[:, 2] > 0.001).all()
        or not (np.diff(blink[:, 2].reshape(9, 3), axis=1) < 0).all()
    ):
        raise ValueError("Changed lateral orientation or blink falloff")
    # Joint fit to both sides, in the positive-X frame. The second block is
    # added to the original displacement, not to an absolute closed position.
    rest = [
        [0.036146457, -0.029274197, 0.010780181],
        [-0.028166676, 0.002410024, -0.028574746],
        [0.067844465, -0.019144537, 0.012203690],
        [-0.030013850, 0.007737029, -0.020447011],
        [0.076967190, 0.098425718, -0.017582463],
        [0.052060349, -0.015614495, -0.011482826],
        [-0.040042609, 0.062379567, 0.054285175],
        [0.077440190, 0.137896966, 0.030344863],
        [0.039199953, -0.001103259, 0.027342116],
        [-0.069842863, 0.058460306, 0.085845312],
        [0.024501336, 0.094470085, 0.093896541],
        [-0.046285983, -0.085875144, -0.054796935],
        [-0.051819643, 0.060074986, 0.047218199],
        [-0.074607403, 0.040155634, 0.082129246],
        [-0.057030134, -0.054619293, -0.030703069],
        [-0.028265012, 0.040053666, -0.010552732],
        [-0.086809294, 0.036316429, 0.008646678],
        [-0.078102880, -0.001298884, 0.007819030],
        [0.000888848, 0.004443249, -0.022317543],
        [-0.080317293, 0.013157092, -0.041158653],
        [-0.050523984, 0.041176794, -0.083314659],
        [-0.024658651, -0.014994331, -0.003615307],
        [0.002219561, 0.027284527, -0.059983458],
        [-0.008673525, 0.038409189, -0.082054292],
        [-0.006030934, 0.016919144, 0.005089891],
        [0.011904418, 0.015961676, -0.016147888],
        [-0.011474022, 0.017904707, -0.007887841],
    ]
    correction = [
        [-0.002134015, 0.009684777, -0.021112898],
        [0.015554616, 0.032635864, 0.042961465],
        [-0.062883107, 0.030533234, 0.007941044],
        [-0.012312039, -0.024315289, 0.067148431],
        [-0.005722982, 0.004025697, 0.058173589],
        [0.026425243, 0.022017046, 0.007996879],
        [-0.007589536, -0.006078983, 0.068396504],
        [-0.029654454, -0.033518167, 0.057769077],
        [0.007275572, 0.002221870, 0.006523984],
        [0.001107045, -0.005422258, 0.066015436],
        [-0.043442234, -0.029526494, 0.108742015],
        [0.029004906, 0.031926668, 0.061519172],
        [0.002426246, -0.038575666, 0.035649794],
        [-0.017749844, -0.022263484, 0.146254248],
        [-0.037334294, 0.003296515, 0.051630916],
        [-0.025741116, -0.031934825, 0.020594844],
        [-0.046992828, -0.015730313, 0.106416012],
        [-0.035869113, 0.007989286, 0.071477514],
        [-0.020709137, -0.039489299, -0.021804938],
        [-0.057320571, -0.047572996, 0.010741070],
        [-0.024236228, -0.035310323, -0.005699471],
        [-0.058267110, -0.074898492, 0.005296944],
        [-0.092943617, -0.069161023, -0.060687750],
        [-0.043048142, -0.045881084, -0.084107161],
        [-0.023801065, -0.055823300, 0.025486936],
        [-0.046990850, -0.073041110, -0.001317554],
        [-0.031326560, -0.073530808, -0.043712625],
    ]
    return np.asarray([rest, correction])


def finish_lower_blink(
    data, crown, corners, offsets, calibration, faceuv, network, tools, *, nasal=False
):
    from functools import partial

    import numpy as np
    from semantic_eye_runtime import closure_delta

    routes, stations, handles, controls, paint, project, decode, quantize, rim = tools
    stage = "nasal_blink" if nasal else "lateral_blink"
    prior = "lateral_blink" if nasal else "malar_crossing"
    if data.shape_keys or prior not in crown or stage in crown:
        raise ValueError(f"Expected {prior} before {stage}, without shape keys")
    hard = set(crown["hard"])
    follow = routes(network(crown["cells"], hard)[0])
    xyz = np.array([v.co[:] for v in data.vertices])
    points = xyz * 1000
    faces = np.array([f.vertices[:] for f in data.polygons])
    skin = np.array([v.value == 1 for v in data.attributes["NormalRegion"].data])
    mouth = data.attributes["MouthOpenDelta"].data
    normals = decode(data, corners)
    result = corners.copy()
    panels = []

    def lift(v):
        return np.array(
            [closure_delta(x, z + 0.021, "skin", calibration) for x, _, z in v]
        )

    for side, lower, support, neighbour in zip(
        (-1, 1),
        crown["lid_junction"]["panels"],
        crown["medial_fan" if nasal else "malar_weave"]["panels"],
        crown["lateral_blink" if nasal else "malar_step"]["panels"],
        strict=True,
    ):
        if not side == lower["side"] == support["side"] == neighbour["side"]:
            raise ValueError(f"Mixed banks in {stage}")
        if nasal:
            # Recover the original four-rail fan, but leave its eight fixed
            # extensions (including their sub-micron speech motion) alone.
            fan = stations(lower["active"], follow, hard, neighbour["active"])
            if not np.array_equal(fan, support["active"]):
                raise ValueError("Changed fourth nasal rail")
            ids = fan[:36]
        else:
            ids = stations(
                lower["active"], support["active"], follow, hard, neighbour["cells"]
            )
        mask = np.isin(faces, ids).any(1)
        ring = np.setdiff1d(faces[mask], ids)
        if (
            len(ring) != (32 if nasal else 27)
            or not skin[mask].all()
            or (xyz[ring, 0] * side <= 0).any()
        ):
            raise ValueError(f"Unexpected boundary in {stage}")
        # Reconstitute the actual previous endpoint, including the old
        # cheek correction, before resampling the lift at the new rest pose.
        local = np.array([offsets.get(i, (0.0, 0.0, 0.0)) for i in ids], float)
        local[:, 2] += lift(xyz[ids])
        closed = (xyz[ids] + local).astype(np.float32).astype(float)
        blink = np.zeros_like(points)
        blink[ids] = (closed - xyz[ids]) * 1000
        mirror = np.array([side, 1, 1])
        if side < 0:
            first = points[ids] * mirror, blink[ids] * mirror
        elif np.linalg.norm(points[ids] - first[0], axis=1).max() > (
            0.02 if nasal else 0.01
        ) or np.linalg.norm(blink[ids] - first[1], axis=1).max() > (
            0.06 if nasal else 0.025
        ):
            raise ValueError(f"Mismatched banks in {stage}")
        change = handles(points[ids], blink[ids], side)
        coords, shift, delta = controls(points, blink, ids, change, mirror, lift)
        rest = coords * 1000 - points[ids]
        peak = float(np.linalg.norm(rest, axis=1).max())
        speech = np.array([mouth[i].vector[:] for i in ids])
        live = np.linalg.norm(blink[ids], axis=1) > 0.001
        z = blink[ids, 2] + delta[:, 2]
        falloff = np.diff(z.reshape(-1, 3), axis=1)
        if (
            peak >= 0.25
            or np.linalg.norm(rest + delta, axis=1).max() >= 0.25
            or np.linalg.norm(delta, axis=1).max() >= 0.15
            or not np.array_equal(delta.any(1), live)
            or (z[live] <= 0.001).any()
            or (falloff > 0).any()
            or (not nasal and (falloff == 0).any())
            or any(
                not np.array_equal((p + speech).astype(np.float32), p)
                for p in (xyz[ids], coords)
            )
        ):
            raise ValueError(f"Invalid endpoint in {stage}")
        paint(
            data,
            result,
            normals,
            faces,
            points,
            ids,
            coords,
            side,
            project,
            faceuv,
            expected=102 if nasal else 79,
        )
        for i, p in zip(ids, coords, strict=True):
            data.vertices[i].co = p
        offsets.update(zip(ids.tolist(), shift.tolist(), strict=True))
        panels.append(
            {
                "side": side,
                "active": ids.tolist(),
                "key_delta_mm": delta.tolist(),
                "max_rest_mm": peak,
            }
        )

    data.update()
    free = np.concatenate([p["active"] for p in panels])
    encoded = partial(decode, data)
    fine = partial(quantize, fine=True)
    result, quality = fine(result, faces, free, encoded)
    border = rim(result, normals, faces, skin, free, hard, encoded, fine)
    crown[stage] = {"panels": panels, "shading": quality, "rim": border}
    return result
