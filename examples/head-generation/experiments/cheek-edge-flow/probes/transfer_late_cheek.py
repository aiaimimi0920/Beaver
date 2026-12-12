"""Opt-in transfer of authored cheek samples after adaptive ear work."""
def cheek_chart_field(mesh):
    import bpy
    base = [v.co.copy() for v in mesh.vertices]
    old = [tuple(range(35+13*j,42+13*j)) for j in range(5)]
    grid = [row[:-1] for row in old]+[tuple(range(274,280)),tuple(range(246,252)),tuple(range(218,224))]
    faces = [(a,b,d,c) for u,v in zip(grid,grid[1:]) for (a,b),(c,d) in zip(zip(u,u[1:]),zip(v,v[1:]))]
    scratch = mesh.copy()
    try:
        rechart_fold_transition(scratch, apply=True)
        displacement = [v.co-p for v,p in zip(scratch.vertices,base)]
    finally:
        bpy.data.meshes.remove(scratch)
    return base, displacement, faces

def transfer_late_cheek(mesh, field, prior, ear_fit):
    from collections import Counter
    from math import isfinite
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    from mathutils.kdtree import KDTree
    from mathutils.geometry import barycentric_transform
    base, displacement, quads = field
    tri = [t for a,b,c,d in quads for t in ((a,b,c),(a,c,d))]
    bvh = BVHTree.FromPolygons(base,tri,all_triangles=True)
    pos = [v.co.copy() for v in mesh.vertices]
    region = mesh.attributes["NormalRegion"].data
    mouth = mesh.attributes["MouthOpenDelta"].data
    motion = [v.vector.copy() for v in mouth]
    faces = [tuple(f.vertices) for f in mesh.polygons]
    crease = mesh.attributes.get("crease_edge")
    fixed = {i for f,r in zip(faces,region) if r.value != 1 for i in f}
    tree = KDTree(len(pos))
    for i,p in enumerate(pos):
        tree.insert(p,i)
    tree.balance()
    for ear in ear_fit:
        for x,y,z in ear["root_positions"]+[ear["lower_bridge_root_position"]]:
            _,i,d = tree.find(Vector((x,y,z-.021)))
            if d >= .000002:
                raise ValueError("Missing supported ear anchor")
            fixed.add(i)
    fixed.update(i for i,_ in prior)
    for name in ("EarSidePriorAll","EarSidePriorSkin","EarSidePriorSeam"):
        layer = mesh.attributes.get(name)
        if layer:
            fixed.update(i for i,value in enumerate(layer.data) if value.vector.length > 1e-8)
    protected_faces = {j for j,f in enumerate(faces) if fixed.intersection(f)}
    # Freeze all corners of protected faces, including their incident triangles:
    # the normal computation consumes adjacent triangle areas, not just ear faces.
    protected_vertices = {i for j in protected_faces for i in faces[j]}
    collar = {i for f in faces if protected_vertices.intersection(f) for i in f}
    uses = Counter(tuple(sorted((a,b))) for f in faces for a,b in zip(f,f[1:]+f[:1]))
    for e in mesh.edges:
        if e.use_seam or e.use_edge_sharp or uses[tuple(sorted(e.vertices))]!=2 or (
                crease and crease.data[e.index].value>1e-6):
            collar.update(e.vertices)
    for layer in mesh.uv_layers:
        seen = {}
        for loop,value in zip(mesh.loops,layer.data):
            i = loop.vertex_index
            if i in seen and (seen[i]-value.uv).length > .000001:
                collar.add(i)
            seen.setdefault(i,value.uv.copy())
    proposals = {}
    for i,p in enumerate(pos):
        if i in collar or abs(p.x)<.001:
            continue
        sign = 1 if p.x>0 else -1
        query = Vector((abs(p.x),p.y,p.z))
        nearest,_,j,d = bvh.find_nearest(query,.0025)
        if j is None:
            continue
        a,b,c = tri[j]
        # The chart lives on only one face side. Mirror explicitly and fade
        # local offsets to zero off the authoring surface rather than snapping.
        delta = barycentric_transform(nearest,base[a],base[b],base[c],
                                      displacement[a],displacement[b],displacement[c])
        delta.x *= sign
        delta *= (1-(d/.0025)**2)**2
        n = mesh.vertices[i].normal
        delta -= n*delta.dot(n)
        if delta.length > .0004:
            delta *= .0004/delta.length
        if delta.length > .000005:
            proposals[i] = delta
    affected = [f for f in faces if proposals.keys() & set(f)]
    if not affected:
        return {"applied":False,"reason":"protected collar leaves no displacement"}
    def normal(points,f):
        a,b,c=(points[i] for i in f)
        return (b-a).cross(c-a)
    normals = [normal(pos,f) for f in affected]
    def minimum(points,f,n):
        a,b,c=f
        e,g=points[b]-points[a],points[c]-points[a]
        de,dg=motion[b]-motion[a],motion[c]-motion[a]
        q0=n.dot(e.cross(g))/n.length_squared
        q1=n.dot(de.cross(g)+e.cross(dg))/n.length_squared
        q2=n.dot(de.cross(dg))/n.length_squared
        t=-q1/(2*q2) if q2>0 else -1
        return min(q0,q0+q1+q2,q0+(q1+q2*t)*t if 0<t<1 else q0)
    def quality(points,f):
        a,b,c=(points[i] for i in f)
        return (b-a).cross(c-a).length/((a-b).length_squared+(b-c).length_squared+(c-a).length_squared)
    before = min(minimum(pos,f,n) for f,n in zip(affected,normals))
    if not isfinite(before) or before<=0:
        raise ValueError("Invalid baseline pose")
    report = {"applied":False,"protected_faces":len(protected_faces),"locked_vertices":len(collar),
              "potential_vertices":len(proposals),"affected_faces":len(affected),
              "mouth_floor_before":before,"trials":[]}
    for strength in (1.,.5,.25):
        candidate = [p+proposals[i]*strength if i in proposals else p for i,p in enumerate(pos)]
        after = min(minimum(candidate,f,n) for f,n in zip(affected,normals))
        quality_ratio = min(quality(candidate,f)/quality(pos,f) for f in affected)
        min_edge = min((candidate[a]-candidate[b]).length for a,b in uses
                       if a in proposals or b in proposals)
        report["trials"].append({"strength":strength,"mouth_floor":after,
                                 "min_quality_ratio":quality_ratio,"min_edge_m":min_edge})
        if after < before-1e-7 or quality_ratio < .94 or min_edge < .0008:
            continue
        for i in proposals:
            mesh.vertices[i].co = candidate[i]
        mesh.update()
        report.update(applied=True, moved_vertices=len(proposals),
                      max_move_m=max((candidate[i]-pos[i]).length for i in proposals))
        break
    return report
