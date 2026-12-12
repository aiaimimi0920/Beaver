"""Opt-in jaw-only generator pass after ear processing, with fail-closed guards."""
from collections import Counter, defaultdict
import numpy as np
from mathutils import Vector
from mathutils.kdtree import KDTree


def skin_rims(points, tagged_faces, limit=.064):
    counts = Counter(tuple(sorted((a, ids[(i+1) % len(ids)])))
                     for r, ids in tagged_faces if r in (1, 2)
                     for i, a in enumerate(ids))
    graph = defaultdict(set)
    for (a, b), n in counts.items():
        if n == 1:
            graph[a].add(b)
            graph[b].add(a)
    low = min(points[i].z for i in graph)
    start = max((i for i in graph if abs(points[i].x) < .00015 and points[i].z < low + .031),
                key=lambda i: points[i].y)
    out = {}
    for side in (-1, 1):
        ids = [start]
        while side * points[ids[-1]].x < limit:
            choices = graph[ids[-1]] - set(ids[-2:-1])
            if len(ids) == 1:
                choices = {i for i in choices if side * points[i].x > .00015}
            if len(choices) != 1:
                raise ValueError("Jaw rim is not unique")
            nxt = next(iter(choices))
            if side * points[nxt].x <= side * points[ids[-1]].x:
                raise ValueError("Jaw rim reversed")
            ids.append(nxt)
        out[side] = ids
    return out


def snapshot(mesh):
    region = mesh.attributes["NormalRegion"]
    return ([v.co.copy() for v in mesh.vertices],
            [(region.data[f.index].value, tuple(f.vertices)) for f in mesh.polygons])


def solve_station_offsets(points, ids, movable, side):
    # Fit the 3D rail on real, nonuniform stations. Mirror the first point
    # across the fixed chin to represent its tangent without moving the seam.
    x = np.array([points[i].x*side*1000 for i in ids])
    p = np.array([[points[i].y*1000,points[i].z*1000] for i in ids])
    selector = np.array([k for k,i in enumerate(ids) if i in movable])
    n = len(ids)
    if len(selector) < 3:
        raise ValueError("Too few free rail stations")
    K = np.zeros((n-1,n))
    K[0,:2] = [-4/(x[1]-x[0]), 4/(x[1]-x[0])]
    for k in range(1,n-1):
        a,b = x[k]-x[k-1], x[k+1]-x[k]
        factor = 4*(2/(a+b))**.5
        K[k,k-1:k+2] = [factor/a, -factor*(1/a+1/b), factor/b]
    J = K[:,selector]
    # Least squares with a position penalty and one bounded excursion, not
    # independent rail retiming. Keep raw helper coefficients in mm.
    step = np.linalg.solve(J.T@J + np.eye(len(selector))*.35, -J.T@K@p)
    scale = min(1., .8/max(np.linalg.norm(step,axis=1)))
    return {ids[k]:Vector((0,d[0]*scale/1000,d[1]*scale/1000))
            for k,d in zip(selector,step)}


def anchored_jaw_skin(mesh, before_ear):
    points, faces = snapshot(mesh)
    target_points, target_faces = before_ear
    ref = skin_rims(target_points, target_faces)
    cur = skin_rims(points, faces)
    faces_at, neighbors = defaultdict(list), defaultdict(set)
    for tag, ids in faces:
        for i, a in enumerate(ids):
            faces_at[a].append((tag, ids))
            b = ids[(i+1) % len(ids)]
            neighbors[a].add(b)
            neighbors[b].add(a)
    def free(i):
        p = points[i]
        return (.00015 < abs(p.x) < .064 and p.z < 1.567
                and all(tag in (1, 2) and all(points[j].z < 1.567 for j in ids)
                        for tag, ids in faces_at[i]))
    edge_values = {}
    fixed_rim = set()
    for side in (-1, 1):
        ids = cur[side]
        if (target_points[ref[side][0]] - points[ids[0]]).length > .002:
            raise ValueError("Source and final chin landmarks disagree")
        fixed_rim.update(ids)
        edge_values.update(solve_station_offsets(points,ids,{i for i in ids if free(i)},side))
    support = set(edge_values)
    for _ in range(2):
        support |= {j for i in support for j in neighbors[i] if free(j) and j not in fixed_rim}
    weights = {i:[(j, 1/max(.001,(points[i]-points[j]).length)) for j in neighbors[i]]
               for i in support - set(edge_values)}
    displacement = dict(edge_values)
    for _ in range(24):
        displacement = {**edge_values, **{
            i: sum((displacement.get(j, Vector((0,0,0)))*w for j,w in adj), start=Vector((0,0,0)))/sum(w for _,w in adj)
            for i,adj in weights.items()}}
    moved = {i: v for i,v in displacement.items() if v.length>1e-8}
    if not moved:
        raise ValueError("No jaw-only correction")
    offset = moved
    mouth = mesh.attributes["MouthOpenDelta"].data
    floor = 1.
    seen = {ids for i in moved for _,ids in faces_at[i]}
    for ids in seen:
        if len(ids) != 3:
            raise ValueError("Expected triangulated geometry")
        a,b,c = ids
        p,q = points[b]-points[a], points[c]-points[a]
        n = p.cross(q)
        dp,dq = mouth[b].vector-mouth[a].vector, mouth[c].vector-mouth[a].vector
        zero = Vector((0,0,0))
        pp = p+offset.get(b,zero)-offset.get(a,zero)
        qq = q+offset.get(c,zero)-offset.get(a,zero)
        den = n.length_squared
        if den <= 1e-20:
            raise ValueError("Degenerate affected face")
        coeff = (n.dot(pp.cross(qq))/den, n.dot(dp.cross(qq)+pp.cross(dq))/den,
                 n.dot(dp.cross(dq))/den)
        c0,c1,c2 = coeff
        vals = [c0,c0+c1+c2]
        if c2 > 0 and 0 < (t := -c1/(2*c2)) < 1:
            vals.append(c0+c1*t+c2*t*t)
        floor = min(floor,*vals)
    candidate = [p+offset.get(i,Vector((0,0,0))) for i,p in enumerate(points)]
    tree = KDTree(len(candidate))
    for i,p in enumerate(candidate):
        tree.insert(p,i)
    tree.balance()
    min_neighbor = min((dist for i in moved for _,j,dist in tree.find_range(candidate[i],.001)
                       if i!=j and dist+.00002<min(.001,(points[i]-points[j]).length)),
                       default=.001)
    if floor < .30 or min_neighbor < .001:
        return {"applied":False,"mouth_floor":floor,"close_neighbor_mm":min_neighbor*1000,
                "positions":len(moved)}
    for i in moved:
        mesh.vertices[i].co = candidate[i]
    mesh.update()
    return {"applied":True,"mouth_floor":floor,"positions":len(moved),"faces":len(seen),
            "max_move_mm":max(d.length for d in moved.values())*1000}
