"""Share the chin turn with the underside, then ease the two competing jaw rims."""


def envelope_chart(rails, sole, cells, hard, follow, axis):
    """Stay on the actual quad grid. The lateral five-way port has no 'opposite'."""
    import numpy as np

    def fourth(*three):
        hits = cells[np.isin(cells, three).sum(1) == 3]
        if len(hits) != 1:
            raise ValueError("Missing or ambiguous jaw bend")
        (other,) = set(hits[0]) - set(three)
        return other

    # Three columns leave the last frontal rail, round the sole and reach
    # one row behind it. The center crease is a fixed boundary, not a handle.
    grid = axis(rails, follow, hard)[::-1, 1:].T
    rear = [follow(i, j) for i, j in grid[-2:].T]
    grid = np.vstack((grid, rear))
    if any(follow(i, j) != k for i, j, k in grid):
        raise ValueError("Broken transverse chin support")
    inside, rim = sole["inside"], sole["rim"]
    front, back = rim[8:10]
    lead, step = inside[6], inside[8]
    crest = fourth(lead, front, back)
    outer = follow(back, crest)
    lip = follow(front, crest)
    join = fourth(back, crest, lip)
    heel = follow(lead, front)
    high = follow(crest, lip)
    anchor = fourth(crest, outer, lip)
    end = fourth(lip, anchor, high)
    if (
        anchor not in hard
        or fourth(front, heel, outer) != crest
        or fourth(lead, front, step) != rim[7]
        or follow(front, rim[7]) != rim[6]
        or follow(front, lead) != inside[4]
    ):
        raise ValueError("Lost jaw return anchors")
    flank = np.array(
        [
            lead,
            front,
            back,
            crest,
            outer,
            lip,
            end,
            join,
            heel,
            high,
            inside[5],
            step,
            rim[7],
            inside[4],
            rim[6],
            follow(outer, heel),
        ]
    )
    ids = np.r_[grid.ravel(), flank]
    if len(set(ids)) != 28 or hard.intersection(ids):
        raise ValueError("Overlapping or protected jaw controls")
    return grid, flank


def envelope_controls():
    """Relative mm handles for this field cage; mirror displacements, never positions."""
    import numpy as np

    # Row-major across the three non-crease columns. The rear controls stop
    # the front layer giving way to an abrupt second edge in a tilted view.
    sole = [
        [0.151954, 0.066568, 0.137180],
        [0.066871, 0.066528, 0.127246],
        [0.193897, 0.079678, 0.077997],
        [-0.000917, -0.042934, -0.008597],
        [-0.005652, -0.046540, 0.009471],
        [0.082791, 0.010629, 0.041010],
        [0.016229, -0.098742, 0.012815],
        [-0.191770, -0.131666, -0.067350],
        [-0.131806, -0.072375, -0.084217],
        [-0.015281, -0.046367, -0.068166],
        [-0.000445, -0.101384, -0.092458],
        [-0.034037, -0.159520, -0.101436],
    ]
    # Both sides of the visible edge, followed by its six support handles.
    # Fitting the front row alone leaves a notch when the mouth opens.
    flank = [
        [0.013186, 0.150668, 0.029910],
        [0.039026, -0.187328, 0.020944],
        [-0.152749, 0.002467, -0.162079],
        [-0.006127, -0.199600, 0.087023],
        [0.149828, -0.060801, -0.020788],
        [-0.058625, -0.020892, 0.117558],
        [-0.031547, 0.029096, 0.126396],
        [0.053706, 0.170700, 0.018035],
        [0.170582, -0.082992, 0.040776],
        [-0.063556, 0.016024, 0.003031],
        [-0.029436, 0.180725, -0.111723],
        [-0.021367, -0.066814, 0.012073],
        [-0.005467, -0.008068, 0.005472],
        [-0.019739, 0.008005, 0.002144],
        [-0.004852, 0.002381, 0.019328],
        [0.014235, -0.004317, -0.022665],
    ]
    return np.array(sole + flank)


def envelope_notch(points, triangles, side):
    """Min signed turn over adjacent 3 mm chords on the projected lower hull."""
    import numpy as np

    x, z = points[:, 0] * side, points[:, 2]
    near = triangles[(z[triangles].min(1) < z.min() + 55) & (x[triangles].max(1) > 0)]
    segments = np.vstack((near[:, :2], near[:, 1:], near[:, ::2]))
    i, j = segments.T
    good = abs(x[i] - x[j]) > 1e-8
    i, j = i[good], j[good]
    samples = np.arange(0, 54.01, 0.25)[:, None]
    u = (samples - x[i]) / (x[j] - x[i])
    depth = np.where((u >= 0) & (u <= 1), z[i] + u * (z[j] - z[i]), np.inf).min(1)
    if not np.isfinite(depth).all():
        raise ValueError("Incomplete jaw projection")
    slope = np.arctan((depth[12:] - depth[:-12]) / 3)
    return float(np.degrees(slope[12:] - slope[:-12]).min())


