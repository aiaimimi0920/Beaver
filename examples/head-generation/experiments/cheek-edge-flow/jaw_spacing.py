"""Retension the two banks of the jaw crease without moving its edges or poles."""


def spacing_chart(nodes, shoulder, cells, follow, hard):
    """Trace the outer two columns from oriented flank ports, never export indices."""
    import numpy as np

    n = np.asarray(nodes)
    s = np.asarray(shoulder)
    if n.shape != (24,) or s.shape != (22,) or not {n[0], n[5]} <= hard:
        raise ValueError("Missing jaw spacing collar")
    # Extend the four short rows towards the mouth, then cross down to the
    # underside. Never follow a branch across the six-way junction.
    inner = follow(s[1], s[14])
    top = follow(s[15], s[19])
    upper = follow(s[14], s[19])
    lower = follow(top, inner)
    foot = follow(inner, lower)
    heel = follow(lower, foot)
    # Read the two cells between the pole and the lower boundary. The last
    # corner is shared with the underside and must not become a handle.
    (base,) = [q for q in cells if n[0] in q and n[20] in q and n[23] not in q]
    q = np.roll(base, -np.flatnonzero(base == n[0])[0])
    if q[1] != n[20]:
        q = q[[0, 3, 2, 1]]
    toe, bottom = q[2:]
    (last,) = [c for c in cells if n[19] in c and n[20] in c and toe in c]
    (anchor,) = set(last) - {n[19], n[20], toe}
    free = np.r_[
        s,
        inner,
        follow(s[14], inner),
        top,
        follow(s[19], top),
        follow(inner, top),
        upper,
        follow(s[19], upper),
        follow(s[15], s[16]),
        lower,
        follow(s[21], lower),
        foot,
        follow(s[0], foot),
        heel,
        follow(foot, heel),
        toe,
        bottom,
    ]
    # Order each ring from one end of the original internal diagonal.
    cuts = np.array(
        [
            n[[0, 5, 6, 22]],
            n[[0, 22, 23, 20]],
            [anchor, toe, n[20], n[19]],
        ]
    )
    if (
        len(set(free)) != 38
        or hard.intersection(free)
        or anchor in free
        or q[1] != n[20]
        or follow(free[-3], bottom) != toe
        or not set(map(frozenset, cuts)) <= set(map(frozenset, cells))
    ):
        raise ValueError("Protected jaw spacing support")
    return free, cuts


def spacing_flip(skin, quad):
    """Recover the original directed boundary even on the opposite cheek."""
    import numpy as np

    mask = np.isin(skin, quad).all(1)
    pair = skin[mask]
    if len(pair) != 2 or set(pair[0]) & set(pair[1]) != set(quad[::2]):
        raise ValueError("Unexpected jaw split")
    edges = {(a, b) for tri in pair for a, b in zip(tri, np.roll(tri, -1))}
    ring = edges - {(b, a) for a, b in edges}
    if (quad[0], quad[1]) not in ring:
        quad = quad[[0, 3, 2, 1]]
    if len(edges) != 6 or ring != set(zip(quad, np.roll(quad, -1))):
        raise ValueError("Inconsistent jaw perimeter")
    return mask, pair, quad[[[1, 2, 3], [3, 0, 1]]]


