"""Lower-lobe form anchored to the welded insertion, not to mesh indices."""


def lower_lobe_fullness(lateral, depth, height):
    def bell(x, a, b, c, d):
        def fade(t):
            t = max(0., min(1., t))
            return t * t * (3. - 2. * t)
        return fade((x - a) / (b - a)) * fade((d - x) / (d - c))

    w = (bell(lateral, 0., .004, .015, .030)
         * bell(depth, -.001, .004, .012, .026)
         * bell(height, -.008, -.002, .003, .023))
    return (.007 * w, 0., -.003 * w)


def shape_lower_lobes(data, roots, bridge):
    """Broaden and lower both existing lobes without widening the jaw."""
    from mathutils import Vector
    from mathutils.kdtree import KDTree

    ear = {47, 48, 147, 148, 157, 158}
    fixed = set(bridge).union(*map(set, roots))
    membership = [set() for _ in data.vertices]
    region = data.attributes["NormalRegion"].data
    for f in data.polygons:
        for i in f.vertices:
            membership[i].add(region[f.index].value)
    before = [v.co.copy() for v in data.vertices]
    anchors = [before[ids[0]] for ids in roots]
    offset = {}
    for i, p in enumerate(before):
        if i in fixed or not membership[i] or not membership[i] <= ear:
            continue
        side = -1 if p.x < 0 else 1
        anchor = anchors[(side + 1) // 2]
        x, y, z = lower_lobe_fullness(abs(p.x) - abs(anchor.x), p.y - anchor.y,
                                     p.z - anchor.z)
        if x or y or z:
            offset[i] = Vector((side * x, y, z))
    mouth = data.attributes["MouthOpenDelta"].data
    affected = [tuple(f.vertices) for f in data.polygons
                if any(i in offset for i in f.vertices)]

    def face_cross(coords, ids, pose):
        a, b, c = [coords[i] + mouth[i].vector if pose else coords[i] for i in ids]
        return (b - a).cross(c - a)

    faces = [(ids, pose, face_cross(before, ids, pose)) for ids in affected
             for pose in (False, True)]
    nearby = [i for i, kinds in enumerate(membership) if kinds & (ear | {1, 2})]
    for scale in (1., .92, .84, .76, .68, .52, .36):
        candidate = before[:]
        for i, move in offset.items():
            candidate[i] = before[i] + scale * move
        if any(face_cross(candidate, ids, pose).dot(n) < .42 * n.length_squared
               for ids, pose, n in faces):
            continue
        tree = KDTree(len(nearby))
        for j in nearby:
            tree.insert(candidate[j], j)
        tree.balance()
        # Include the visible brim and shared seam even if an edge has two faces.
        if any(j != i and distance + .00002 < min(.001, (before[i] - before[j]).length)
               for i in offset for _, j, distance in tree.find_range(candidate[i], .001)):
            continue
        break
    else:
        raise ValueError("Lower lobe shaping could not preserve spacing and orientation")
    for i in offset:
        data.vertices[i].co = candidate[i]
    data.update()
    return {"scale": scale, "vertices": len(offset), "topology_unchanged": True}
