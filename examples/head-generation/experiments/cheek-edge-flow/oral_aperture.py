"""A shared elliptical lip rail for Basis and MouthOpen, in millimetres."""


def oral_rails(skin, bag, neutral):
    import numpy as np

    seam = np.intersect1d(skin, bag)
    rim_edges = {}
    for tri in bag[np.isin(bag, seam).sum(1) == 2]:
        for a, b in zip(tri, np.roll(tri, -1)):
            if a in seam and b in seam:
                if a in rim_edges:
                    raise ValueError("Repeated oral boundary edge")
                rim_edges[a] = b
    if len(seam) != 60 or len(rim_edges) != len(seam):
        raise ValueError("Expected a single welded lip seam")
    start = seam[neutral[seam, 0].argmax()]
    ring = [start]
    for _ in range(59):
        ring.append(rim_edges[ring[-1]])
    if len(set(ring)) != 60 or rim_edges[ring[-1]] != start:
        raise ValueError("Branched lip seam")
    ring = np.asarray(ring)
    # Establish orientation from the opposite extremum, not from a
    # half-turn: there are 32 upper and only 28 lower edges.
    if neutral[ring, 0].argmin() == 28:
        ring = ring[(-np.arange(60)) % 60]
    if neutral[ring, 0].argmin() != 32 or neutral[ring[16], 2] <= neutral[ring[46], 2]:
        raise ValueError("Expected 32 upper and 28 lower lip edges")
    # Recover the recessed 2:1 collar from its spokes, not vertex numbers.
    inner = np.setdiff1d(bag[np.isin(bag, ring).any(1)], ring)
    rear = np.setdiff1d(bag[np.isin(bag, inner).any(1)], np.r_[inner, ring])
    if len(inner) != 30 or len(rear) != 30:
        raise ValueError("Expected two recessed oral rings")
    spokes = []
    for lip in ring[::2]:
        (mid,) = np.intersect1d(bag[(bag == lip).any(1)], inner)
        ends = np.intersect1d(bag[(bag == mid).any(1)], rear)
        (end,) = ends[
            np.linalg.norm(2 * neutral[mid] - neutral[lip] - neutral[ends], axis=1)
            < 0.001
        ]
        spokes.append((mid, end))
    collar = np.array(spokes).T
    if len(np.unique(collar)) != 60:
        raise ValueError("Overlapping oral spokes")
    return ring, collar


def oral_ellipse(poses, ring, collar):
    import numpy as np

    x = poses[0, ring, 0]
    i = np.arange(len(ring))
    mirror = (32 - i) % 60
    radius = (x[0] - x[32]) / 2
    if (
        not 13 < radius < 16
        or np.max(abs(x + x[mirror])) > 0.001
        or np.any(np.diff(x[:33]) >= 0)
        or np.any(np.diff(x[np.r_[32:60, 0]]) <= 0)
    ):
        raise ValueError("Mouth rails must be monotone and paired between corners")
    # Match the first six angular steps above and below each corner. The
    # centred tangent is vertical, even though the two rails differ in size.
    station = np.minimum.reduce([i, abs(i - 32), 60 - i])
    half = np.where(i <= 32, 16, 14)
    angle = np.interp(
        station, np.arange(7), [0, 0.08, 0.185, 0.302, 0.428, 0.558, 0.69]
    )
    angle += np.maximum(station - 6, 0) * (np.pi / 2 - 0.69) / (half - 6)
    t = np.cos(angle) * np.where(station == half, 0, np.sign(x))
    arc = np.sin(angle) * np.where(i <= 32, 1, -1)
    center = poses[0, ring[[16, 46]], 2].mean() + 0.24
    shaped = poses[:, ring].copy()
    shaped[:, :, 0] = radius * t
    # Two shallow depth arcs meet at each corner. The jaw recedes most
    # at the lower centre and has no residual pull on either commissure.
    upper, lower = poses[0, ring[[16, 46]], 1]
    contact = upper + 1.47
    open_top = contact - 0.082 - 0.20
    depth = open_top + 3.00
    bowl = 1 - t**2
    shaped[1, :, 1] = depth + np.where(
        arc > 0, open_top - depth, lower - depth
    ) * bowl * (1 - 0.15 * t**2)
    shaped[1, :, 1] += (poses[1, ring[46], 1] - lower) * np.minimum(arc, 0) ** 2
    # Keep the frontal arc independent of the retreat of the corners, sealing
    # only the outermost commissure tips at rest to limit profile penetration.
    seal = np.clip((abs(t) - 0.86) / 0.11, 0, 1)
    taper = 1 - 0.995 * seal**3 * (10 - 15 * seal + 6 * seal**2)
    rise = 0.164 * arc * taper
    # Wrap the closed seam smoothly into the cheek arch while matching the
    # open corner's vertical cheek slope to avoid intermediate-pose kinking.
    wrap = 1.95 * (0.30 * t**2 + 0.70 * t**4)
    shaped[0, :, 1] = contact - 0.50 * rise + wrap
    shaped[0, :, 2] = center + rise
    shaped[1, :, 2] = center - 0.21 * radius + 0.375 * radius * arc
    shaped[1, :, 1] -= np.where(arc < 0, 0.22, 0.14) * (0.375 * radius * arc) * t**4
    result = poses.copy()
    result[:, ring] = shaped
    # The shallow return is just outside the tangent cone of the seam.
    # Flare it towards the throat as the jaw opens.
    inner, rear = collar
    a = arc[::2]
    result[:, rear, 0] = shaped[:, ::2, 0] * 1.056
    result[:, rear, 1] = shaped[:, ::2, 1] + 2.56
    result[:, rear, 2] = shaped[:, ::2, 2] + np.array([[0.65], [0.48]]) * a
    result[0, inner, 0] = shaped[0, ::2, 0] * 1.002
    result[0, inner, 1] = shaped[0, ::2, 1] + 0.14
    result[0, inner, 2] = shaped[0, ::2, 2] + 0.008 * a
    result[1, inner, 0] = shaped[1, ::2, 0] * 1.012
    result[1, inner, 1] = shaped[1, ::2, 1] + 0.46
    result[1, inner, 2] = shaped[1, ::2, 2] + 0.18 * a
    return result


