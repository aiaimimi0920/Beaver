"""Round the upper pinna by tapering lateral reach independently of ear height."""


def round_pinna_silhouette(data, roots, protected, prior_normals, *, front_arc=False):
    import numpy as np
    from mathutils import Vector
    from mathutils.kdtree import KDTree

    points = np.array([tuple(v.co) for v in data.vertices])
    regions = data.attributes["NormalRegion"]
    is_ear = {47, 48, 147, 148, 157, 158}
    ear, fixed, edges = set(), set(protected).union(*map(set, roots)), {}
    for face in data.polygons:
        ids = tuple(face.vertices)
        is_local = regions.data[face.index].value in is_ear
        (ear if is_local else fixed).update(ids)
        if is_local:
            for a, b in zip(ids, ids[1:] + ids[:1]):
                edges.setdefault(tuple(sorted((a, b))), []).append(face.index)
    crease = data.attributes.get("crease_edge")
    for e in data.edges:
        if crease and crease.data[e.index].value > 0:
            fixed.update(e.vertices)
    min_z = points[:, 2].min()
    h = np.ptp(points[:, 2])
    if not np.isfinite(h) or h < .05 or h > .50:
        return {"vertices": 0}
    ids = np.array(sorted(ear - fixed), dtype=int)
    if not len(ids):
        return {"vertices": 0}
    x = abs(points[ids, 0]) / h
    z = (points[ids, 2] - min_z) / h

    # The upper ear should rise without continuing to flare
    # laterally; no edits below the upper-bowl transition or at its insertion.
    def taper(t):
        t = np.clip(t, 0., 1.)
        return t*t*(3.-2.*t)

    lateral = np.maximum(0., x - .444)
    strength = taper((z - .419) / .123) * taper((x - .444) / .048)
    dx = -.87 * h * lateral * strength
    dy = -.017 * h * strength * taper((z - .452) / .085)
    dz = np.zeros_like(dx)
    if front_arc:
        # Keep the visible low bridge stationary while tapering the width of
        # the upper shell along height-resolved control stations.
        levels = (.417, .443, .463, .483, .503, .523, .546)
        reach = np.interp(z, levels, (0., .006, .012, .019, .027, .039, .048))
        lateral = taper((x-.384)/.078)
        dx = -h * reach * lateral
        dz = -.012 * h * lateral * taper((z-.469)/.078)
        center_y = (points[:,1].max()+points[:,1].min())*.5
        cup_depth = (points[ids,1]-center_y)/h
        dy = np.minimum(-dx*.07*(1.-.35*taper((cup_depth-.245)/.055)),
                        points[:,1].max()-points[ids,1])
    moved = abs(dx) > 2e-6
    ids, dx, dy, dz = ids[moved], dx[moved], dy[moved], dz[moved]
    if not len(ids) or set(np.sign(points[ids, 0])) != {-1, 1}:
        return {"vertices": 0}
    moving = set(ids)
    affected = sorted({i for e, ff in edges.items() if moving.intersection(e) for i in ff})
    lookup = {f: i for i, f in enumerate(affected)}
    faces = np.array([tuple(data.polygons[i].vertices) for i in affected], dtype=int)
    if faces.ndim != 2 or faces.shape[1] != 3:
        return {"vertices": 0}
    pairs = np.array([[lookup[i], lookup[j]] for ff in edges.values()
                      if len(ff) == 2 for i, j in [ff] if i in lookup and j in lookup], dtype=int)
    spans = np.array([e for e in edges if moving.intersection(e)], dtype=int)
    offsets = np.zeros_like(points)
    offsets[ids, 0] = dx * np.sign(points[ids, 0])
    offsets[ids, 1] = dy
    offsets[ids, 2] = dz
    anim = np.array([tuple(a.vector) for a in data.attributes["MouthOpenDelta"].data])
    poses = (points, points + anim)

    def geometry(p):
        a,b,c = p[faces].transpose(1,0,2)
        n = np.cross(b-a,c-a)
        length = np.linalg.norm(n,axis=1)
        u = n / np.maximum(length,1e-14)[:,None]
        quality = 3.464101615 * length / np.maximum(((a-b)**2+(b-c)**2+(a-c)**2).sum(1),1e-18)
        dot = (u[pairs[:,0]] * u[pairs[:,1]]).sum(1) if len(pairs) else np.array([])
        d = np.linalg.norm(p[spans[:,0]]-p[spans[:,1]],axis=1)
        return n, quality, dot, d

    def valid(candidate, original):
        n1,q1,dot1,len1 = candidate
        n0,q0,dot0,len0 = original
        return (np.all((n1*n0).sum(1) >= .35*(n0*n0).sum(1)) and
                np.all(len1 + .00002 >= np.minimum(len0,.001)) and
                (q1 < .20).sum() <= (q0 < .20).sum() and
                np.all(dot1 >= np.minimum(dot0,.087)-.025) and
                (dot1 < .087).sum() <= (dot0 < .087).sum())

    bases = [geometry(p) for p in poses]
    for scale in (1., .85, .72, .6, .48, .36):
        delta = scale * offsets
        if not all(valid(geometry(p+delta), base) for p,base in zip(poses,bases)):
            continue
        moved_co = points+delta
        tree = KDTree(len(moved_co))
        for i,p in enumerate(moved_co):
            tree.insert(Vector(p),i)
        tree.balance()
        if any(j != i and distance + .00002 < min(.001,np.linalg.norm(points[i]-points[j]))
               for i in ids for _,j,distance in tree.find_range(Vector(moved_co[i]),.001)):
            continue
        # Recompute normals around this shaped cap. The old normal samples
        # are only valid for connectivity-only edits away from the cap.
        cap_vertices = set(faces.ravel())
        for key in list(prior_normals):
            if key[0] in cap_vertices:
                del prior_normals[key]
        for i in ids:
            data.vertices[int(i)].co = Vector(moved_co[i])
        data.update()
        return {"vertices": len(ids), "scale": scale,
                "max_shift_m": float(np.linalg.norm(delta[ids],axis=1).max())}
    return {"vertices": 0}

