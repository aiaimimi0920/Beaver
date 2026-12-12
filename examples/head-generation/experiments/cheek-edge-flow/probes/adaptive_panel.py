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

def adaptive_panel(data, source_domains, triangle_mix_floor, *, enforce_quality=False):
    xyz,faces,_,_,_,uv,deltas,_,_=data
    def bounded_cells(parent,side):
        spacing=.0042
        angle=0
        pe=Counter(tuple(sorted((a,b))) for i in parent for a,b in
                   zip(faces[i],faces[i][1:]+faces[i][:1]))
        outer={i for e,n in pe.items() if n==1 for i in e}
        # Preserve the exact layout of every triangle touching the parent rim.
        indices=[i for i in parent if not outer.intersection(faces[i])]
        if not indices:
            return dict(reject="No interior after locking rim layer")
        shell=set(parent)-set(indices)
        inner_adjacency={}
        for i in indices:
            for a,b in zip(faces[i],faces[i][1:]+faces[i][:1]):
                inner_adjacency.setdefault(tuple(sorted((a,b))),[]).append(i)
        neighbors={i:set() for i in indices}
        for e,owners in inner_adjacency.items():
            if len(owners)==2:
                a,b=owners;neighbors[a].add(b);neighbors[b].add(a)
        solid={indices[0]}
        stack=list(solid)
        while stack:
            ns=neighbors[stack.pop()]-solid
            solid|=ns;stack.extend(ns)
        edge_counts=Counter(tuple(sorted((a,b))) for i in indices for a,b in zip(faces[i],faces[i][1:]+faces[i][:1]))
        boundary=Counter(i for e,n in edge_counts.items() if n==1 for i in e)
        if (len(solid)!=len(indices) or any(n!=2 for n in boundary.values())
                or len({i for j in indices for i in faces[j]})-len(edge_counts)+len(indices)!=1):
            return dict(reject="Eroded interior is not one disk",shell_faces=len(shell),inner_faces=len(indices))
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
        pool={tuple(q):q for q in values}
        for t in old:
            a,b,c=(values[i] for i in t)
            for q in ((a+b)*.5,(b+c)*.5,(c+a)*.5,(a+b+c)/3):
                pool.setdefault(tuple(q),q)
        samples=[]
        def lift(q,tmap,tri,chart,field):
            t=locate(tmap,q)
            if t is None:
                return None
            ii=tri[t]
            return barycentric_transform(to3(q),*(to3(chart[n]) for n in ii),*(field[n] for n in ii))
        for p in pool.values():
            if min(dist_segment(p,pts[a],pts[b]) for a,b in constraints)<.0008:
                continue
            q=lift(p,old2,old,values,old_points)
            if q is not None:samples.append((p,q))
        inserted_errors=[]
        for _ in range(72):
            out,_,raw,orig,_,_=delaunay_2d_cdt(pts,constraints,[list(range(rim_count))],1,1e-8)
            if len(out)!=len(pts) or any(len(a)!=1 for a in orig) or any(len(f)!=3 for f in raw):
                return {"reject":"Could not maintain exact common rim"}
            tmp=[tuple(orig[i][0] for i in f) for f in raw]
            current=tree2(pts,tmp)
            def grade(sample):
                a,b=sample
                q=lift(a,current,tmp,pts,co0)
                return (0 if q is None else (q-b).length)
            candidates=sorted(((grade((q,p)),index,q,p) for index,(q,p) in enumerate(samples)
                               if min((q-o).length for o in pts)>=.0011),reverse=True)
            if not candidates or candidates[0][0]<=.00045:
                break
            err,_,q,p=candidates[0]
            inserted_errors.append(err*1000)
            nodes[tuple(q)]=len(pts)
            pts.append(q.copy());co0.append(p)
            t=locate(old2,q)
            ii=old[t]
            def blend(signal):
                return barycentric_transform(to3(q),*(to3(values[n]) for n in ii),*(signal[n] for n in ii))
            for k,ds in deltas.items():morph0[k].append(blend([ds[i] for i in ids]))
            for k,ds in uv.items():
                val=blend([to3(ds[i]) for i in ids])
                attrs[k].append(Vector((val.x,val.y)))
        buffer=0
        if enforce_quality:
            def triangulate(qs):
                ov,_,rf,origin,_,_=delaunay_2d_cdt(qs,constraints,[list(range(rim_count))],1,1e-8)
                if len(ov)!=len(qs) or any(len(a)!=1 for a in origin) or any(len(f)!=3 for f in rf):
                    return None
                return [tuple(origin[i][0] for i in f) for f in rf]
            def score(points,tris):
                def metric(t):
                    a,b,c=(points[i] for i in t)
                    return 2*sqrt(3)*(b-a).cross(c-a).length/((a-b).length_squared+(b-c).length_squared+(a-c).length_squared)
                vals=sorted((metric(t),t) for t in tris)
                # Penalize all low-quality triangles, not just the single worst.
                return (-sum(max(0,.52-q)**2 for q,_ in vals),vals[0][1])
            for _ in range(28):
                cur=triangulate(pts)
                if cur is None:break
                loss,bad=score(co0,cur)
                if loss>=-1e-5:break
                center=sum((pts[i] for i in bad),Vector((0.,0.)))/3
                choices=sorted(((q-center).length,index,q,p) for index,(q,p) in enumerate(samples)
                               if min((q-o).length for o in pts)>=.0011)
                best=None
                for _,_,q,p in choices[:20]:
                    test=triangulate(pts+[q])
                    if test is None:continue
                    score_test,_=score(co0+[p],test)
                    if score_test>loss+1e-5 and (best is None or score_test>best[0]):
                        best=(score_test,q,p)
                if best is None:break
                _,q,p=best
                pts.append(q.copy());co0.append(p)
                t=locate(old2,q)
                ii=old[t]
                def blend(signal):
                    return barycentric_transform(to3(q),*(to3(values[n]) for n in ii),*(signal[n] for n in ii))
                for k,ds in deltas.items():morph0[k].append(blend([ds[i] for i in ids]))
                for k,ds in uv.items():
                    val=blend([to3(ds[i]) for i in ids])
                    attrs[k].append(Vector((val.x,val.y)))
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
            # Lift through one shared parent patch, including the unmodified
            # original belt, so tighter domains don't hide a transition kink.
            base_values=[Vector((side*uv["UV2"][i].x*.235,uv["UV2"][i].y*.31)) for i in range(len(xyz))]
            base_points=[Vector(p) for p in xyz]
            base_tri=[faces[i] for i in sorted(parent)]
            after_preserved=[faces[i] for i in sorted(shell)]
            new2=tree2(base_values+pts,after_preserved+[tuple(i+len(xyz) for i in f) for f in rebuilt])
            before2=tree2(base_values,base_tri)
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
                        a=[lift(before2,base_tri,base_values,base_points,p) for p in samples]
                        b=[lift(new2,after_preserved+[tuple(i+len(xyz) for i in f) for f in rebuilt],base_values+pts,base_points+co0,p) for p in samples]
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
                    preserved_original_faces=len(shell),old_parent_faces=len(parent),
                    new_parent_faces=len(shell)+len(rebuilt),first_insert_mm=inserted_errors[:1],
                    last_insert_mm=inserted_errors[-1:],
                    rail_constraints=len(constraints)-rim_count,uv_failure=uv_consistency(),
                    buffer_samples=buffer,quality_worst_rim_count=sum(i<rim_count for i in qmin),
                    forward_worst_rim_count=sum(i<rim_count for i in worst[1]),
                    forward_worst_mm=worst[0]*1000,
                    old_quality=stats(quality(old_points,t) for t in old),new_quality=stats(quality(co0,t) for t in rebuilt),
                    old_mix_floor=min(triangle_mix_floor(old_points,t,tuple([ds[i] for i in ids] for ds in deltas.values())) for t in old),
                    new_mix_floor=min(triangle_mix_floor(co0,t,tuple(morph0.values())) for t in rebuilt),
                    surface_sample_mm={k:round(x*1000,4) for k,x in poses.items()},curvature=rows())
    return {str(side):bounded_cells(selected,side) for side,selected in source_domains.items()}
