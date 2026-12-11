"""Soften the geometric lower ear insertion without moving its welded boundary."""


def soften_ear_insertion(mesh, roots, protected, prior_normals):
    from collections import defaultdict
    import numpy as np

    original = np.array([tuple(v.co) for v in mesh.vertices])
    height = np.ptp(original[:, 2])
    if not np.isfinite(height) or not .05 <= height <= .50:
        return {"vertices": 0}
    p = original * (234. / height)
    p[:, 1] -= (p[:, 1].min() + p[:, 1].max()) / 2
    p[:, 2] -= p[:, 2].min()
    tags = np.array([a.value for a in mesh.attributes["NormalRegion"].data])
    ear = np.isin(tags, (47, 48, 147, 148, 157, 158))
    cheek = np.isin(tags, (1, 2))
    fixed = set(protected).union(*map(set, roots))
    edges = defaultdict(list)
    faces = [tuple(f.vertices) for f in mesh.polygons]
    for i, face in enumerate(faces):
        if not ear[i] or len(face) != 3:
            fixed.update(face)
        for a,b in zip(face, face[1:] + face[:1]):
            edges[tuple(sorted((a,b)))].append(i)
    for edge, pair in edges.items():
        if len(pair) != 2 or tags[pair[0]] != tags[pair[1]]:
            fixed.update(edge)
    crease = mesh.attributes.get("crease_edge")
    for e in mesh.edges:
        if e.use_edge_sharp or e.use_seam or (crease and crease.data[e.index].value > 0):
            fixed.update(e.vertices)
    # Depth shifts must not change the already accepted rear outline.
    # Pin both endpoints of hull-crossing edges, not just the sampled point.
    outline = np.array([e for e, fan in edges.items() if any(ear[i] for i in fan)],dtype=int)
    for side in (-1,1):
        for station in np.linspace(.287,.445,96)*234.:
            a,b = outline[(p[outline[:,0],2]>station) != (p[outline[:,1],2]>station)].T
            u,v = p[a],p[b]
            cuts = u+(v-u)*((station-u[:,2])/(v[:,2]-u[:,2]))[:,None]
            eligible = (side*cuts[:,0]>.31*234.) & (.165*234.<cuts[:,1]) & (cuts[:,1]<.37*234.)
            for angle in np.radians((-75.,-60.,-45.)):
                d=side*cuts[:,0]*np.cos(angle)+cuts[:,1]*np.sin(angle)
                if eligible.any():
                    hull = eligible & (d>=d[eligible].max()-.025)
                    fixed.update(a[hull])
                    fixed.update(b[hull])
    x,y,z = p.T
    mask = (70 < abs(x)) & (abs(x) < 91) & (44.8 < y) & (y < 53.8) & (63.7 < z) & (z < 86.8)
    free = np.array([i for i in np.flatnonzero(mask) if i not in fixed],dtype=int)
    if not len(free) or set(np.sign(x[free])) != {-1,1}:
        return {"vertices": 0}
    moving = set(free)
    incident = {i for i, face in enumerate(faces) if moving.intersection(face)}
    active = np.array([e for e in edges if moving.intersection(e)],dtype=int)
    groups = [f for f in edges.values() if len(f)==2 and incident.intersection(f)]
    rows = sorted({i for g in groups for i in g})
    if not rows or any(len(faces[i]) != 3 for i in rows):
        return {"vertices": 0}
    local = {j:i for i,j in enumerate(rows)}
    a,b = np.array([[local[i],local[j]] for i,j in groups],dtype=int).T
    seam = np.array([(ear[i] and cheek[j]) or (cheek[i] and ear[j]) for i,j in groups])
    if not seam.any():
        return {"vertices": 0}
    triangles = np.array([faces[i] for i in rows],dtype=int)
    anim = np.array([tuple(a.vector) for a in mesh.attributes["MouthOpenDelta"].data]) * (234. / height)

    def geometry(q):
        u,v,w = q[triangles].transpose(1,0,2)
        normals = np.cross(v-u,w-u)
        lens = np.maximum(np.linalg.norm(normals,axis=1),1e-12)
        unit = normals / lens[:,None]
        quality = 3.464101615*lens/np.maximum(np.sum((u-v)**2+(v-w)**2+(w-u)**2,axis=1),1e-12)
        angles = np.degrees(np.arccos(np.clip(np.sum(unit[a]*unit[b],axis=1),-1,1)))
        dist = np.linalg.norm(q[active[:,0]]-q[active[:,1]],axis=1)
        return normals,quality,angles,dist

    rest = p.copy()
    poses = (np.zeros_like(p),anim)
    baselines = [geometry(p+pose) for pose in poses]

    def score(q):
        s = 8.*np.sum((q[free,1]-rest[free,1])**2)
        for pose,(normal,q0,a0,d0) in zip(poses,baselines):
            n,quality,angles,dist = geometry(q+pose)
            if (np.any((n*normal).sum(1) < .45*(normal*normal).sum(1)) or
                np.any(dist+.02 < np.minimum(d0,1.)) or
                np.any(quality+.001 < np.minimum(q0,.22)) or
                np.any(angles[~seam] > np.maximum(a0[~seam],55.)+1.5)):
                return float("inf")
            s += .5*(np.sum(np.maximum(angles[seam]-64.,0.)**2) +
                      .6*np.sum(np.maximum(angles[~seam]-44.,0.)**2))
        return s

    base = best = score(p)
    for step in (1.,.5,.25,.125):
        for _ in range(10):
            changed = False
            for i in free:
                old = chosen = p[i,1]
                for proposal in (old-step,old+step):
                    if abs(proposal-rest[i,1]) > 2.5:
                        continue
                    p[i,1] = proposal
                    loss = score(p)
                    if loss+1e-7 < best:
                        chosen,best = proposal,loss
                p[i,1] = chosen
                changed |= chosen != old
            if not changed:
                break
    moved = free[p[free,1] != rest[free,1]]
    if set(np.sign(x[moved])) != {-1,1} or best >= .85*base:
        return {"vertices": 0}
    # Require the high lower-seam fold to improve in both poses.
    after = [geometry(p+pose)[2][seam].max() for pose in poses]
    before = [base[2][seam].max() for base in baselines]
    if any(v > u-3. for u,v in zip(before,after)):
        return {"vertices": 0}

    moved_set = set(moved)
    for i in moved:
        distance = np.linalg.norm(p-p[i],axis=1)
        old_distance = np.linalg.norm(rest-rest[i],axis=1)
        if np.any(distance+.02 < np.minimum(old_distance,1.)):
            return {"vertices": 0}
    touched = {i for face in faces if moved_set.intersection(face) for i in face}
    for key in list(prior_normals):
        if key[0] in touched:
            del prior_normals[key]
    for i in moved:
        mesh.vertices[int(i)].co.y += (p[i,1]-rest[i,1])*height/234.
    mesh.update()
    return {"vertices": len(moved), "fold_before_deg": list(map(float,before)),
            "fold_after_deg": list(map(float,after))}
