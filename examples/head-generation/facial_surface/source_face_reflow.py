"""Improve diagonal flow in the broad cheek, without crossing authored edges."""


def reflow_face_cheek(data, calibration):
    import bmesh
    from math import sqrt

    bm = bmesh.new()
    try:
        bm.from_mesh(data)
        bm.verts.index_update()
        region = bm.faces.layers.int["NormalRegion"]
        delta = bm.verts.layers.float_vector["MouthOpenDelta"]
        crease = bm.edges.layers.float.get("crease_edge")
        uv_layers = tuple(bm.loops.layers.uv.values())
        height = calibration["height_m"]
        origin = calibration["origin_y_m"] - .021

        def in_panel(v):
            x,y,z = v.co
            return (.22 < abs(x)/height < .46 and y > -.20*height
                    and .16 < (z-origin)/height < .86
                    and all(f[region]==1 for f in v.link_faces))

        def shape(t, pose):
            a,b,c = (v.co + v[delta] * pose for v in t)
            n = (b-a).cross(c-a)
            q = 2*sqrt(3)*n.length / ((b-a).length_squared+(c-b).length_squared+(a-c).length_squared)
            return n,q

        candidates = sorted(tuple(bm.edges), key=lambda e:tuple(sorted(v.index for v in e.verts)))
        before, after, flips = [], [], 0
        for e in candidates:
            if (not e.is_valid or not e.is_manifold or not e.is_contiguous or e.seam
                    or not e.smooth or (crease is not None and e[crease] > 0)):
                continue
            left,right = tuple(e.link_faces)
            if (len(left.verts)!=3 or len(right.verts)!=3 or left[region]!=1 or right[region]!=1
                    or left.material_index!=right.material_index or left.smooth!=right.smooth):
                continue
            loop = next(l for l in left.loops if l.edge==e)
            a,b,c = loop.vert,loop.link_loop_next.vert,loop.link_loop_prev.vert
            d = next(v for v in right.verts if v not in (a,b))
            if (not all(in_panel(v) for v in (a,b,c,d)) or bm.edges.get((c,d)) is not None
                    or (c.co-d.co).length < .001):
                continue
            uvs = {}
            for f in (left,right):
                for l in f.loops:
                    current = tuple(l[layer].uv.copy() for layer in uv_layers)
                    if any((u-v).length>1e-6 for u,v in zip(current,uvs.get(l.vert,current))):
                        break
                    uvs[l.vert] = current
                else:
                    continue
                break
            else:
                old_t,new_t = ((a,b,c),(b,a,d)),((c,a,d),(d,b,c))
                checks = []
                for pose in (0,1):
                    old,new = ([shape(t,pose) for t in groups] for groups in (old_t,new_t))
                    old_n = old[0][0]+old[1][0]
                    if old_n.length<1e-10 or any(n.dot(old_n)<=0 for n,q in old+new):
                        break
                    if min(q for _,q in new) < min(q for _,q in old)*1.07+.012:
                        break
                    if pose==0 and min(q for _,q in old)>.62:
                        break
                    # A diagonal change on a warped quad must not visibly change
                    # the surface. Both opposite vertices must be near its plane.
                    p,q,r,s = (v.co+v[delta]*pose for v in (a,b,c,d))
                    if abs((s-p).dot((q-p).cross(r-p))) > .0007*min(n.length for n,_ in old+new):
                        break
                    checks.append(([q for _,q in old],[q for _,q in new]))
                if len(checks)!=2:
                    continue
                repl = bmesh.utils.edge_rotate(e,False)
                if repl is None:
                    continue
                for f in repl.link_faces:
                    f[region] = 1
                    for l in f.loops:
                        for layer,value in zip(uv_layers,uvs[l.vert]):
                            l[layer].uv = value
                if crease is not None:
                    repl[crease] = 0.0
                flips += 1
                before.extend(checks[0][0])
                after.extend(checks[0][1])
        if flips:
            bm.to_mesh(data)
            data.update()
        return {"diagonals_reflowed":flips,
                "thin_triangles_before":sum(q<.34 for q in before),
                "thin_triangles_after":sum(q<.34 for q in after)}
    finally:
        bm.free()