def oral_courses(cells, ring):
    import numpy as np

    edges = np.stack((cells, np.roll(cells, 1, 1)), axis=-1).reshape(-1, 2)
    seen = ring
    courses = []
    for _ in range(5):
        layer = np.setdiff1d(cells[np.isin(cells, seen).any(1)], seen)
        border = edges[np.isin(edges, layer).all(1)]
        if len(layer) != 64 or len(border) != 128:
            raise ValueError("Incomplete oral course")
        chain = [layer[0]]
        for _ in range(63):
            chain.append(
                next(v for v in border[border[:, 0] == chain[-1], 1] if v not in chain)
            )
        if chain[0] not in border[border[:, 0] == chain[-1], 1]:
            raise ValueError("Open skin course")
        courses.append(np.array(chain))
        seen = np.r_[seen, layer]
    return courses, np.unique(np.sort(edges, axis=1), axis=0)


def oral_fair(q, ring, courses, skin, opened, jaw=None):
    import numpy as np

    def ease(t):
        t = np.clip(t, 0, 1)
        return t**3 * (10 - 15 * t + 6 * t**2)

    free = np.concatenate(courses[:4])
    origin = q[ring, 2].mean()
    poles = []
    for i, layer in enumerate(courses[:4]):
        mid = layer[abs(q[layer, 0]) < 1e-6]
        v = q[layer]
        for _ in range((6, 9, 10, 7)[i]):
            v = (2 * v + np.roll(v, 1, 0) + np.roll(v, -1, 0)) / 4
        q[layer] = v
        q[mid, 0] = 0
        bottom, top = mid[q[mid, 2].argsort()]
        influence = np.clip((14 + 1.4 * i - abs(v[:, 0])) / 6, 0, 1)
        # Sample the roll, crest and philtrum separately. Spend an extra
        # station on the convex part rather than bridging it in one chord.
        high = q[top, 2] if opened else q[ring[16], 2] + (1.0, 4.55, 7.65, 11.85)[i]
        if not opened and i:
            # Feather each pad across the cheek instead of abruptly
            # flattening the centre and leaving high shoulders on its sides.
            span = np.clip(abs(v[:, 0]) / (16 + 1.5 * i), 0, 1)
            influence = (1 - span**2) ** 2
        level = np.where(v[:, 2] > q[ring[0], 2], high, q[bottom, 2])
        q[layer, 2] += (0.24 if opened else 1.0) * influence * (level - v[:, 2])
        if not opened and i == 0:
            # Do not let the outer pad climb back above the centre step:
            # it would turn the first strip back on itself in profile.
            q[layer, 2] = np.minimum(q[layer, 2], high)
        if opened:
            poles.extend(mid)
            q[bottom, 1] = q[ring[46], 1] + (-0.29, -0.41, -0.25, 0.35)[i]
            q[top, 1] = q[ring[16], 1] + (-2.14, -4.17, -5.85, -7.12)[i]
        elif i < 3:
            h = q[layer, 2] - origin
            if not i:
                q[layer, 2] += 0.4 * np.clip((h - 0.02) / 1.11, 0, 1)
            else:
                q[layer, 2] -= 0.65 * np.maximum(0, h - (4.7 if i == 1 else 7.8))

    if opened:
        strength = np.where(np.isin(free, poles), 26.0, 0.15)
    else:
        # A rounded pad on the maxilla, rolling into a shallower lower pad.
        # Fade the entire field, including the fifth course and the adjacent
        # jaw, to zero with two continuous derivatives before the nose tip.
        ids = np.setdiff1d(skin, ring)
        x, y, z = q[ids].T
        z = z - origin
        fade = (
            ease((35 - abs(x)) / 12)
            * ease((22 - z) / 8)
            * ease((z + 18) / 9)
            * (y < -70)
        )
        free = ids[fade > 0]
        fade = fade[fade > 0]
        x, y, z = q[free].T
        z = z - origin
        u = abs(x)
        h = q[free, 2] - np.where(z > 0, q[ring[16], 2], q[ring[46], 2])
        roll = np.interp(
            h,
            [
                -19,
                -14,
                -11,
                -8,
                -6,
                -4.5,
                -3,
                -1.6,
                0,
                2,
                4.55,
                7.65,
                11.85,
                16,
                19,
                22,
            ],
            [
                -10,
                -7,
                -3.42,
                -0.4,
                0.62,
                1.0,
                0.94,
                0.62,
                0,
                2.96,
                6.68,
                8.67,
                8.79,
                9.65,
                11.6,
                14,
            ],
        )
        arch = 3.65 * (x / q[ring[0], 0]) ** 2 / (1 + (u / 17.5) ** 4) ** 0.25
        shoulder = 0.63 * (np.hypot(x, 6.8) - 6.8)
        chin = 0.56 * (np.hypot(x, 6) - 6)
        retreat = (
            arch
            + ease((z - 0.15) / 6.4) * (shoulder - arch)
            + ease((-z - 0.1) / 5.4) * (chin - arch)
        )
        cheek = 3.9 + 0.29 * (u - 14) - 0.38 * z + 0.011 * z * z
        # A broad crest below the philtrum. Carry the full roll across
        # the central ten millimetres before turning into the shoulders.
        crest = 1.1 * ease((15 - u) / 10) * np.exp(-(((z - 4.3) / 3.3) ** 2))
        pad = retreat - roll - crest
        target = q[ring[[16, 46]], 1].mean() + pad + ease((u - 10) / 18) * (cheek - pad)
        original = y.copy()
        q[free, 1] += fade * (target - y)
        strength = 2 / np.maximum(0.01, fade) ** 2
        # Meet on one tangent at the commissure, not a continuation of
        # two opposite rolls. Keep the pads independent further inboard.
        corner = 20 * np.isin(free, courses[0]) * ease((u - 9) / 5)
        guide = (
            q[ring[0], 1] + 2.00 * ((u / q[ring[0], 0]) ** 2 - 1) - 0.35 * (z - 0.02)
        )
        q[free, 1] += corner / (strength + corner) * (guide - q[free, 1])
        strength += corner

    faces = skin[np.isin(skin, free).any(1)]
    if not opened:
        border = (np.isin(skin, faces).sum(1) > 1) & ~np.isin(skin, ring).any(1)
        faces = skin[border | np.isin(skin, free).any(1)]
    rim = np.isin(faces, ring).any(1)
    if rim.sum() != 124 or not np.isin(ring, faces[rim]).all():
        raise ValueError("Unexpected skin triangulation around lip")

    # Each row maps vertex depths to one triangle's dY/d(X,Z). Penalise
    # jumps across shared edges, including diagonals. Anchor the seam and
    # include the exterior boundary's tangent in the rest solve.
    def relax(points, movable, patch, weights, stiffness):
        nodes = np.r_[movable, np.setdiff1d(patch, movable)]
        index = np.full(len(points), -1)
        index[nodes] = np.arange(len(nodes))
        tri = index[patch]
        xz = points[patch][:, :, [0, 2]]
        basis = xz[:, 1:] - xz[:, :1]
        if np.any(np.linalg.det(basis) <= 0):
            raise ValueError("Folded skin projection")
        gradient = np.linalg.inv(basis) @ np.array([[-1, 1, 0], [-1, 0, 1]])
        matrix = np.zeros((len(tri), 2, len(nodes)))
        matrix[np.arange(len(tri))[:, None], :, tri] = gradient.transpose(0, 2, 1)
        edges = np.stack((tri, np.roll(tri, 1, 1)), axis=-1).reshape(-1, 2)
        edges.sort(axis=1)
        order = np.lexsort(edges.T)
        pairs = np.flatnonzero((np.diff(edges[order], axis=0) == 0).all(1))
        left, right = order[pairs] // 3, order[pairs + 1] // 3
        jumps = matrix[left] - matrix[right]
        boundary = np.isin(patch, ring).any(1)
        jumps[boundary[left] & boundary[right]] *= stiffness
        if not opened and points is q:
            jumps[boundary[left] ^ boundary[right]] *= 1.20
        operator = jumps.reshape(-1, len(nodes))
        n = len(movable)
        system = operator[:, :n].T @ operator
        points[movable, 1] -= np.linalg.solve(
            system[:, :n] + np.diag(weights), system @ points[nodes, 1]
        )

    relax(q, free, faces, strength, 6 if opened else 7)
    if not opened:
        # Fit a common transverse radius to several adjacent samples rather
        # than pulling a single vertex ahead of the surrounding triangles.
        for row in courses:
            band = row[(q[row, 2] > q[ring[0], 2]) & (abs(q[row, 0]) < 6)]
            r = abs(q[band, 0])
            offset = q[band, 1] - 0.022 * r * r
            mean = np.average(offset, weights=np.exp(-r * r / 10))
            q[band, 1] += (mean - offset) * ease((6 - r) / 4)
        # Carry the jaw support into the wide pose. Distribute the stretch
        # below the lower lip rather than compressing the first chin row.
        jaw[free, 1] += 0.83 * (q[free, 1] - original) * ease((-z - 4) / 3)
        stretch = ease((-z - 3) / 9) * ease((z + 18) / 3) * ease((24 - u) / 8)
        jaw[free, 2] -= 0.55 * stretch * (0.3 + 0.7 * ease(u / 8))
        travel = ease((-z - 1.5) / 2) * ease((z + 18) / 4) * ease((30 - u) / 10)
        lower = free[travel > 0]
        resistance = 4.5 - 4.25 * ease((z[travel > 0] + 7) / 3)
        relax(
            jaw,
            lower,
            skin[np.isin(skin, lower).any(1)],
            resistance / travel[travel > 0] ** 2,
            8,
        )
    for layer in courses[:4]:
        upper_row = layer[q[layer, 2] > q[ring[0], 2]]
        (median,) = upper_row[q[upper_row, 0] == 0]
        if np.any(q[upper_row[upper_row != median], 1] <= q[median, 1]):
            raise ValueError("Recessed upper lip median")
    return free


