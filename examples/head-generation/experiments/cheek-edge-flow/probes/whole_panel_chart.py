"""Read-only whole-panel rechart on the emitted facial mesh (no saved delivery)."""
from collections import Counter
import json
from math import cos, sin, radians, floor, ceil, degrees, sqrt
from statistics import median
import sys
from pathlib import Path
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import delaunay_2d_cdt, barycentric_transform

def full_panel(data, source_domains, triangle_mix_floor):
    xyz,faces,_,_,_,uv,deltas,_,_=data
    def bounded_cells(indices,side,spacing,angle,graded):
        old_global=[faces[j] for j in indices]
        ids=sorted({i for t in old_global for i in t})
        lookup={i:j for j,i in enumerate(ids)}
        old=[tuple(lookup[i] for i in f) for f in old_global]
        values=[Vector((side*uv["UV2"][i].x*.235,uv["UV2"][i].y*.31)) for i in ids]
        old_points=[Vector(xyz[i]) for i in ids]
        def ekey(a,b):return tuple(sorted((a,b)))
        uses=Counter(ekey(a,b) for t in old for a,b in zip(t,t[1:]+t[:1]))
        rim0={ekey(a,b) for a,b in uses if uses[ekey(a,b)]==1}
        directed={a:b for f in old for a,b in zip(f,f[1:]+f[:1]) if ekey(a,b) in rim0}
        start=min(directed); rim=[start]
        while directed[rim[-1]]!=start:rim.append(directed[rim[-1]])
        assert len(rim)==len(rim0)
        def poly_area(p):return sum(u.x*v.y-u.y*v.x for u,v in zip(p,p[1:]+p[:1]))
        old_ccw=poly_area([values[i] for i in rim])>0
        if not old_ccw:rim.reverse()
        pts=[values[i].copy() for i in rim]
        co0=[old_points[i].copy() for i in rim]
        morph0={k:[v[ids[i]].copy() for i in rim] for k,v in deltas.items()}
        attrs={k:[v[ids[i]].copy() for i in rim] for k,v in uv.items()}
        constraints=[(i,(i+1)%len(rim)) for i in range(len(rim))]
        rim_count=len(pts)
        def to3(x):return Vector((x.x,x.y,0))
        def tree2(vals,tri):return BVHTree.FromPolygons([to3(p) for p in vals],tri,all_triangles=True)
        old2=tree2(values,old)
        def locate(tree,p):
            q,_,j,d=tree.find_nearest(to3(p),1e-7)
            return j if j is not None and d<1e-7 else None
        def dist_segment(p,a,b):
            d=b-a;t=min(1.,max(0.,(p-a).dot(d)/d.length_squared))
            return (p-a-d*t).length
        u=Vector((cos(radians(angle)),sin(radians(angle))))
        v=Vector((-u.y,u.x))
        def axis_range(a):
            p=[a.dot(q)/spacing for q in values]
            return range(floor(min(p)),ceil(max(p))+1)
        nodes={}
        for i in axis_range(u):
            for j in axis_range(v):
                q=(u*i+v*j)*spacing
                t=locate(old2,q)
                if t is None or min(dist_segment(q,pts[a],pts[b]) for a,b in constraints[:rim_count])<spacing*.32:
                    continue
                nodes[i,j]=len(pts)
                pts.append(q)
                ii=old[t]
                def blend(signal):
                    return barycentric_transform(to3(q),*(to3(values[n]) for n in ii),*(signal[n] for n in ii))
                co0.append(blend(old_points))
                for k,ds in deltas.items():morph0[k].append(blend([ds[i] for i in ids]))
                for k,ds in uv.items():
                    val=blend([to3(ds[i]) for i in ids])
                    attrs[k].append(Vector((val.x,val.y)))
        for (i,j),a in nodes.items():
            for n in ((i+1,j),(i,j+1)):
                b=nodes.get(n)
                if b is not None and all(locate(old2,pts[a].lerp(pts[b],k/16)) is not None for k in range(1,16)):
                    constraints.append((a,b))
        buffer=0
        if graded:
            # Protect more of the inherited geometry around the clipped
            # lattice, where a coarse-to-fine soldered seam can form slivers.
            candidates=[]
            for i,q in enumerate(values):
                if i in rim:continue
                d=min(dist_segment(q,pts[a],pts[b]) for a,b in constraints[:rim_count])
                if spacing*.20<=d<=spacing*.80:
                    candidates.append((d,i,q))
            for d,i,q in sorted(candidates):
                if min((p-q).length for p in pts)<spacing*.34:
                    continue
                if min(dist_segment(q,pts[a],pts[b]) for a,b in constraints)<.00025:
                    continue
                pts.append(q.copy());co0.append(old_points[i].copy())
                for k,ds in deltas.items():morph0[k].append(ds[ids[i]].copy())
                for k,ds in uv.items():attrs[k].append(ds[ids[i]].copy())
                buffer+=1
        out,_,raw,orig,_,_=delaunay_2d_cdt(pts,constraints,[list(range(rim_count))],1,1e-8)
        if len(out)!=len(pts) or any(len(a)!=1 for a in orig) or any(len(f)!=3 for f in raw):
            return {"reject":"CDT added vertices or merged constraints"}
        mapped=[orig[i][0] for i in range(len(out))]
        rebuilt=[tuple(mapped[i] for i in f) for f in raw]
        if not old_ccw:rebuilt=[(a,c,b) for a,b,c in rebuilt]
        incidence=Counter(ekey(a,b) for t in rebuilt for a,b in zip(t,t[1:]+t[:1]))
        if {e for e,n in incidence.items() if n==1}!={ekey(a,b) for a,b in constraints[:rim_count]} or any(n>2 for n in incidence.values()):
            return {"reject":"Chart boundary changed"}
        if not all(ekey(*e) in incidence for e in constraints):
            return {"reject":"Fixed rail constraint missing"}
        def cross(p,u,v):
            return (u.x-p.x)*(v.y-p.y)-(u.y-p.y)*(v.x-p.x)
        def uv_consistency():
            for name,signal in uv.items():
                sample=[signal[i] for i in ids]
                before=[cross(*(sample[i] for i in t)) for t in old]
                after=[cross(*(attrs[name][i] for i in t)) for t in rebuilt]
                if all(abs(x)<=1e-12 for x in before):
                    if any(abs(x)>1e-12 for x in after):return name
                else:
                    sg=1 if before[0]>0 else -1
                    if min(x*sg for x in before+after)<=1e-12:return name
            return None
        def quality(p,t):
            a,b,c=(p[i] for i in t)
            return 2*sqrt(3)*(b-a).cross(c-a).length/((a-b).length_squared+(b-c).length_squared+(a-c).length_squared)
        def stats(vs):
            a=sorted(vs)
            return [round(a[round((len(a)-1)*p)],5) for p in (0.,.1,.5)]
        def haus(oldp,newp):
            def distance(p,tris,q,ref):
                tree=BVHTree.FromPolygons(q,ref,all_triangles=True)
                def sample(f):
                    a,b,c=(p[i] for i in f)
                    for i in range(5):
                        for j in range(5-i):
                            yield a+(b-a)*i/4+(c-a)*j/4
                return max(tree.find_nearest(s)[3] for f in tris for s in sample(f))
            return max(distance(oldp,old,newp,rebuilt),distance(newp,rebuilt,oldp,old))
        def rows():
            new2=tree2(pts,rebuilt)
            turns={}
            for axis,other in ((u,v),(v,u)):
                curves=0
                changes=[]
                def lift(tree,tri,uvp,world,q):
                    j=locate(tree,q)
                    if j is None:return None
                    t=tri[j]
                    return barycentric_transform(to3(q),*(to3(uvp[i]) for i in t),*(world[i] for i in t))
                for k in axis_range(other):
                    rr=[axis.dot(q) for q in values]
                    xs=range(ceil(min(rr)/.001)+4,floor(max(rr)/.001)-4)
                    line=0
                    for x in xs:
                        q=other*k*spacing+axis*x*.001
                        samples=[q-axis*.004,q,q+axis*.004]
                        a=[lift(old2,old,values,old_points,p) for p in samples]
                        b=[lift(new2,rebuilt,pts,co0,p) for p in samples]
                        if any(p is None for p in a+b):continue
                        def turn(s):return degrees((s[1]-s[0]).angle(s[2]-s[1]))
                        changes.append((turn(a),turn(b)));line+=1
                    curves+=line>0
                def score(q):
                    d=sorted(q)
                    return [round(d[round((len(d)-1)*.9)],4),round(d[-1],4)]
                turns[str(len(turns))]={"lines":curves,"samples":len(changes),"p90_peak_before_after":[score(x) for x in zip(*changes)]}
            return turns
        qmin=min(rebuilt,key=lambda f:quality(co0,f))
        oldtree=BVHTree.FromPolygons(old_points,old,all_triangles=True)
        worst=(0.,qmin)
        for t in rebuilt:
            a,b,c=(co0[i] for i in t)
            for i in range(5):
                for j in range(5-i):
                    x=a+(b-a)*i/4+(c-a)*j/4
                    d=oldtree.find_nearest(x)[3]
                    if d>worst[0]:worst=(d,t)
        poses={"neutral":haus(old_points,co0)}
        for name,ds in deltas.items():
            for wt in (.5,1.):
                poses[f"{name}_{wt}"]=haus([p+ds[i]*wt for p,i in zip(old_points,ids)],
                                              [p+d*wt for p,d in zip(co0,morph0[name])])
        return dict(old_faces=len(old),new_faces=len(rebuilt),inner_samples=len(nodes),locked_rim=rim_count,
                    rail_constraints=len(constraints)-rim_count,uv_failure=uv_consistency(),
                    buffer_samples=buffer,quality_worst_rim_count=sum(i<rim_count for i in qmin),
                    forward_worst_rim_count=sum(i<rim_count for i in worst[1]),
                    forward_worst_mm=worst[0]*1000,
                    old_quality=stats(quality(old_points,t) for t in old),new_quality=stats(quality(co0,t) for t in rebuilt),
                    old_mix_floor=min(triangle_mix_floor(old_points,t,tuple([ds[i] for i in ids] for ds in deltas.values())) for t in old),
                    new_mix_floor=min(triangle_mix_floor(co0,t,tuple(morph0.values())) for t in rebuilt),
                    surface_sample_mm={k:round(x*1000,4) for k,x in poses.items()},curvature=rows())
    return {f"{side}_{spacing}_{angle}_{graded}":bounded_cells(selected,side,spacing,angle,graded)
            for side,selected in source_domains.items()
            for spacing,angle,graded in ((.0042,18,False),(.0052,18,False),(.0042,0,False),(.0052,0,False),(.0042,0,True),(.0052,0,True))}