def spacing_controls():
    """Relative rest and speech handles in mm, in spacing_chart traversal order."""
    import numpy as np

    # Relative corrections on the lower-relief chart. Joint calibration uses
    # the rest, half and full-open surfaces, plus 2/4/6 mm chords on four rows,
    # four columns and the heel at speech weights 0, .18, .34, .5, .74 and 1.
    # Both banks are constrained by corner strain and the old material surface.
    controls = np.array(
        [
            [0.040248, -0.992168, 0.075261, -0.006734, -0.062252, 0.076418],
            [-0.316216, -1.224620, 0.641079, 0.161982, -0.121452, 0.062534],
            [-0.768870, -0.460562, 0.810443, 0.050225, -0.077737, 0.176890],
            [-0.896411, 0.042163, 0.823382, 0.026409, -0.075593, 0.222807],
            [-0.260751, -0.204669, 0.333845, 0.057065, -0.059947, -0.090460],
            [-0.506937, 0.545467, 0.652710, 0.071267, -0.081949, -0.157533],
            [-0.478158, 0.845668, 0.634921, 0.064963, -0.036147, -0.170533],
            [-0.290935, -0.545835, 0.332595, 0.003025, 0.090795, -0.066897],
            [0.138368, -0.182556, -0.195373, 0.141218, -0.019426, -0.107723],
            [-0.408042, 0.943241, 0.508086, 0.066909, -0.194176, -0.073250],
            [0.247444, -0.287187, -0.205708, 0.155530, -0.062655, -0.248047],
            [0.368553, -0.444835, -0.276908, 0.174764, 0.097103, -0.310859],
            [0.147283, -0.358602, -0.136305, 0.079689, -0.195182, -0.027361],
            [0.245374, -0.326179, -0.176191, 0.046716, -0.066040, 0.024323],
            [-0.456158, -0.193352, 0.561504, 0.083607, -0.022322, -0.050840],
            [0.586864, -0.639106, -0.325885, 0.202692, -0.108419, -0.265541],
            [0.314074, -0.420500, -0.197175, 0.098462, -0.159059, 0.026502],
            [0.033500, -0.164508, 0.026658, 0.009812, -0.055808, 0.053917],
            [0.033463, -0.263068, 0.035273, 0.003374, -0.033101, 0.027794],
            [0.451235, -0.208358, -0.248274, 0.083675, 0.032811, -0.177374],
            [-0.465720, 1.494091, 0.556912, -0.082259, -0.177059, 0.077942],
            [-0.504849, 0.185548, 0.278715, 0.255630, -0.149133, 0.083684],
            [-0.168535, -0.016767, 0.243094, -0.052630, 0.020535, -0.072538],
            [-0.115033, 0.136400, -0.047807, -0.158352, 0.024189, 0.014393],
            [0.241896, -0.018165, -0.150278, -0.038923, 0.085393, -0.113197],
            [-0.026061, 0.074153, -0.068436, -0.086943, 0.060521, -0.010634],
            [-0.025368, 0.048159, -0.027052, 0.058836, -0.046212, -0.005729],
            [0.227339, -0.140210, -0.093105, 0.070251, -0.090819, 0.028934],
            [0.019646, -0.031739, -0.017192, -0.010121, 0.006699, 0.017138],
            [0.079097, -0.257681, 0.027522, 0.027786, -0.064636, 0.058341],
            [-0.401211, 0.307103, 0.253748, 0.133009, -0.194124, 0.077703],
            [-0.025920, 0.005641, 0.061969, -0.132194, 0.100759, 0.043397],
            [-0.350596, -0.139582, 0.391867, -0.021247, -0.057133, -0.064236],
            [0.003972, -0.145681, 0.078279, -0.224907, 0.168069, 0.020009],
            [0.232490, 0.143923, -0.105088, 0.083787, -0.053405, -0.015416],
            [0.120268, 0.261903, -0.220845, 0.016783, -0.095045, 0.016372],
            [0.883672, 1.204221, -0.458387, -0.067950, -0.001974, 0.048429],
            [0.601571, 0.548120, -0.384188, 0.004049, -0.153457, -0.088612],
        ]
    )
    return controls[:, :3], controls[:, 3:]


def spacing_surface(points, source, samples, side, project):
    """The jaw turns back in XZ. Project along the bisector of side and underside."""
    import numpy as np

    def chart(p):
        x, y, z = p.T
        return np.column_stack((x, y, (z + side * x) * np.sqrt(0.5)))

    old, target = chart(points), chart(samples)
    tri, w = project(old, source, target)
    residual = np.einsum("ij,ijk->ik", w, old[tri, 1:]) - target[:, 1:]
    return tri, w, np.linalg.norm(residual, axis=1)


