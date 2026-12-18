"""Install a local eye fit in the generator, before creation of any shape keys."""


def orbital_controls(points, blink, ids, change, mirror, lift, *, upper=False):
    """Round both absolute endpoints like Blender. Cancel the analytic lift exactly once."""
    import numpy as np

    rest, correction = change * mirror
    coords = ((points[ids] + rest) / 1000).astype(np.float32).astype(float)
    target = (coords * 1000 + blink[ids] + correction) / 1000
    closed = target.astype(np.float32).astype(float)
    shift = closed - coords
    stationary = (blink[ids] == 0).all(1)
    if (
        not np.isfinite(closed).all()
        or shift[stationary].any()
        or ((-1 if upper else 1) * shift[~stationary, 2] <= 0).any()
        or np.linalg.norm(rest, axis=1).max() >= 0.85
        or np.linalg.norm(correction, axis=1).max() >= 0.32
        or np.linalg.norm(rest + correction, axis=1).max() >= 0.85
    ):
        raise ValueError("Unstable orbital endpoints")
    offsets = shift.copy()
    offsets[:, 2] -= lift(coords)
    return coords, offsets, shift * 1000 - blink[ids]


def orbital_material(
    data,
    corners,
    normals,
    faces,
    points,
    ids,
    coords,
    side,
    project,
    faceuv,
    *,
    expected,
    max_chord=0.04,
):
    """Transfer the two authored UVs and the decoded lighting on the same triangle."""
    import numpy as np

    mask = np.isin(faces, ids).any(1)
    tri = faces[mask]
    hit, weights, distance = project(points, tri, coords * 1000, side)
    if len(tri) != expected or distance.max() > 1e-6:
        raise ValueError("Projected support outside the old skin")
    n = normals.reshape(-1, 3, 3)[mask]
    field = np.zeros_like(points)
    field[tri] = n
    if abs(field[tri] - n).max() > 0.00015:
        raise ValueError("Normal split inside orbital support")
    goal = np.einsum("ni,nij->nj", weights, field[hit])
    goal /= np.linalg.norm(goal, axis=1, keepdims=True)
    if not np.linalg.norm(goal - field[ids], axis=1).max() < max_chord:
        raise ValueError("Excessive orbital shading change")
    slot = np.full(len(points), -1)
    slot[ids] = np.arange(len(ids))
    affected = np.flatnonzero(slot[faces.ravel()] >= 0)
    index = slot[faces.ravel()[affected]]
    for loop, target in zip(affected, goal[index], strict=True):
        corners[loop] = tuple(target)
    layers = data.uv_layers
    for name in ("UVMap", "DetailUV", "UV2"):
        layer = layers[name].data
        if name == "UV2":
            target = np.array([faceuv(x, z + 0.021) for x, _, z in coords])
        else:
            raw = np.empty((len(layer), 2), np.float32)
            layer.foreach_get("uv", raw.ravel())
            samples = raw.reshape(-1, 3, 2)[mask]
            uv = np.zeros((len(points), 2))
            uv[tri] = samples
            if not np.array_equal(uv[tri], samples):
                raise ValueError("UV split inside orbital support")
            target = np.einsum("ni,nij->nj", weights, uv[hit])
        for loop, value in zip(affected, target[index], strict=True):
            layer[loop].uv = value


