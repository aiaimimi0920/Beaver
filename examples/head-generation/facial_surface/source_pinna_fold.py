"""Fair the folded lower pinna while pinning the shared face seam."""


def lower_pinna_weight(lateral, depth, height):
    """Weight in the welded attachment frame; distances are metres."""
    def bell(x, lo, rise, fall, hi):
        def smooth(t):
            t = max(0., min(1., t))
            return t * t * (3. - 2. * t)
        return smooth((x - lo) / (rise - lo)) * smooth((hi - x) / (hi - fall))

    return (bell(height, -.008, -.003, .004, .022)
            * bell(lateral, -.002, .001, .011, .023)
            * bell(depth, -.002, .002, .012, .022))


def fair_lower_pinna(data, roots, bridge):
    """Relax only ear vertices; preserve connectivity, face poses and rim spacing."""
    from collections import Counter, defaultdict
    from mathutils import Vector
    from mathutils.kdtree import KDTree

    ear_regions = {47, 48, 147, 148, 157, 158}
    fixed = set(bridge)
    for chain in roots:
        fixed.update(chain)
    memberships, links, uses = defaultdict(set), defaultdict(set), Counter()
    region = data.attributes["NormalRegion"].data
    for face in data.polygons:
        ids = tuple(face.vertices)
        for i, j in zip(ids, ids[1:] + ids[:1]):
            memberships[i].add(region[face.index].value)
            links[i].add(j)
            links[j].add(i)
            uses[tuple(sorted((i, j)))] += 1
    before = [v.co.copy() for v in data.vertices]
    height = max(p.z for p in before) - min(p.z for p in before)
    anchors = [before[chain[0]] for chain in roots]
    active = {}
    for i, point in enumerate(before):
        if i in fixed or not memberships[i] or not memberships[i] <= ear_regions:
            continue
        anchor = anchors[0 if point.x < 0 else 1]
        weight = lower_pinna_weight(abs(point.x) - abs(anchor.x),
                                    point.y - anchor.y, point.z - anchor.z)
        if weight:
            active[i] = .30 * weight
    if not all(any(before[i].x * side > 0 for i in active) for side in (-1, 1)):
        raise ValueError("Missing bilateral lower pinna")

    nearby = {i for i, rs in memberships.items() if rs & (ear_regions | {1, 2})}
    rim = {i for edge, count in uses.items() if count == 1 for i in edge}
    links = {i: [(j, 1. / max(.001, (before[i] - before[j]).length))
                 for j in sorted(links[i])] for i in active}
    mouth = data.attributes["MouthOpenDelta"].data
    triangles = [tuple(f.vertices) for f in data.polygons
                 if any(i in active for i in f.vertices)]

    def cross(points, face, pose):
        a, b, c = [points[i] + mouth[i].vector if pose else points[i] for i in face]
        return (b - a).cross(c - a)

    faces = [(f, pose, cross(before, f, pose)) for f in triangles
             for pose in (False, True)]
    floor = max(.001, height * .004)

    def safe(points):
        if any(cross(points, f, pose).dot(norm) < .33 * norm.length_squared
               for f, pose, norm in faces):
            return False
        tree = KDTree(len(nearby))
        for j in sorted(nearby):
            tree.insert(points[j], j)
        tree.balance()
        return not any(j != i and (i in rim or j in rim)
                       and (before[i] - before[j]).length >= floor
                       for i in active for _, j, _ in tree.find_range(points[i], floor))

    current = before[:]
    for _ in range(10):
        targets = {}
        for i, strength in active.items():
            row = links[i]
            avg = sum((current[j] * w for j, w in row), Vector()) / sum(w for _, w in row)
            delta = current[i].lerp(avg, strength) - before[i]
            if delta.length > .0016:
                delta = delta.normalized() * .0016
            targets[i] = before[i] + delta
        for scale in (1., .70, .45, .25, .10):
            candidate = current[:]
            for i, target in targets.items():
                candidate[i] = current[i].lerp(target, scale)
            if safe(candidate):
                current = candidate
                break
        else:
            break
    for i in active:
        data.vertices[i].co = current[i]
    data.update()
    return {"vertices": len(active), "checked_triangles": len(triangles),
            "maximum_displacement_m": max((current[i] - before[i]).length for i in active),
            "face_seam_fixed": True, "topology_unchanged": True}