def spacing_tangent(points, motion, hinges, side):
    """Keep the actual grazing triangles on the same side of the outline guard."""
    import numpy as np

    t = np.linspace(0, 1, 17)[:, None, None, None]
    a, b, c = np.moveaxis(points[hinges] + t * motion[hinges], 2, 0)
    normal = np.cross(b - a, c - a)
    y = -side * normal[:, :, 1] / np.linalg.norm(normal, axis=-1)
    return float(y.max())


def space_jaw(
    bm, bands, points, motion, skin, paths, region, delta, layers, blink, plans, tools
):
    """Apply both charts after the mouth solve and before calculating split normals."""
    import numpy as np

    (
        routes,
        flank,
        chart,
        controls,
        flip,
        split,
        guard,
        tangent,
        maps,
        project,
        install,
        position,
        write,
    ) = tools
    hard = set(bands["hard"])
    cells, paths = np.asarray(bands["cells"]), np.asarray(paths)
    follow = routes(paths)
    vertices = list(bm.verts)
    move, key = controls()
    reports = []
    for side in (-1, 1):
        (plan,) = [row for row in plans if side * points[row["nodes"][0], 0] > 0]
        (prior,) = [r for r in bands["lower_relief"] if r["side"] == side]
        shoulder, hinges = flank(plan["nodes"], follow, hard)
        if shoulder.tolist() != prior["shoulder"]:
            raise ValueError("Jaw relief chart has changed")
        free, cuts = chart(plan["nodes"], shoulder, cells, follow, hard)
        if any(
            vertices[i].is_boundary
            or not vertices[i].is_manifold
            or any(f[region] != 1 for f in vertices[i].link_faces)
            for i in free
        ) or any(
            set(row["active"]).intersection(free) for row in bands["cheek_course"]
        ):
            raise ValueError("Jaw spacing left the uncreased cheek")

        reflection = np.array([-side, 1, 1])
        if side < 0:
            left = points[free].copy()
            left_key = motion[free].copy()

        def peak(a):
            return float(np.linalg.norm(a, axis=-1).max())

        if (
            peak(points[free] - left * reflection) > 0.02
            or peak(motion[free] - left_key * reflection) > 0.005
        ):
            raise ValueError("Unmatched jaw spacing charts")
        fitted, offsets, coords, speech = position(
            points, motion, free, reflection, move, key
        )
        if any(abs(blink(p)) > 1e-7 for p in np.vstack((points[free], fitted[free]))):
            raise ValueError("Jaw spacing reached the eye")
        before = points, motion, cells, paths
        after = fitted, offsets, cells, paths
        front, rear = free[[0, 3, 7, 21]], free[[8, 9, 20]]
        peaks = guard(before, after, front, rear) + guard(before, after, shoulder, free)
        contact = [
            tangent(points, motion, hinges, side),
            tangent(fitted, offsets, hinges, side),
        ]
        if (
            not (contact[1] < min(0.02, contact[0]))
            or max(peak(move), peak(move + key)) > 2
            or peak(key) > 0.45
        ):
            raise ValueError("Unstable jaw spacing envelope")
        # This shoulder cell is cut later, during compaction. Sample against
        # its final split without installing that split a second time.
        rim, _, target = split(plan, skin, cells, hard)
        source = np.vstack((skin[~np.isin(skin, rim).all(1)], target[:, ::-side]))
        uv = maps(vertices, layers, points, source, free, fitted[free], side, project)
        for quad in cuts:
            mask, old, new = flip(skin, quad)
            bm.faces.index_update()
            install(
                bm,
                vertices,
                region,
                delta,
                layers,
                old,
                new,
                np.empty(0, int),
                quad,
                lambda *_: ([], [], []),
            )
            skin = np.vstack((skin[~mask], new))
        write(vertices, free, delta, layers, uv, points, motion, coords, speech)
        reports.append(
            {
                "side": side,
                "active": free.tolist(),
                "front": front.tolist(),
                "rear": rear.tolist(),
                "cuts": cuts.tolist(),
                "peaks": peaks,
                "tangent_y": contact,
                "rest_key_open_mm": [peak(x) for x in (move, key, move + key)],
            }
        )
    bands["jaw_spacing"] = reports
    return skin
