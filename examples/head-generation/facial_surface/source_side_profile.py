"""Keep frontal shape fixed while refining the lower sagittal contour."""


def side_profile_offset(z):
    from math import sin, pi
    # Round just the chin and the short transition below the lip.
    # A single broad peak avoids a scallop at every height station.
    if not 0 <= z < .132:
        return 0.0
    peak = .007 + .012 * sin(pi*z/.168)
    fade = min(1.0, max(0.0, (z-.082)/.050))
    return peak*(1-fade*fade*(3-2*fade))


def shape_sagittal_profile(coords, skin, full_faces, rim, height):
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    from mathutils.kdtree import KDTree

    def ease(t):
        t = min(1.0, max(0.0, t))
        return t*t*(3-2*t)

    surface = BVHTree.FromPolygons(coords, skin, all_triangles=True)
    lo = min(p.z for p in coords)
    front = min(p.y for p in coords) - height
    rearmost = KDTree(len(rim))
    for i in rim:
        rearmost.insert(coords[i],i)
    rearmost.balance()
    axis = surface.ray_cast(Vector((0,front,lo+.048*height)),Vector((0,1,0)),3*height)[0]
    if axis is None:
        return {}
    used = {i for f in full_faces for i in f}
    result = {}
    for i in used - rim:
        p = coords[i]
        h = (p.z-lo)/height
        d = (p.y-axis.y)/height
        if not (0 <= h < .132 and -.18 < d < .10):
            continue
        x = abs(p.x)/height
        if x > .225:
            continue
        rim_weight = ease(rearmost.find(p)[2]/(.052*height))
        lateral = 1-ease((x-.023)/.202)
        depth = 1-ease((d-.016)/.084)
        offset = height*side_profile_offset(h)*rim_weight*lateral*depth
        if offset > 1e-8:
            q = p.copy()
            q.y += offset
            result[i] = q
    return result