def oral_tongue(poses, tongue):
    import numpy as np

    # Re-space the existing nine parallels. Put the broadest part below
    # the exposed crown, with a common axis rather than offset equators.
    rings = tongue.reshape(9, 16)
    source = np.arange(16) * np.pi / 8
    rest = poses[0, rings]
    if not np.allclose(
        rest[:, :, 0], rest[:, :1, 0] * np.cos(source), atol=0.001
    ) or np.any(np.diff(rest[:, 0, 2]) <= 0):
        raise ValueError("Unexpected tongue parallels")
    # Meridian 4 points towards the lips. Spend twelve intervals on the
    # visible half and close the back with two mirrored pairs of facets.
    offset = (np.arange(16) - 4 + 8) % 16 - 8
    longitude = np.deg2rad([0, 15, 30, 45, 60, 75, 90, 129, 180])
    angle = np.pi / 2 + np.sign(offset) * longitude[abs(offset)]
    radius = np.array([0.52, 12.10, 12.62, 12.51, 12.14, 11.48, 10.34, 8.43, 3.15])[
        :, None
    ]
    height = np.array([-3.5, -2.76, -1.03, 0.05, 1.06, 1.98, 2.81, 3.49, 3.92])[:, None]
    for opened, q in enumerate(poses):
        _, y, z = q[rings[4, 0]]
        if not opened:
            # Rest the crown below the sightline through the closed seam.
            y += 1.2
            z -= 1.2
        depth = -radius * np.sin(angle) * (1 + 0.06 * opened)
        q[rings, 0] = radius * np.cos(angle)
        q[rings, 1] = y - 1.7 * opened + depth
        q[rings, 2] = z + height - 0.035 * opened * depth


