"""Fair the visible perimeter of the single-layer face shell before final normals."""


def fair_face_perimeter(data, calibration):
    """Relax the exterior curve, not eye/mouth openings or ear attachments."""
    from collections import Counter, defaultdict
    from math import degrees
    from mathutils import Vector
    from mathutils.kdtree import KDTree

    base = [v.co.copy() for v in data.vertices]
    regions = data.attributes["NormalRegion"]
    mouth = data.attributes["MouthOpenDelta"]
    faces = [tuple(f.vertices) for f in data.polygons]
    incident, links = defaultdict(list), defaultdict(set)
    edges = Counter()
    for j, f in enumerate(faces):
        for a,b in zip(f, f[1:] + f[:1]):
            incident[a].append(j)
            links[a].add(b)
            links[b].add(a)
            edges[tuple(sorted((a,b)))] += 1
    rim = defaultdict(set)
    for (a,b), count in edges.items():
        if count == 1:
            rim[a].add(b)
            rim[b].add(a)

    height = calibration["height_m"]
    origin = calibration["origin_y_m"] - .021
    skin = {i for i in incident if all(regions.data[j].value in (1,2) for j in incident[i])}
    # The rear chin origin is on the outside opening, behind the mouth rings.
    seeds = [i for i in rim if i in skin and abs(base[i].x) < 1e-7
             and base[i].z < origin + height*.15]
    if not seeds:
        raise ValueError("Missing exterior face perimeter")
    seed = max(seeds, key=lambda i: base[i].y)
    chain = [seed]
    prev, at = seed, min(rim[seed])
    while at != seed:
        if at in chain or len(rim[at]) != 2:
            raise ValueError("Expected one exterior face perimeter")
        chain.append(at)
        prev, at = at, next(iter(rim[at] - {prev}))
    if len(chain) < 24:
        raise ValueError("Exterior face perimeter resolved an internal opening")

    def turn(p,a,b):
        u,v = p-a,b-p
        return degrees(u.angle(v)) if min(u.length,v.length) > 1e-10 else 180

    windows = {}
    for j,i in enumerate(chain):
        a,b = chain[j-1],chain[(j+1)%len(chain)]
        if {a,i,b} - skin:
            continue
        x,y,z = base[i]
        h = (z-origin)/height
        # Work on the lower rear edge and the upper visible arch. Preserve
        # the established cheek-to-ear transition wherever it is shared.
        limit = .0032 if h < .31 else .0020 if h > .60 else 0
        if limit:
            windows[i] = (a,b,limit)
    pos = list(base)
    for _ in range(6):
        result = list(pos)
        for i,(a,b,cap) in windows.items():
            l0,l1 = (base[i]-base[a]).length,(base[b]-base[i]).length
            if min(l0,l1)<1e-8:
                continue
            center = pos[a].lerp(pos[b], l0/(l0+l1))
            delta = pos[i].lerp(center,.62) - base[i]
            if abs(base[i].x) < 1e-7:
                delta.x = 0
            if delta.length > cap:
                delta *= cap/delta.length
            result[i] = base[i]+delta
        pos = result
    # Sculpt a low-order jaw arc in the geometry, not in projection. Hold
    # the center tip in XYZ and decay the correction before the ear weld.
    jaw = {seed}
    for side in rim[seed]:
        prev, at = seed, side
        while at in windows and abs(base[at].x) < height*.334 and base[at].z-origin < height*.32:
            if at in jaw:
                break
            jaw.add(at)
            prev, at = at, next(iter(rim[at] - {prev}))
    anchor = base[seed] - pos[seed]
    for i in jaw:
        x = abs(pos[i].x)
        t = max(0., 1.-(x/(.115*height))**2)**2
        u = min(1., x/(.334*height))
        g = 16*u*u*(1.-u)**2
        # The neutral chin is fixed; the middle span is eased downward.
        pos[i].y += t*anchor.y - .0085*height*g*(u-.5)
        pos[i].z += t*anchor.z - .0165*height*g
    pos[seed] = base[seed].copy()
    shifts = {i:pos[i]-base[i] for i in windows if (pos[i]-base[i]).length > .00008}
    # Carry the correction into the adjacent skin, fading across one band
    # to avoid leaving a thin ridge immediately inside the corrected outline.
    outline = set(chain)
    for i in sorted({k for j in shifts for k in links[j]} - outline):
        if i not in skin or i in rim or abs(base[i].x) < 1e-7:
            continue
        near = sorted(links[i] & shifts.keys())
        if near:
            shifts[i] = sum((shifts[j] for j in near), Vector()) * (.35/len(near))

    def normal(points, face, factor=0):
        a,b,c = (points[i] + mouth.data[i].vector * factor for i in face)
        return (b-a).cross(c-a)
    changed = sorted({j for i in shifts for j in incident[i]})
    prior = {factor: {j:normal(base,faces[j],factor) for j in changed} for factor in (0,1)}
    skin_order = sorted(skin)
    zone = outline & skin
    accepted = False
    for scale in (1,.8,.6,.4,.2):
        test = list(base)
        for i,d in shifts.items():
            test[i] = base[i]+d*scale
        if any(normal(test,faces[j],factor).dot(n) < .24*n.length_squared
               for factor, rows in prior.items() for j,n in rows.items()):
            continue
        tree = KDTree(len(skin_order))
        for i in skin_order:
            tree.insert(test[i],i)
        tree.balance()
        if any(k != i and (base[k]-base[i]).length >= height*.004
               for i in zone for _, k,_ in tree.find_range(test[i],height*.004)):
            continue
        accepted = True
        break
    if not accepted:
        return {"vertices":0, "reason":"protected_pose_or_spacing"}
    for i in shifts:
        data.vertices[i].co = test[i]
    data.update()
    before = [turn(base[i],base[a],base[b]) for i,(a,b,_) in windows.items()]
    after = [turn(test[i],test[a],test[b]) for i,(a,b,_) in windows.items()]
    return {"vertices":len(shifts),"boundary_vertices":len(set(shifts)&outline),
            "max_turn_before_deg":max(before,default=0),
            "max_turn_after_deg":max(after,default=0),
            "rms_turn_before_deg":(sum(t*t for t in before)/max(1,len(before)))**.5,
            "rms_turn_after_deg":(sum(t*t for t in after)/max(1,len(after)))**.5,
            "max_motion_m":max((d.length*scale for d in shifts.values()),default=0)}
