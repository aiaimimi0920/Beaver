"""Rebuild the tiny split rail at the crown without moving the ear seams."""

from source_pinna_retopology import ear_triangle_quality


def rebuild_crown_rail(data, roots, protected, prior_normals, *, lower_bridge=False):
    from collections import Counter
    from functools import lru_cache
    from itertools import combinations

    import bmesh
    from mathutils import Vector
    from mathutils.geometry import closest_point_on_tri

    bm = bmesh.new()
    try:
        bm.from_mesh(data)
        bm.normal_update()
        old = tuple(bm.verts)
        region = bm.faces.layers.int["NormalRegion"]
        delta = bm.verts.layers.float_vector["MouthOpenDelta"]
        crease = bm.edges.layers.float.get("crease_edge")
        uv_layers = tuple(bm.loops.layers.uv.values())
        pinned = {old[i] for i in set(protected).union(*map(set, roots))}
        position = [{v: v.co.copy() for v in old}, {v: v.co + v[delta] for v in old}]

        def pair(a, b):
            return frozenset((a, b))

        def edges(tri):
            return tuple(pair(a, b) for a, b in zip(tri, tri[1:] + tri[:1]))

        def marked(e):
            return not e.is_manifold or not e.smooth or e.seam or (
                crease is not None and e[crease] > 0)

        def is_seed(f, tag):
            if not lower_bridge:
                return ear_triangle_quality(*(v.co for v in f.verts)) < .115
            return any(len(e.link_faces)==2 and all(g[region]==tag for g in e.link_faces)
                       and e.link_faces[0].normal.dot(e.link_faces[1].normal)<.59 for e in f.edges)

        def plan(side, root, tag):
            anchor = old[root[0]].co
            def scope(v):
                if lower_bridge:
                    return (.002 < side*(v.co.x-anchor.x) < .047 and
                            -.013 < v.co.z-anchor.z < .026 and
                            abs(v.co.y-anchor.y) < .028)
                return (.010 < side*(v.co.x-anchor.x) < .044 and
                        .037 < v.co.z-anchor.z < .067 and
                        abs(v.co.y-anchor.y) < .021)
            seeds = [f for f in bm.faces if f[region] == tag and len(f.verts) == 3 and
                     all(scope(v) for v in f.verts) and
                     is_seed(f, tag)]
            options = set()
            for seed in seeds:
                if lower_bridge:
                    frontier={frozenset((seed,))}
                    for _ in range(4):
                        frontier={p|frozenset((g,)) for p in frontier for f in p
                                  for e in f.edges if not marked(e) for g in e.link_faces
                                  if g not in p and g[region]==tag and len(g.verts)==3
                                  and all(scope(v) for v in g.verts)}
                        options.update(frontier)
                near = {v for a in seed.verts for f in a.link_faces if f[region] == tag for v in f.verts}
                carriers = sorted((v for v in near if v not in pinned and scope(v) and
                                   all(not marked(e) for e in v.link_edges) and
                                   len(v.link_faces) <= 8 and
                                   all(f[region] == tag and len(f.verts) == 3 for f in v.link_faces)),
                                  key=lambda v: v.index)
                for k in range(1, 4):
                    for group in combinations(carriers, k):
                        patch = frozenset(f for v in group for f in v.link_faces)
                        if seed in patch and len(patch) <= 17:
                            options.add(patch)
            best = None
            for patch in sorted(options, key=lambda p: (len(p), sorted(f.index for f in p))):
                faces = sorted(patch, key=lambda f: f.index)
                style = faces[0].material_index, faces[0].smooth
                if any((f.material_index, f.smooth) != style for f in faces):
                    continue
                old_tris = [tuple(f.verts) for f in faces]
                counts = Counter(e for t in old_tris for e in edges(t))
                border = {e for e, count in counts.items() if count == 1}
                if not 4 <= len(border) <= 11 or max(counts.values()) > 2:
                    continue
                disposable = [bm.edges.get(tuple(e)) for e in set(counts)-border]
                if any(e is None or marked(e) or any(t not in patch for t in e.link_faces)
                       for e in disposable):
                    continue
                links = {a: b for t in old_tris for a, b in zip(t, t[1:] + t[:1])
                         if pair(a,b) in border}
                if len(links) != len(border):
                    continue
                ring = [min(links, key=lambda v: v.index)]
                while len(ring) < len(border):
                    nxt = links.get(ring[-1])
                    if nxt is None or nxt in ring:
                        break
                    ring.append(nxt)
                if len(ring) != len(border) or links[ring[-1]] != ring[0]:
                    continue
                interior = {v for t in old_tris for v in t} - set(ring)
                if (not interior and not lower_bridge) or interior & pinned or any(
                    f not in patch for v in interior for f in v.link_faces):
                    continue
                uv = {}
                seam_ok = True
                for face in faces:
                    for loop in face.loops:
                        if loop.vert in interior:
                            continue
                        value = tuple(loop[layer].uv.copy() for layer in uv_layers)
                        prior = uv.setdefault(loop.vert, value)
                        seam_ok &= all((a-b).length <= 1e-6 for a, b in zip(value, prior))
                if not seam_ok:
                    continue
                outside = {}
                for e in border:
                    link = bm.edges.get(tuple(e))
                    outer = [tuple(f.verts) for f in link.link_faces if f not in patch]
                    if len(outer) == 1 and len(outer[0]) == 3:
                        outside[e] = outer[0]

                def samples(t, pos, vertices=False):
                    a, b, c = (pos[v] for v in t)
                    result = [(a+b+c)/3,(a+b)/2,(b+c)/2,(c+a)/2]
                    return result + [a,b,c] if vertices else result

                def distance(p, t, pos):
                    return (p-closest_point_on_tri(p, *(pos[v] for v in t))).length

                def unit(t, pos):
                    a,b,c = (pos[v] for v in t)
                    return (b-a).cross(c-a).normalized()

                existing = []
                for pos in position:
                    q0 = [ear_triangle_quality(*(pos[v] for v in t)) for t in old_tris]
                    reliable = [t for t,q in zip(old_tris,q0) if q >= .17]
                    if not reliable:
                        break
                    outer_normals = {e: unit(t,pos) for e,t in outside.items()}
                    outer_floor = {e:min(.38, u.dot(unit(next(t for t in old_tris if e in edges(t)),pos)))-.02
                                   for e,u in outer_normals.items()}
                    existing.append((pos,q0,reliable,outer_normals,outer_floor))
                if len(existing) != 2:
                    continue

                @lru_cache(None)
                def triangle(t):
                    te = set(edges(t))
                    for e in te-border:
                        link = bm.edges.get(tuple(e))
                        if link and any(f not in patch for f in link.link_faces):
                            return None
                    values = []
                    for pos,_,reliable,outer_normals,outer_floor in existing:
                        if any((pos[a]-pos[b]).length < .001 for a,b in te-border):
                            return None
                        q = ear_triangle_quality(*(pos[v] for v in t))
                        if q < .17:
                            return None
                        normal = unit(t,pos)
                        if any(normal.dot(outer_normals[e]) < outer_floor[e] for e in te & outer_floor.keys()):
                            return None
                        for p in samples(t,pos):
                            # The nearest old sliver can face backwards. Check geometry
                            # against every old face and orientation against the stable sheet.
                            if min(distance(p,a,pos) for a in old_tris) > .00065:
                                return None
                            ref = min(reliable,key=lambda a:distance(p,a,pos))
                            if normal.dot(unit(ref,pos)) < .30:
                                return None
                        values.append(q)
                    return values

                @lru_cache(None)
                def paths(a,b):
                    if b-a < 2:
                        return ((),)
                    return tuple(left+right+(t,) for k in range(a+1,b)
                                 for t in [(ring[a],ring[k],ring[b])] if triangle(t) is not None
                                 for left in paths(a,k) for right in paths(k,b))

                def edge_normal_dots(ts, pos):
                    normals = {e:[u] for e,u in [(e,unit(t,pos)) for e,t in outside.items()]}
                    for t in ts:
                        n = unit(t,pos)
                        for e in edges(t):
                            normals.setdefault(e,[]).append(n)
                    return [ns[0].dot(ns[1]) for ns in normals.values() if len(ns)==2]

                for new in paths(0,len(ring)-1):
                    errors, gains, minq = [], [], []
                    for k,(pos,q0,_,_,_) in enumerate(existing):
                        q1 = [triangle(t)[k] for t in new]
                        d0,d1=edge_normal_dots(old_tris,pos),edge_normal_dots(new,pos)
                        if not d0 or not d1:
                            break
                        severe = sum(d<.087 for d in d0)-sum(d<.087 for d in d1)
                        if lower_bridge:
                            folds = sum(d<.5 for d in d0)-sum(d<.5 for d in d1)
                            peak = min(d1)-min(d0)
                            gain = folds+peak
                            if (folds<0 or peak<-.002 or (folds==0 and peak<.085)
                                or severe<0 or sum(q<.20 for q in q1)>sum(q<.20 for q in q0)
                                or sum(q<.35 for q in q1)>sum(q<.35 for q in q0)):
                                break
                        else:
                            gain = sum(q<.2 for q in q0)-sum(q<.2 for q in q1)
                            if gain <= 0 or severe <= 0:
                                break
                        error = max(min(distance(p,t,pos) for t in new)
                                    for a in old_tris for p in samples(a,pos,True))
                        if error > .00065:
                            break
                        errors.append(error)
                        gains.append(gain)
                        minq.append(min(q1))
                    if len(errors) != 2:
                        continue
                    score = (min(gains), len(old_tris)-len(new), -max(errors), min(minq))
                    if best is None or score > best[0]:
                        best = score, faces, new, disposable, interior, uv, style, tag
            return best

        plans = [plan(s,r,t) for s,r,t in zip((-1,1),roots,(47,48))]
        if not all(plans):
            return {"triangles_removed":0}, {}
        idx = {v:i for i,v in enumerate(old)}
        for _, _, tris, _, _, _, _, _ in plans:
            for v in {a for t in tris for a in t}:
                totals = {}
                for f in v.link_faces:
                    if f.smooth:
                        for k in (None, f[region]):
                            totals.setdefault(k,Vector((0,0,0)))
                            totals[k] += f.normal * f.calc_area()
                for k, n in totals.items():
                    if n.length > 1e-12:
                        prior_normals.setdefault((idx[v],k),n.normalized())
        for _, faces, tris, disposable, inner, uv, (material,smooth), tag in plans:
            for f in faces:
                bm.faces.remove(f)
            for e in disposable:
                if not e.link_faces:
                    bm.edges.remove(e)
            for v in sorted(inner,key=lambda v:v.index):
                bm.verts.remove(v)
            for tri in tris:
                f = bm.faces.new(tri)
                f[region], f.material_index, f.smooth = tag, material, smooth
                for loop in f.loops:
                    for layer, value in zip(uv_layers,uv[loop.vert]):
                        loop[layer].uv = value
        bm.verts.index_update()
        remap = {i:v.index for i,v in enumerate(old) if v.is_valid}
        samples = {(remap[i],k):n for (i,k),n in prior_normals.items() if i in remap}
        prior_normals.clear()
        prior_normals.update(samples)
        bm.to_mesh(data)
        data.update()
        return {"triangles_removed":sum(p[0][1] for p in plans),
                "bridge_fold_score" if lower_bridge else "slivers_removed":sum(p[0][0] for p in plans)}, remap
    finally:
        bm.free()

