"""Short support handles on the final flank and under-chin charts, in millimetres."""


def relief_routes(paths):
    """Continue through four-way stations only, never choose a branch by proximity."""
    links = {}
    for i, j, k in paths:
        for a, b in ((i, k), (k, i)):
            if links.setdefault((a, j), b) != b:
                raise ValueError("Ambiguous lower continuation")

    def follow(i, j):
        if (i, j) not in links:
            raise ValueError("Broken lower continuation")
        return links[i, j]

    return follow


def relief_flank(nodes, follow, hard):
    """Extend the oriented 21+3 collar across the three narrow cheek columns."""
    import numpy as np

    if len(nodes) != 24 or len(set(nodes)) != 24:
        raise ValueError("Broken lower collar")
    # Each step is a through station, not an arbitrary neighbour.
    # Trace the three lateral tracks and cross them back towards the lip.
    n = np.asarray(nodes)
    shoulder = follow(n[21], n[3])
    cheek = follow(n[1], n[2])
    front = follow(n[3], n[2])
    heel = follow(cheek, shoulder)
    stop = follow(shoulder, heel)
    above = follow(n[4], heel)
    beside = follow(n[3], shoulder)
    upper = follow(n[2], cheek)
    corner = follow(shoulder, cheek)
    if not {n[0], n[5], stop} <= hard or follow(n[2], n[3]) != n[4]:
        raise ValueError("Missing lower crease")
    if follow(stop, heel) != shoulder or follow(above, beside) != upper:
        raise ValueError("Broken shoulder crossing")
    free = np.r_[
        n[1:5],
        n[6:9],
        n[21:24],
        heel,
        shoulder,
        above,
        beside,
        front,
        cheek,
        upper,
        follow(shoulder, beside),
        follow(heel, above),
        corner,
        n[20],
        follow(corner, front),
    ]
    if hard.intersection(free) or len(set(free)) != len(free):
        raise ValueError("Protected lower flank")
    return free, np.array(
        [[n[4], stop, n[5]], [n[4], n[5], n[21]], [n[21], n[5], n[0]]]
    )


def relief_axis(rails, follow, hard):
    """Cross the sleeve on three adjacent rails, then follow one row past the rim."""
    import numpy as np

    row = np.asarray(rails)
    if row.shape != (3, 11) or not set(row[:, -1]) <= hard:
        raise ValueError("Missing protected chin axis")
    result = []
    for a, b, c in row[:, -4:-1].T:
        if follow(a, b) != c:
            raise ValueError("Broken radial support")
        d = follow(b, c)
        result.append([b, c, d, follow(c, d)])
    block = np.asarray(result)
    if any(follow(i, j) != k for i, j, k in block.T):
        raise ValueError("Broken lower crossing")
    if np.unique(block).size != block.size or hard.intersection(block.flat):
        raise ValueError("Protected radial support")
    return block


def relief_shape(points, motion, handles):
    """Keep the exact relative key the float32 shape builder will actually store."""
    import numpy as np

    raw = (points / 1000).astype(np.float32)
    step = (motion / 1000).astype(np.float32)
    target = (raw + step) - raw
    fit = ((points + handles) / 1000).astype(np.float32)
    # Resolve a half-ULP tie in the absolute coordinates, never change the key.
    for direction in (np.inf, -np.inf):
        bad = ((fit + step) - fit) != target
        if not bad.any():
            break
        candidate = np.nextafter(fit, np.float32(direction))
        same = (candidate + step) - candidate == target
        fit[bad & same] = candidate[bad & same]
    if not np.array_equal((fit + step) - fit, target):
        raise ValueError("Lower relief changed the speech key")
    return fit.astype(float) * 1000


def relief_quality(p, motion, hinges, radial, side):
    """Measure the silhouette tangents and the two under-chin turns together."""
    import numpy as np

    def poses(triples):
        return p[triples] + np.linspace(0, 1, 9)[:, None, None, None] * motion[triples]

    a, b, c = np.moveaxis(poses(hinges), 2, 0)
    n = np.cross(b - a, c - a)
    y = -side * n[..., 1] / np.linalg.norm(n, axis=-1)
    u, v = np.moveaxis(np.diff(poses(radial), axis=2), 2, 0)
    angle = np.degrees(
        np.arctan2(np.linalg.norm(np.cross(u, v), axis=-1), (u * v).sum(-1))
    )
    return y, angle