def oral_mapping(data, faces, tags, ring, courses, edges, neutral):
    import numpy as np

    channel = data.uv_layers["UVMap"].data
    original = np.array([loop.uv[:] for loop in channel]).reshape(-1, 3, 2)
    mapped = original.copy()
    free = np.concatenate(courses[:4])
    ids = np.r_[free, ring, courses[4]]
    index = np.full(len(neutral), -1)
    index[ids] = np.arange(len(ids))
    skin = (tags == 1) & np.isin(faces, np.r_[free, ring]).any(1)
    tri = index[faces[skin]]
    if tri.min() < 0:
        raise ValueError("Unknown UV boundary")
    coords = np.zeros((len(ids), 2))
    coords[tri] = original[skin]
    if not np.array_equal(coords[tri], original[skin]):
        raise ValueError("Unexpected UV split in skin patch")
    # In the mirrored skin chart, put the entire old painted bow inside
    # the excluded half-ellipse. The atlas uses a bottom-up V axis.
    # Reconstruct the chart arc from X, independent of the corner lift.
    x = neutral[ring, 0]
    arc = np.sqrt(np.clip(1 - (x / x[0]) ** 2, 0, 1))
    arc[33:] *= -1
    coords[index[ring], 0] = coords[index[ring[16]], 0] + 42 / 1024 * abs(x / x[0])
    coords[index[ring], 1] = 1 - (273 + 7.2 * arc) / 1024
    local = index[edges[np.isin(edges, free).any(1)]]
    graph = np.zeros((len(ids), len(ids)))
    a, b = local.T
    graph[a, b] = graph[b, a] = -1
    np.fill_diagonal(graph, -graph.sum(1))
    # The two mirrored halves share a fixed U at the centreline.
    for axis in (0, 1):
        rows = (
            np.arange(len(free))
            if axis
            else np.flatnonzero(abs(neutral[free, 0]) > 1e-6)
        )
        coords[rows, axis] -= np.linalg.solve(
            graph[np.ix_(rows, rows)], graph[rows] @ coords[:, axis]
        )
    mapped[skin] = coords[tri]
    # Keep every inner wall on its original dark atlas island.

    def signed(uv):
        a, b, c = uv[skin].transpose(1, 0, 2)
        return np.linalg.det(np.stack((b - a, c - a), axis=1))

    mapped = mapped.astype(np.float32)
    if not (
        (mapped >= 0).all()
        and (mapped <= 1).all()
        and (signed(original) * signed(mapped) > 0).all()
    ):
        raise ValueError("Reversed or out-of-bounds oral UV")
    for i in np.flatnonzero((original != mapped).any(2)):
        channel[i].uv = mapped.reshape(-1, 2)[i]