def orbital_rim(
    corners, original, faces, skin, free, hard, decode, quantize, *, anchors=()
):
    """Preserve the decoded field where a moving neighbour changes the fan frame."""
    import numpy as np

    ids = faces.ravel()
    rim = np.setdiff1d(faces[np.isin(faces, free).any(1)], free)
    # A fixed temple seam can have a single smooth fan. In that case only
    # its representation in the new frame may change, never its target.
    if hard.intersection(rim) != set(anchors) or np.isin(faces[~skin], rim).any():
        raise ValueError("Orbital rim touches a protected fan")
    loops = np.flatnonzero(np.isin(ids, rim))
    _, first, fan = np.unique(ids[loops], return_index=True, return_inverse=True)
    source = original[loops]
    goal = source[first]
    if np.max(abs(source - goal[fan])) > 1e-6:
        raise ValueError("Split in orbital support ring")

    def score(directions):
        delta = decode(directions)[loops] - source
        out = np.zeros(len(rim))
        np.maximum.at(out, fan, np.linalg.norm(delta, axis=1))
        return out

    initial = score(corners)
    target = corners.copy()
    for i, value in zip(loops, goal[fan], strict=True):
        target[i] = tuple(value)
    trial, _ = quantize(target, faces, rim, decode)
    better = score(trial) < initial
    for i in loops[better[fan]]:
        corners[i] = trial[i]
    final = score(corners)
    if (final > initial + 1e-9).any() or not final.max() < 0.00027:
        raise ValueError("Unstable orbital rim normals")
    return {
        "fans": len(rim),
        "adjusted": int(better.sum()),
        "peak_chord": [float(initial.max()), float(final.max())],
    }


