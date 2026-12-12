"""Experimental authored jaw rail: replace the old chin/cheek junction in the cage."""
from math import sqrt


def _vadd(a,b):
    return tuple(x+y for x,y in zip(a,b))


def _vsub(a,b):
    return tuple(x-y for x,y in zip(a,b))


def _vmul(a,s):
    return tuple(x*s for x in a)


def _dot(a,b):
    return sum(x*y for x,y in zip(a,b))


def _cross(a,b):
    x,y,z=a
    u,v,w=b
    return (y*w-z*v,z*u-x*w,x*v-y*u)


def _length(a):
    return sqrt(_dot(a,a))


def _normal(coords, face):
    total=(0.,0.,0.)
    for a,b in zip(face,face[1:]+face[:1]):
        total=_vadd(total,_cross(coords[a],coords[b]))
    return total


def _quadrangulations(poly):
    # Clip an ear of four consecutive boundary points. The resulting
    # closing chord is oppositely directed on the remainder.
    if len(poly)==4:
        yield (tuple(poly),)
    elif len(poly)>=6 and len(poly)%2==0:
        for i in range(len(poly)):
            line=poly[i:]+poly[:i]
            for rest in _quadrangulations(line[3:]+line[:1]):
                yield (tuple(line[:4]),*rest)


def rebuild_authored_jaw_junction(verts, underside, cheek, rows, outer, *, allow_interior=False):
    """Continue the existing outer edge at the generator, before subdivision or ear fitting."""
    from collections import Counter

    # These are construction roles from build_chin_sweep, not post-compact indices.
    if len(rows)!=5 or len(outer)!=6:
        raise ValueError("Expected known four-station chin return plus front continuation")
    after, middle=rows[4][-1],rows[3][-1]
    end, following=outer[4],outer[5]
    side=(middle,after,end,outer[3])
    # Locate by edge incidence so the untouched precursor/collar remain exact.
    face=next((f for f in cheek if set(f)==set(side)),None)
    caps=[f for f in underside if len(f)==3 and {middle,after}<=set(f)]
    cap=caps[0] if len(caps)==1 else None
    link=next((f for f in cheek if f!=face and {middle,outer[3]}<=set(f)),None)
    if not all((face,cap,link)):
        raise ValueError(f"Unexpected authored chin/cheek topology: side={bool(face)}, cap={bool(cap)}, link={bool(link)}")
    replace=(face,cap,link)
    edges=Counter(tuple(sorted((a,b))) for f in replace for a,b in zip(f,f[1:]+f[:1]))
    hull={a:b for f in replace for a,b in zip(f,f[1:]+f[:1]) if edges[tuple(sorted((a,b)))]==1}
    if len(hull)!=7 or hull.get(after)!=end:
        raise ValueError("Authored transition is not the expected directed seven-edge disk")
    # Use the same signed direction from the preceding and following real rails.
    previous=next(i for i,j in hull.items() if j==after)
    if previous not in cap:
        raise ValueError("Expected the preceding lower return station")
    p,a,b,q=(verts[i] for i in (previous,after,end,following))
    chord=_vsub(b,a)
    length=_length(chord)
    tangents=[]
    for incoming,outgoing in ((_vsub(a,p),chord),(chord,_vsub(q,b))):
        u=_vadd(_vmul(incoming,1/_length(incoming)),_vmul(outgoing,1/_length(outgoing)))
        tangents.append(_vmul(u,length/_length(u)))
    # Midpoint of a Hermite curve. Limit departure from the old surface.
    midpoint=_vmul(_vadd(a,b),.5)
    delta=_vmul(_vsub(*tangents),.125)
    limit=min(.00125,length*.04)
    if _length(delta)>limit:delta=_vmul(delta,limit/_length(delta))
    station=_vadd(midpoint,delta)
    index=len(verts)
    coords=verts+[station]
    start=after
    poly=[after,index]
    while hull[start]!=after:
        start=hull[start]
        poly.append(start)
    if len(set(poly))!=8:
        raise ValueError("Incomplete authored junction outline")

    normal=(0.,0.,0.)
    for f in replace:
        normal=_vadd(normal,_normal(coords,f))
    normal=_vmul(normal,1/_length(normal))
    def score(faces):
        vals=[]
        for f in faces:
            for i,a in enumerate(f):
                b,c=f[(i+1)%4],f[(i+2)%4]
                u,v=_vsub(coords[b],coords[a]),_vsub(coords[c],coords[b])
                denom=_dot(u,u)+_dot(v,v)+_dot(_vadd(u,v),_vadd(u,v))
                vals.append(_dot(_cross(u,v),normal)/denom if denom else -1.)
        return min(vals)
    original_floor=min(score((f,)) for f in (face,link))
    options=[(score(f),f) for f in _quadrangulations(poly)]
    boundary_only_floor=max(v for v,_ in options)
    # Consider four quads sharing a single interior crossing when a
    # concave boundary cannot be connected using only its outside vertices.
    center_id=len(coords)
    interior_floor=None
    if allow_interior:
        center=tuple(sum(coords[i][k] for i in poly)/len(poly) for k in range(3))
        from mathutils import Vector
        from mathutils.bvhtree import BVHTree
        old_ids=sorted({i for f in replace for i in f})
        remap={i:j for j,i in enumerate(old_ids)}
        bvh=BVHTree.FromPolygons([Vector(coords[i]) for i in old_ids],
                                 [tuple(remap[i] for i in f) for f in replace])
        loc,_,_,_=bvh.find_nearest(Vector(center))
        coords.append(tuple(loc))
        for phase in (0,1):
            f=tuple((poly[j%8],poly[(j+1)%8],poly[(j+2)%8],center_id)
                    for j in range(phase,8+phase,2))
            options.append((score(f),f))
        interior_floor=max(v for v,_ in options[-2:])
    floor,patch=max(options)
    if not floor>0 or floor<original_floor:
        raise ValueError("No non-regressing all-quad junction: "
                         f"base={original_floor:.6f}, boundary={boundary_only_floor:.6f}, "
                         f"interior={interior_floor}")
    verts.append(station)
    center_added=any(center_id in f for f in patch)
    if center_added:verts.append(coords[center_id])
    new_under=[f for f in underside if f!=cap]
    new_cheek=[f for f in cheek if f not in (face,link)]+list(patch)
    return new_under,new_cheek,{
        "old_junction_faces":3,"new_junction_quads":len(patch),
        "old_rim_edge_mm":1000*length,
        "new_rim_longest_mm":1000*max(_length(_vsub(station,a)),_length(_vsub(station,b))),
        "old_quad_corner_floor":original_floor,"new_quad_corner_floor":floor,
        "station_offset_mm":1000*_length(delta),"interior_crossing":center_added,
    }
