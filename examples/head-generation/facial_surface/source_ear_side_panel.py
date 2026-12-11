"""Sparse chart triangulation on the skin panel surrounding the closed ear root."""


def rebuild_ear_side_panel(data, roots, protected):
    import math
    from collections import Counter

    import bmesh
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    from mathutils.geometry import delaunay_2d_cdt

    def edges(tri):
        return [tuple(sorted((a, b))) for a, b in zip(tri, tri[1:] + tri[:1])]

    def cross(a, b, c):
        u, v = b - a, c - a
        return u.x * v.y - u.y * v.x

    def normal(t, pos):
        a, b, c = (pos[i] for i in t)
        return (b-a).cross(c-a)

    def quality(t, pos):
        a, b, c = (pos[i] for i in t)
        return 2 * math.sqrt(3) * normal(t, pos).length / (
            (a-b).length_squared + (b-c).length_squared + (c-a).length_squared
        )

    bm = bmesh.new()
    try:
        bm.from_mesh(data)
        normal_fields = [
            bm.verts.layers.float_vector.new(name) for name in (
                "EarSidePriorAll", "EarSidePriorSkin", "EarSidePriorSeam",
            )
        ]
        bm.verts.ensure_lookup_table()
        bm.normal_update()
        old = tuple(bm.verts)
        idx = {v: i for i, v in enumerate(old)}
        pinned = set(protected).union(*map(set, roots))
        region = bm.faces.layers.int["NormalRegion"]
        mouth = bm.verts.layers.float_vector["MouthOpenDelta"]
        crease = bm.edges.layers.float.get("crease_edge")
        layers = tuple(bm.loops.layers.uv.values())
        neutral = [v.co.copy() for v in old]
        poses = (neutral, [v.co + v[mouth] for v in old])

        def plan(side):
            def inside(p):
                return side*p.x > .052 and -.062 < p.y < .036 and 1.612 < p.z < 1.732

            faces = tuple(f for f in bm.faces if f[region] == 1 and len(f.verts) == 3
                          and all(inside(v.co) for v in f.verts))
            if not faces:
                return
            shell = set(faces)
            material, smooth = faces[0].material_index, faces[0].smooth
            if any((f.material_index, f.smooth) != (material, smooth) for f in faces):
                return
            old_tris = [tuple(idx[v] for v in f.verts) for f in faces]
            counts = Counter(e for t in old_tris for e in edges(t))
            border = {e for e, n in counts.items() if n == 1}
            vertices = {i for t in old_tris for i in t}
            if not border or max(counts.values()) > 2:
                return
            keep = {i for e in border for i in e} | (vertices & pinned)
            for i in vertices:
                v = old[i]
                if any(f not in shell for f in v.link_faces) or any(
                    not e.is_manifold or e.seam or not e.smooth
                    or (crease is not None and e[crease] > 0) for e in v.link_edges
                ):
                    keep.add(i)
            fixed = set(border)
            for a,b in set(counts)-border:
                e = bm.edges.get((old[a],old[b]))
                if not e.is_manifold or e.seam or not e.smooth or (
                    crease is not None and e[crease] > 0
                ):
                    fixed.add((a,b))
                    keep.update((a,b))
            # Boundary UVs come from the existing skin chart; never sew a UV split.
            uvs = {}
            for f in faces:
                for loop in f.loops:
                    i = idx[loop.vert]
                    values = tuple(loop[l].uv.copy() for l in layers)
                    if any((x-y).length > 1e-6 for x,y in zip(uvs.get(i,values),values)):
                        return
                    uvs[i] = values
            xy = {i: Vector((side*neutral[i].y, neutral[i].z)) for i in vertices}
            chart = [tuple(xy[i] for i in t) for t in old_tris]
            if any(cross(*t) <= 1e-11 for t in chart):
                return
            keep, pool = sorted(keep), vertices - keep
            while pool:
                def dist(i):
                    return min((xy[i]-xy[k]).length_squared for k in keep)
                far = max(pool, key=lambda i: (dist(i), -i))
                if dist(far) < .007**2:
                    break
                keep.append(far)
                pool.remove(far)
            if not pool:
                return
            index = {v:i for i,v in enumerate(keep)}
            _, _, simplices, names, _, _ = delaunay_2d_cdt(
                [xy[i] for i in keep], [(index[a], index[b]) for a,b in sorted(fixed)],
                [], 0, 1e-8
            )
            if any(len(n) != 1 for n in names):
                return
            new = []
            for tri in simplices:
                t = tuple(keep[names[i][0]] for i in tri)
                p = sum((xy[i] for i in t), Vector((0,0))) / 3
                if any(min(cross(a,b,p),cross(b,c,p),cross(c,a,p)) >= -1e-12
                       for a,b,c in chart):
                    new.append(t)
            cc = Counter(e for t in new for e in edges(t))
            if ({e for e,n in cc.items() if n==1} != border or max(cc.values(),default=0)>2
                    or not fixed.issubset(cc) or len(old_tris)-len(new)!=2*len(pool)):
                return
            outside = {e for f in bm.faces if f not in shell
                       for e in edges(tuple(idx[v] for v in f.verts))}
            if (set(cc)-border) & outside or any((neutral[a]-neutral[b]).length < .001
                                                for a,b in set(cc)-set(counts)):
                return
            errors = []
            for pos in poses:
                if any(side*normal(t,pos).x <= 1e-11 for t in new):
                    return
                q0 = [quality(t,pos) for t in old_tris]
                q1 = [quality(t,pos) for t in new]
                if (min(q1) < min(q0)-.002 or sum(q<.2 for q in q1) > sum(q<.2 for q in q0)
                        or sum(q<.35 for q in q1) >= sum(q<.35 for q in q0)):
                    return
                for source, target in ((old_tris,new),(new,old_tris)):
                    tree = BVHTree.FromPolygons(pos,target,all_triangles=True)
                    points = [sum((pos[i] for i in t), Vector((0,0,0)))/3 for t in source]
                    points += [(pos[a]+pos[b])/2 for a,b in {e for t in source for e in edges(t)}]
                    points += [pos[i] for i in {i for t in source for i in t}]
                    errors.append(max(tree.find_nearest(p)[3] for p in points))
            if max(errors) > .00075:
                return
            return faces, pool, new, uvs, material, smooth, max(errors), tuple(bm.edges.get((old[a],old[b])) for a,b in set(counts)-fixed)

        plans = [plan(s) for s in (-1,1)]
        if not all(plans):
            return {"triangles_removed":0}, {}
        # Area-weighted normals depend on triangle connectivity. Sample the old
        # fields at surviving vertices before changing it, so the wider panels
        # do not introduce lighting ripples or shift the welded seam shading.
        touched = {i for p in plans for t in p[2] for i in t}
        for i in sorted(touched):
            v = old[i]
            total, skin, seam = (Vector((0, 0, 0)) for _ in range(3))
            for face in v.link_faces:
                n = face.normal * face.calc_area()
                if face.smooth:
                    total += n
                    if face[region] == 1:
                        skin += n
                if face[region] in (1, 2):
                    seam += n
            for layer, n in zip(normal_fields, (total, skin, seam)):
                v[layer] = n.normalized()
        for faces, pool, new, uvs, material, smooth, _, disposable in plans:
            for f in faces:
                bm.faces.remove(f)
            for e in disposable:
                if not e.link_faces:
                    bm.edges.remove(e)
            for i in sorted(pool):
                bm.verts.remove(old[i])
            for t in new:
                f = bm.faces.new(tuple(old[i] for i in t))
                f[region], f.material_index, f.smooth = 1, material, smooth
                for loop in f.loops:
                    for layer, uv in zip(layers, uvs[idx[loop.vert]]):
                        loop[layer].uv = uv
        bm.verts.index_update()
        result = {i: v.index for i,v in enumerate(old) if v.is_valid}
        bm.to_mesh(data)
        data.update()
        return {"triangles_removed": 2*sum(len(p[1]) for p in plans),
                "max_sampled_error_m": max(p[-2] for p in plans)}, result
    finally:
        bm.free()