def finish_jaw_envelope(
    data, bands, crown, offsets, calibration, faceuv, network, tools, *, polish=None
):
    """Finish the compact cage before the shape builder; leave all motion vectors intact."""
    import numpy as np
    from semantic_eye_runtime import closure_delta

    routes, axis, shape, chart, controls, notch = tools
    hard = set(crown["hard"])
    cells = np.asarray(crown["cells"])
    follow = routes(network(cells, hard)[0])
    index = np.full(crown["source_vertices"], -1)
    live = np.delete(np.arange(len(index)), crown["retired"])
    index[live] = np.arange(len(live))
    points = np.array([v.co[:] for v in data.vertices]) * 1000
    faces = np.array([f.vertices[:] for f in data.polygons])
    skin = np.array([r.value in (1, 2) for r in data.attributes["NormalRegion"].data])
    motion = (
        np.array([v.vector[:] for v in data.attributes["MouthOpenDelta"].data]) * 1000
    )
    result = points.copy()
    panels = []
    shift = controls()
    for side in (-1, 1):
        (sleeve,) = [p for p in bands["sleeves"] if p["side"] == side]
        (sole,) = [p for p in crown["chin_sole"] if p["side"] == side]
        rails = index[sleeve["rails"]]
        if rails.min() < 0:
            raise ValueError("Retired jaw rail")
        grid, flank = chart(rails, sole, cells, hard, follow, axis)
        tail = np.empty(0, dtype=int)
        extra = np.empty(0, dtype=int)
        regions = ((grid, 39), (flank, 53))
        if polish:
            collar, oblique = polish
            grid, flank, tail = collar(grid, flank, sole, bands, index, follow, hard)
            extra = oblique(grid, flank, tail, sole, follow, hard, cells)
            regions = (
                (grid, 51),
                (flank, 92),
                (tail, 31),
                (extra[:7], 33),
                (extra[7:13], 21),
                (extra[13:], 38),
            )
        ids = np.r_[grid.ravel(), flank, tail, extra]
        if (
            set(offsets).intersection(ids)
            or np.isin(faces[~skin], ids).any()
            or not (points[ids, 0] * side > 0).all()
        ):
            raise ValueError("Jaw support left the lower skin")
        if polish:
            local = faces[np.isin(faces, ids).any(1)]
            edges = np.vstack((local[:, :2], local[:, 1:], local[:, ::2]))
            live = edges[np.isin(edges, ids).any(1)]
            _, owners = np.unique(np.sort(live, axis=1), axis=0, return_counts=True)
            if len(local) != 206 or not (owners == 2).all():
                raise ValueError("Jaw support reached a boundary")
        for region, count in regions:
            patch = faces[np.isin(faces, region).any(1)]
            owners = [set(q) for q in cells[np.isin(cells, region).any(1)]]
            # There is one intentional triangle at the lateral three-way port.
            if polish and region is flank:
                port = flank[[2, 3, 8]]
                keep = np.isin(patch, port).all(1)
                if keep.sum() != 1:
                    raise ValueError("Missing jaw port")
                owners.append(set(port))
            if len(patch) != count or any(
                sum(set(t) <= q for q in owners) != 1 for t in patch
            ):
                raise ValueError("Unpaired jaw support triangle")
        if side < 0:
            first = points[ids]
        elif np.linalg.norm(first * [-1, 1, 1] - points[ids], axis=1).max() > 0.02:
            raise ValueError("Mismatched jaw banks")
        result[ids] = shape(points[ids], motion[ids], shift * [side, 1, 1])
        travel = np.linalg.norm(result[ids] - points[ids], axis=1)
        if not (0 < travel.min() <= travel.max() < 0.25):
            raise ValueError("Unstable jaw handles")
        if any(
            closure_delta(x, z + 0.021, "skin", calibration)
            for pos in (points, result)
            for x, _, z in pos[ids] / 1000
        ):
            raise ValueError("Jaw reached the eyelid field")
        turns = [
            [notch(pos + t * motion, faces[skin], side) for t in (0, 0.5, 1)]
            for pos in (points, result)
        ]
        if (not polish and turns[0][0] >= -1) or min(turns[1]) < -0.15:
            raise ValueError("Unexpected jaw silhouette")
        panels.append(
            {
                "side": side,
                "grid": grid.tolist(),
                "flank": flank.tolist(),
                **(
                    {"rear": tail.tolist(), "oblique": extra.tolist()} if polish else {}
                ),
                "max_mm": float(travel.max()),
                "signed_turn_deg": turns,
            }
        )
    # Commit only after both banks pass. Reproject every loop, including
    # the underside of the region seam. Preserve UVMap, DetailUV and normals.
    ids = np.flatnonzero((result != points).any(1))
    install_projected_skin(data, faces, result / 1000, ids, faceuv)
    return panels


def install_projected_skin(data, faces, coordinates, ids, faceuv):
    """Write the validated metre endpoints and their frontal SDF projection together."""
    import numpy as np

    for i in ids:
        data.vertices[i].co = coordinates[i]
    layer = data.uv_layers["UV2"].data
    vertices = faces.ravel()
    for loop in np.flatnonzero(np.isin(vertices, ids)):
        x, _, z = coordinates[vertices[loop]]
        layer[loop].uv = faceuv(x, z + 0.021)
    data.update()