def finish_aperture(data, crown, corners, offsets, faceuv, tools):
    import numpy as np

    rails, ellipse, courses_for, fair, reshape_tongue, mapping, area = tools
    faces = np.array([f.vertices[:] for f in data.polygons])
    tags = np.array([r.value for r in data.attributes["NormalRegion"].data])
    skin, bag = faces[tags == 1], faces[tags == 10]
    motion = data.attributes["MouthOpenDelta"].data
    p = np.array([v.co[:] for v in data.vertices]) * 1000
    poses = np.stack([p, p + np.array([v.vector[:] for v in motion]) * 1000])
    ring, collar = rails(skin, bag, p)
    shaped = ellipse(poses, ring, collar)
    courses, edges = courses_for(np.asarray(crown["cells"]), ring)
    fair(shaped[1], ring, courses, skin, True)
    support = fair(shaped[0], ring, courses, skin, False, shaped[1])
    # Seat the closed lip edges at the original contact height. The open
    # rail keeps its independent jaw travel and rounded corner tangent.
    shaped[0, np.r_[ring, collar.ravel()], 2] -= 0.228
    tongue = np.unique(faces[tags == 11])
    reshape_tongue(shaped, tongue)
    owned = np.r_[ring, collar.ravel(), support, tongue]
    mask = np.isin(faces, owned)
    if set(offsets).intersection(owned) or set(tags[mask.any(1)]) != {1, 10, 11}:
        raise ValueError("Lip support left the oral patch")
    neutral, opened = shaped
    floor = float(area(faces[mask.any(1)], neutral, opened - neutral).min())
    if not floor > 0.49:
        raise ValueError(f"Insufficient MouthOpen area margin: {floor}")
    mapping(data, faces, tags, ring, courses, edges, neutral)
    for i in owned:
        data.vertices[i].co = neutral[i] / 1000
        motion[i].vector = (opened[i] - neutral[i]) / 1000
    data.update()
    uv = data.uv_layers["UV2"].data
    for k in np.flatnonzero(mask):
        v = data.vertices[faces.flat[k]].co
        uv[k].uv = faceuv(v.x, v.z + 0.021)
    # Integrate each lip independently of the cavity, respecting the
    # left/right ridge. Keep all authored lighting outside the patch.
    a, b, c = np.moveaxis(neutral[faces], 1, 0)
    cross = np.cross(b - a, c - a)
    right = (a + b + c)[:, 0] > 0
    result = np.asarray(corners, float).reshape(-1, 3, 3).copy()
    blend = np.ones(len(neutral))
    blend[courses[2]] = 0.75
    blend[courses[3]] = 0.35
    for region in (1, 10, 11):
        for side in (True, False):
            if region == 11 and not side:
                continue
            selected = tags == region
            if region != 11:
                selected &= right == side
            normal = np.zeros_like(neutral)
            np.add.at(normal, faces[selected], cross[selected, None])
            part = mask & selected[:, None]
            n = normal[faces[part]]
            if region == 1:
                # Roll the lighting normal back towards the aperture as
                # the skin meets the liner instead of extending the steep
                # pad tangent across the contact edge.
                ids = faces[part]
                edge = np.isin(ids, ring)
                lip = np.sign(neutral[ids[edge], 2] - neutral[ring[0], 2])
                n[edge, 2] = 0.14 * lip * abs(n[edge, 1])
            n /= np.linalg.norm(n, axis=1, keepdims=True)
            w = blend[faces[part], None]
            n = w * n + (1 - w) * result[part]
            result[part] = n / np.linalg.norm(n, axis=1, keepdims=True)
    crown["aperture"] = {
        "rim": ring.tolist(),
        "support": sorted(owned.tolist()),
        "floor": floor,
        "width_mm": float(np.ptp(neutral[ring, 0])),
        "height_mm": np.ptp(shaped[:, ring, 2], axis=1).tolist(),
    }
    return list(map(tuple, result.reshape(-1, 3)))


def assert_oral_profile(rgba, yaw):
    """Check a native 7x side frame from the mouth review camera, before resizing."""
    import numpy as np

    if yaw not in (-90, 90) or rgba.shape != (835, 932, 4) or rgba.dtype != np.uint8:
        raise ValueError("Expected a native 932x835 RGBA8 mouth profile")
    # From the upper four courses down to the valley. Orient both faces
    # towards +X and exclude only the outer three antialiased samples.
    strip = rgba[70:358, :: (1 if yaw > 0 else -1)]
    opaque = strip[:, :, 3] > 128
    edge = strip.shape[1] - 1 - opaque[:, ::-1].argmax(1)
    depth = edge[:, None] - np.arange(strip.shape[1])
    inside = (depth >= 3) & (depth < 240)
    if not (inside.sum(1) == 237).all() or not opaque[inside].all():
        raise ValueError("Incomplete upper lip silhouette")
    # Both lit and shaded skin have R >= 239. Even a single covered
    # outline subsample drops to R <= 222, without necessarily looking red.
    scratches = inside & (strip[:, :, 0] < 230)
    if scratches.any():
        raise AssertionError(f"Upper lip outline: {scratches.sum()} internal pixels")
