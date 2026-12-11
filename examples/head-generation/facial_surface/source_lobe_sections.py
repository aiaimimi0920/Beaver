"""Fit the lower pinna as paired shallow cross-sections, holding the attachment."""

def shape_lobe_sections(data, roots, protected, prior_normals):
    import numpy as np
    from mathutils import Vector
    from mathutils.kdtree import KDTree

    pts = np.array([tuple(v.co) for v in data.vertices])
    regions = data.attributes["NormalRegion"]
    ear = {47, 48, 147, 148, 157, 158}
    local, fixed, linked = set(), set(protected).union(*map(set, roots)), {}
    all_edges = [tuple(e.vertices) for e in data.edges]
    for f in data.polygons:
        ids = tuple(f.vertices)
        is_ear = regions.data[f.index].value in ear
        (local if is_ear else fixed).update(ids)
        if is_ear:
            for a,b in zip(ids,ids[1:]+ids[:1]):
                linked.setdefault(tuple(sorted((a,b))),[]).append(f.index)
    crease = data.attributes.get("crease_edge")
    if crease:
        fixed.update(i for e in data.edges if crease.data[e.index].value > 0 for i in e.vertices)
    low = pts[:,2].min()
    h = np.ptp(pts[:,2])
    if not np.isfinite(h) or not .05 < h < .50:
        return {"vertices":0}
    depth_origin = (pts[:,1].min()+pts[:,1].max())*.5

    # Pin every edge that supports the established underside at the welded base.
    spans = np.array(all_edges)
    for s, chain in zip((-1,1), roots):
        x = pts[:,0]*s
        base = x[chain[0]]
        for cut in np.arange(base,base+.014,.00025):
            cross = (x[spans[:,0]]>cut) != (x[spans[:,1]]>cut)
            a,b = spans[cross].T
            if len(a):
                t = (cut-x[a])/(x[b]-x[a])
                y = pts[a,1]+t*(pts[b,1]-pts[a,1])
                fixed.update(spans[cross][y >= y.max()-.000015].ravel())

    # The low tip already ends at a supported side silhouette. Preserve its
    # bearing edges too, not just the underside attachment.
    height = pts[:,2]
    for s in (-1,1):
        side_edges = spans[np.all(s*pts[spans,0] >= -.0001,axis=1)]
        for cut in low+h*np.linspace(.265,.292,29):
            cross = (height[side_edges[:,0]]>cut) != (height[side_edges[:,1]]>cut)
            a,b = side_edges[cross].T
            if len(a):
                t = (cut-height[a])/(height[b]-height[a])
                y = pts[a,1]+t*(pts[b,1]-pts[a,1])
                fixed.update(side_edges[cross][y >= y.max()-.000015].ravel())

    def fade(a):
        u = np.clip(a,0.,1.)
        return u*u*(3.-2.*u)

    ids = np.array(sorted(local-fixed),dtype=int)
    if not len(ids):
        return {"vertices":0}
    x,y,z = (pts[ids]/h).T
    y -= depth_origin/h
    z -= low/h
    levels = (.268,.279,.291,.303,.321,.342,.360,.377)
    # Section depths are fractions of head height. Blend front and back displacements
    # across each cup instead of pulling the whole lobe by the same amount.
    front_depth = np.interp(z,levels,(.193,.201,.202,.208,.225,.245,.260,.268))
    back_depth = np.interp(z,levels,(.213,.224,.228,.229,.247,.262,.275,.280))
    front_move = np.interp(z,levels,(0.,-.004,-.002,.0035,.004,.002,-.001,0.))
    back_move = np.interp(z,levels,(0.,.001,.008,.015,.010,.007,.004,0.))
    thickness = fade((y-front_depth)/np.maximum(.016,back_depth-front_depth))
    # Smoothly couple only the outside of the cup. Face, anchorage, cap and lower support stay fixed.
    weight = fade((abs(x)-.314)/.030)*fade((y-.156)/.040)
    # Blend back toward the accepted outer side silhouette beyond the fitted
    # cup, where a positive shift would bulk up the rear profile in projection.
    depth_excess = np.maximum(0., y-back_depth)
    trim = fade((depth_excess-.002)/.022)
    turn = fade((z-.278)/.018)*fade((.358-z)/.030)
    offset = h*weight*((1.-trim)*(front_move+(back_move-front_move)*thickness)
                       -.004*trim*turn)
    mask = abs(offset)>2e-6
    ids,offset = ids[mask],offset[mask]
    if not len(ids) or set(np.sign(pts[ids,0])) != {-1,1}:
        return {"vertices":0}
    moving = set(ids)
    affected = sorted({f for e,fs in linked.items() if moving.intersection(e) for f in fs})
    lookup = {f:i for i,f in enumerate(affected)}
    faces = np.array([tuple(data.polygons[i].vertices) for i in affected],dtype=int)
    if faces.ndim!=2 or faces.shape[1]!=3:
        return {"vertices":0}
    pairs = np.array([(lookup[a],lookup[b]) for fs in linked.values() if len(fs)==2
                      for a,b in [fs] if a in lookup and b in lookup],dtype=int)
    guard_edges = np.array([e for e in linked if moving.intersection(e)],dtype=int)
    delta = np.zeros_like(pts)
    delta[ids,1] = offset
    mouth = np.array([tuple(v.vector) for v in data.attributes["MouthOpenDelta"].data])

    def measure(p):
        a,b,c = p[faces].transpose(1,0,2)
        n = np.cross(b-a,c-a)
        nlen = np.linalg.norm(n,axis=1)
        quality = 3.464101615*nlen/np.maximum(((a-b)**2+(b-c)**2+(a-c)**2).sum(1),1e-18)
        unit = n/np.maximum(nlen,1e-14)[:,None]
        dot = (unit[pairs[:,0]]*unit[pairs[:,1]]).sum(1) if len(pairs) else np.array([])
        d = np.linalg.norm(p[guard_edges[:,0]]-p[guard_edges[:,1]],axis=1)
        return n,quality,dot,d

    poses = [pts,pts+mouth]
    baseline = [measure(x) for x in poses]
    for amount in (1.,.85,.72,.60,.48,.36):
        for p,(n0,q0,c0,d0) in zip(poses,baseline):
            n1,q1,c1,d1 = measure(p+amount*delta)
            if (np.any((n0*n1).sum(1)<.42*(n0*n0).sum(1)) or
                np.any(d1+.00002<np.minimum(d0,.001)) or
                (q1<.20).sum()>(q0<.20).sum() or
                (c1<.087).sum()>(c0<.087).sum() or np.any(c1<np.minimum(c0,.25)-.03)):
                break
        else:
            coords=pts+amount*delta
            tree=KDTree(len(coords))
            for i,point in enumerate(coords):
                tree.insert(Vector(point),i)
            tree.balance()
            if any(j!=i and d+.00002<min(.001,np.linalg.norm(pts[i]-pts[j]))
                   for i in ids for _,j,d in tree.find_range(Vector(coords[i]),.001)):
                continue
            consumed=set(faces.ravel())
            for key in list(prior_normals):
                if key[0] in consumed:
                    del prior_normals[key]
            for i in ids:
                data.vertices[int(i)].co=Vector(coords[i])
            data.update()
            return {"vertices":len(ids),"scale":amount,
                    "max_shift_m":float(max(abs(offset))*amount)}
    return {"vertices":0}