def finish_lower_relief(points, motion, skin, cells, paths, plans, bands, blink):
    """Move both sides together after triangulation; preserve each original asymmetry."""
    import numpy as np

    # Short relative controls, like finish_return. The shoulder shares
    # the radial correction with the two rows behind the jaw crease.
    shoulder = np.array(
        [
            [0.035839, 0.019776, 0.037017],
            [0.059626, -0.090164, 0.197640],
            [0.229621, -0.048145, 0.200366],
            [0.324625, -0.136544, 0.130138],
            [0.165706, 0.045909, -0.036826],
            [0.033147, -0.014789, 0.058202],
            [-0.001754, 0.082652, 0.109613],
            [0.161002, 0.010151, 0.189144],
            [0.190918, -0.011946, -0.105204],
            [0.143416, 0.015946, -0.052567],
            [0.091584, -0.023847, 0.040308],
            [0.159810, -0.130803, 0.044925],
            [0.082107, -0.002906, -0.101151],
            [0.106309, -0.066490, -0.096868],
            [0.049139, -0.056300, 0.033534],
            [0.076009, -0.023459, 0.058828],
            [0.016143, -0.010965, -0.029347],
            [0.038223, -0.012265, 0.003464],
            [0.032350, 0.049557, 0.005450],
            [0.043007, -0.028173, 0.035812],
            [0.113203, 0.118176, 0.000395],
            [0.034253, -0.001389, 0.032277],
        ]
    )
    # Share the turn across both sides of the crease. Moving only the two
    # sharp stations leaves a second hinge on the first underside row.
    chin = np.array(
        [
            [-0.0005123, 0.0029328, -0.0001923],
            [-0.0059373, 0.0125523, 0.0064438],
            [-0.0205913, 0.0017693, 0.0054675],
            [-0.0157610, -0.0024834, 0.0029066],
            [0.0445258, -0.0050180, -0.0082895],
            [0.0159354, 0.0236996, -0.0036711],
            [0.0111137, -0.0078317, -0.0014985],
            [-0.0050711, -0.0029173, -0.0181189],
            [0.0099333, -0.0037521, -0.0015880],
            [-0.0031581, 0.0073646, 0.0065147],
            [0.0261094, -0.0136946, -0.0117006],
            [0.0094190, -0.0009367, -0.0255935],
        ]
    )
    hard = set(bands["hard"])
    follow = relief_routes(paths)
    if len(plans) != 2 or len(bands["sleeves"]) != 2:
        raise ValueError("Missing lower pair")
    trial = points.copy()
    rows = []
    active = []
    for side in (-1, 1):
        (flank,) = [p for p in plans if points[p["nodes"][0], 0] * side > 0]
        (sleeve,) = [p for p in bands["sleeves"] if p["side"] == side]
        outer, hinges = relief_flank(flank["nodes"], follow, hard)
        support = relief_axis(sleeve["rails"], follow, hard)
        radial = support[-2:, :3]
        ids = np.r_[outer, support.ravel()]
        domain = set(sleeve["inside"] + sleeve["rim"])
        if (
            hard.intersection(ids)
            or np.any(points[ids, 0] * side <= 0)
            or not set(support[:, :3].flat) <= domain
            or not set(support[:, 2]) <= set(sleeve["rim"])
            or domain.intersection(support[:, 3])
        ):
            raise ValueError("Protected lower support")
        # Collar slots 1 and 2 were locked while the old fan was unpaired.
        # Release only when every incident triangle now belongs to a tracked cell.
        touched = skin[np.isin(skin, ids).any(1)]
        grid = cells[np.isin(cells, ids).any(1)]
        owners = [set(cell) for cell in grid]
        if any(sum(set(t) <= q for q in owners) != 1 for t in touched):
            raise ValueError("Unpaired lower triangle")
        handles = np.vstack([shoulder, chin]) * [-side, 1, 1]
        trial[ids] = relief_shape(points[ids], motion[ids], handles)
        if any(abs(blink(x)) > 1e-8 for p in (points, trial) for x in p[ids]):
            raise ValueError("Lower relief reached the blink field")
        travel = np.linalg.norm(trial[ids] - points[ids], axis=1)
        flank_peak, chin_peak = (float(x.max()) for x in np.split(travel, [len(outer)]))
        if not (flank_peak < 0.42 and chin_peak < 0.05):
            raise ValueError("Unstable lower relief")
        # Require the actual triangles, including the outer face across the
        # chart boundary. A different diagonal invalidates these controls.
        if not all(sum(np.isin(touched, t).all(1)) == 1 for t in hinges):
            raise ValueError("Unexpected lower diagonal")

        (y0, a0), (y1, a1) = (
            relief_quality(p, motion, hinges, radial, side) for p in (points, trial)
        )
        if not ((y1 < y0).all() and y1.max() < 0.03 and (a1 < a0 - 0.45).all()):
            raise ValueError("Unstable cheek or chin turn")
        rows.append(
            {
                "side": side,
                "shoulder": outer.tolist(),
                "support": support.tolist(),
                "radial": radial.tolist(),
                "max_mm": [flank_peak, chin_peak],
                "tangent_y": [float(y0.max()), float(y1.max())],
                "radial_peak": [float(a0.max()), float(a1.max())],
            }
        )
        active.extend(ids.tolist())
    if len(set(active)) != 2 * (len(shoulder) + len(chin)):
        raise ValueError("Overlapping lower supports")
    points[active] = trial[active]
    bands["lower_relief"] = rows
    return active
