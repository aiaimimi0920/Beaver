"""Regularize the visible lower-cheek turn on the validated pinna profile."""


def lower_outline_offset(width, depth, level):
    """Face-height coordinates in, locally tapered displacement in metres out."""
    def fade(value):
        t = max(0., min(1., value))
        return t * t * (3. - 2. * t)

    def bell(x, start, plateau, release, end):
        return (fade((x - start) / (plateau - start))
                * fade((end - x) / (end - release)))

    # The long recessed span and the small outward shoulder both project
    # onto the silhouette. Treating only the welded ear root cannot fix them.
    jaw = (bell(level, .048, .156, .185, .270)
           * bell(depth, -.180, -.066, .020, .090)
           * fade((width - .060) / .065))
    shoulder = (bell(level, .061, .096, .116, .158)
                * bell(depth, -.171, -.103, -.075, -.018)
                * fade((width - .140) / .048))
    lobe = (bell(level, .259, .282, .298, .363)
            * bell(depth, .008, .046, .084, .125)
            * fade((width - .305) / .023) * .60)
    # Carry the upper cheek into the lower pinna without rounding the lobe away.
    junction = (bell(level, .250, .280, .289, .322)
                * bell(depth, .012, .039, .055, .079)
                * bell(width, .249, .277, .302, .322))
    lift = max(0., min(1., (width - .30) / .08))
    return (-.003 * (shoulder + lobe) + .0007 * junction,
            .010 * jaw - .001 * shoulder - .0012 * lobe + .0016 * junction,
            .004 * lobe * lift - .00085 * junction)


def fair_lower_outline(data, eligible):
    """No added edges; preserve both geometric and mouth-pose orientation."""
    from collections import Counter
    from mathutils import Vector
    from mathutils.kdtree import KDTree

    before = [v.co.copy() for v in data.vertices]
    bottom = min(p.z for p in before)
    height = max(p.z for p in before) - bottom
    moves = {}
    for i in sorted(eligible):
        p = before[i]
        side = -1 if p.x < 0 else 1
        x, y, z = lower_outline_offset(abs(p.x) / height, p.y / height,
                                       (p.z - bottom) / height)
        if x or y or z:
            moves[i] = Vector((side * x, y, z))
    if not moves or not all(any(before[i].x * side > 0 for i in moves) for side in (-1, 1)):
        raise ValueError("Missing bilateral lower outline")

    mouth = data.attributes.get("MouthOpenDelta")
    if mouth is None:
        raise ValueError("Missing MouthOpen delta for lower outline")
    triangles = [tuple(f.vertices) for f in data.polygons
                 if any(i in moves for i in f.vertices)]
    uses = Counter(tuple(sorted((i, j))) for f in data.polygons
                   if set(f.vertices).issubset(eligible)
                   for i, j in zip(f.vertices, tuple(f.vertices)[1:] + tuple(f.vertices)[:1]))
    rim = {i for edge, count in uses.items() if count == 1 for i in edge}
    floor = height * .004
    def shape_normal(ids, scale, pose):
        pts = [before[i] + scale * moves[i] if i in moves else before[i]
               for i in ids]
        if pose:
            pts = [p + mouth.data[i].vector for p, i in zip(pts, ids)]
        a, b, c = pts
        return (b - a).cross(c - a)

    templates = [(ids, pose, shape_normal(ids, 0., pose))
                 for ids in triangles for pose in (False, True)]
    def safe(scale):
        for ids, pose, initial in templates:
            new = shape_normal(ids, scale, pose)
            if new.dot(initial) < .32 * initial.length_squared:
                return False
        tree = KDTree(len(eligible))
        for i in eligible:
            p = before[i]
            tree.insert(p + scale * moves[i] if i in moves else p, i)
        tree.balance()
        return not any(
            j != i and (i in rim or j in rim) and (before[i] - before[j]).length >= floor
            for i, move in moves.items()
            for _, j, _ in tree.find_range(before[i] + scale * move, floor)
        )

    for scale in (1., .85, .7, .55, .4):
        if safe(scale):
            break
    else:
        raise ValueError("No safe lower outline deformation")
    for i, move in moves.items():
        data.vertices[i].co = before[i] + scale * move
    data.update()
    return {"vertex_count": len(moves), "scale": scale,
            "checked_triangles": len(triangles), "spacing_floor_m": floor}