def finish_orbits(
    data,
    bands,
    crown,
    corners,
    offsets,
    calibration,
    faceuv,
    network,
    tools,
    *,
    upper=False,
    junction=False,
    medial=False,
    relay=False,
):
    import numpy as np
    from semantic_eye_runtime import closure_delta

    routes, chart, fit, controls, paint, project, decode, quantize, calibrate = tools
    stage = "temporal_arc" if upper else "orbit_finish"
    if junction:
        if upper or "temple_arch" not in crown:
            raise ValueError("Lower junction needs the completed arch")
        stage = "lid_junction"
    if medial:
        if upper or junction or "brow_flow" not in crown:
            raise ValueError("Medial fan needs the completed brow")
        stage = "medial_fan"
    if relay:
        if upper or junction or medial or "wing_turn" not in crown:
            raise ValueError("Upper relay needs the completed mouth wing")
        stage = "upper_relay"
    if stage in crown:
        raise ValueError("Repeated eye finish")
    cells = np.asarray(crown["cells"])
    hard = set(crown["hard"])
    paths = np.asarray(network(cells, hard)[0])
    follow = routes(paths)
    index = np.full(crown["source_vertices"], -1)
    live = np.delete(np.arange(len(index)), crown["retired"])
    index[live] = np.arange(len(live))
    xyz = np.array([v.co[:] for v in data.vertices])
    points = xyz * 1000
    faces = np.array([f.vertices[:] for f in data.polygons])
    skin = np.array([r.value == 1 for r in data.attributes["NormalRegion"].data])
    triangles = faces[skin]
    mouth = data.attributes["MouthOpenDelta"].data
    normals = decode(data, corners)
    result = corners.copy()
    panels = []
    anchors = set()

    def lift(v):
        return np.array(
            [closure_delta(x, z + 0.021, "skin", calibration) for x, _, z in v]
        )

    for prior, step in zip(
        crown["lid_sweep"], crown["malar_step"]["panels"], strict=True
    ):
        side = step["side"]
        (orbit,) = [
            r["orbit"]
            for r in bands["insets"]
            if "orbit" in r and side * xyz[index[r["orbit"]["strip"][0][0]], 0] > 0
        ]
        if upper:
            (lower,) = [r for r in crown["orbit_finish"]["panels"] if r["side"] == side]
            banks = chart(orbit, index, follow, hard, lower["active"], step["cells"])
            grid, table, _ = banks
            ids = grid.ravel()
            anchors.update(table[4:7, 6])
        elif medial or relay:
            (lower,) = [p for p in crown["lid_junction"]["panels"] if p["side"] == side]
            (arch,) = [p for p in crown["temple_arch"] if p["side"] == side]
            protected = np.r_[
                index[orbit["locked"]].ravel(), np.ravel(step["cells"]), arch["active"]
            ]
            if relay:
                seed = index[orbit["blink"]["upper"][1]["active"]]
                ids = chart(seed, follow, hard, np.r_[protected, lower["active"]])
            else:
                ids = chart(lower["active"], follow, hard, protected)
        else:
            banks = chart(
                index[orbit["blink"]["buffer"]["nodes"]],
                follow,
                hard,
                index[orbit["locked"]],
                step["cells"],
                prior["active"],
            )
            ids = np.concatenate([bank[0].ravel() for bank in banks])
            if junction:
                (lower,) = [
                    p for p in crown["orbit_finish"]["panels"] if p["side"] == side
                ]
                (arch,) = [p for p in crown["temple_arch"] if p["side"] == side]
                if (
                    not np.array_equal(ids, lower["active"])
                    or np.isin(ids, arch["active"]).any()
                ):
                    raise ValueError("Changed eyelid bank or arch overlap")
        if prior["side"] != side or np.isin(faces[~skin], ids).any():
            raise ValueError("Orbit crossed a part boundary")
        # Include the opposite half of each neighbouring hinge and the
        # upper lid's original pitch stations beyond the free handles.
        near = table.ravel() if upper else ids
        for _ in range(2):
            near = np.unique(triangles[np.isin(triangles, near).any(1)])
        if (points[near, 0] * side <= 0).any():
            raise ValueError("Orbital chart crossed the bridge")
        local = np.array([offsets.get(i, (0.0, 0.0, 0.0)) for i in near])
        local[:, 2] += lift(xyz[near])
        blink = np.zeros_like(points)
        closed = (xyz[near] + local).astype(np.float32).astype(float)
        blink[near] = (closed - xyz[near]) * 1000
        mirror = np.array([-side, 1, 1])
        if side == -1:
            first = points[ids], blink[ids]
            if medial or relay:
                change = fit(points[ids], blink[ids])
            else:
                inputs = (points, blink, triangles, cells, paths, banks)
                change = fit(*inputs) if upper else fit(*inputs, prior["active"])
        if np.linalg.norm(points[ids] - first[0] * mirror, axis=1).max() > (
            0.025 if upper else 0.02
        ) or np.linalg.norm(blink[ids] - first[1] * mirror, axis=1).max() > (
            0.001 if upper else 0.06
        ):
            raise ValueError("Mismatched blink stations")
        coords, shifts, delta = controls(
            points, blink, ids, change, mirror, lift, upper=upper or relay
        )
        if junction or medial or relay:
            rest = coords * 1000 - points[ids]
            live = np.linalg.norm(blink[ids], axis=1) > 0.001
            if (
                np.count_nonzero(live) != (48 if junction else 21)
                or not np.array_equal(delta.any(1), live)
                or np.linalg.norm(delta, axis=1).max() >= 0.15
                or np.linalg.norm(rest, axis=1).max() >= 0.25
                or np.linalg.norm(rest + delta, axis=1).max() >= 0.25
            ):
                raise ValueError("Unstable lid junction or new blink handle")
        speech = np.array([mouth[i].vector[:] for i in ids])
        # The fourth rail just enters the tail of the lip field. Preserve
        # the exact stored displacement there, including sub-micron values.
        original, revised = [
            (p + speech).astype(np.float32) - p for p in (xyz[ids], coords)
        ]
        if not np.array_equal(original, revised) or np.linalg.norm(
            original, axis=1
        ).max() > (2.5e-7 if medial else 0):
            raise ValueError("Orbit entered the speech envelope")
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
            expected=77 if upper else 120 if medial else 95 if relay else 181,
        )
        for i, p in zip(ids, coords, strict=True):
            data.vertices[i].co = p
        offsets.update(zip(ids.tolist(), shifts.tolist(), strict=True))
        panels.append(
            {
                "side": side,
                "active": ids.tolist(),
                "key_delta_mm": delta.tolist(),
                "max_rest_mm": float(
                    np.linalg.norm(coords * 1000 - points[ids], axis=1).max()
                ),
            }
        )
    data.update()
    free = np.concatenate([row["active"] for row in panels])

    def encoded(directions):
        return decode(data, directions)

    result, quality = quantize(result, faces, free, encoded)
    if junction or medial or relay:
        from functools import partial

        quantize = partial(quantize, fine=True)
    rim = calibrate(
        result, normals, faces, skin, free, hard, encoded, quantize, anchors=anchors
    )
    crown[stage] = {"panels": panels, "shading": quality, "rim": rim}
    return result
