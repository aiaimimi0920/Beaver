"""Read-only post-ear cheek remesh probe: replace an interior star by a fixed boundary chart."""
import json
from collections import Counter, defaultdict
from functools import lru_cache
from math import sqrt
from pathlib import Path
import sys
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

def snapshot(path):
    bpy.ops.wm.open_mainfile(filepath=str(path/"aster_head_runtime_morph.blend"),
                             load_ui=False,use_scripts=False)
    m=bpy.data.objects["Face"].data
    ears=json.loads((path/"generation_report.json").read_text(encoding="utf-8"))["ear_root_fit"]

    return capture_chart(m, ears)

def capture_chart(m, ears, prior=None, calibration=None):
    pts=[v.co.copy() for v in m.vertices]
    faces=[tuple(f.vertices) for f in m.polygons]
    regs=[a.value for a in m.attributes["NormalRegion"].data]
    incident=defaultdict(set)
    uses=Counter()
    for j,f in enumerate(faces):
        for a,b in zip(f,f[1:]+f[:1]):
            incident[a].add(j)
            uses[tuple(sorted((a,b)))]+=1
    tree=KDTree(len(pts))
    for i,point in enumerate(pts):
        tree.insert(point,i)
    tree.balance()
    fixed={i for j,f in enumerate(faces) if regs[j]!=1 for i in f}
    for ear in ears:
        for x,y,z in ear["root_positions"]+[ear["lower_bridge_root_position"]]:
            _,i,d=tree.find(Vector((x,y,z-.021)))
            assert d<.000002
            fixed.add(i)
    if prior is not None:
        fixed.update(i for i,_ in prior)
        for name in ("EarSidePriorAll","EarSidePriorSkin","EarSidePriorSeam"):
            attr=m.attributes.get(name)
            if attr:
                fixed.update(i for i,v in enumerate(attr.data) if v.vector.length>1e-8)
    for _ in range(2):
        fixed|={i for f in faces if fixed.intersection(f) for i in f}
    crease=m.attributes["crease_edge"]
    for e in m.edges:
        if e.use_seam or e.use_edge_sharp or crease.data[e.index].value>1e-6 or uses[tuple(sorted(e.vertices))]!=2:
            fixed.update(e.vertices)
    metadata=[(f.material_index,f.use_smooth) for f in m.polygons]
    uv={}; uv_splits=set()
    for layer in m.uv_layers:
        seen={}
        for loop,value in zip(m.loops,layer.data):
            i=loop.vertex_index
            if i in seen and (seen[i]-value.uv).length>1e-6:
                fixed.add(i); uv_splits.add(i)
            seen.setdefault(i,value.uv.copy())
        uv[layer.name]=seen
    if m.shape_keys:
        keys=list(m.shape_keys.key_blocks)[1:]
        deltas={k.name:[v.co-p for v,p in zip(k.data,pts)] for k in keys}
    else:
        delta=m.attributes["MouthOpenDelta"]
        deltas={"MouthOpen":[v.vector.copy() for v in delta.data]}
        if calibration is not None:
            from semantic_eye_runtime import closure_delta
            skin_only = {i for i, ids in incident.items() if all(regs[j] == 1 for j in ids)}
            # Like build_blink_shapes, start from binary32 mesh coordinates and
            # round the new shape position once before recovering its delta.
            for s,name in ((-1,"blink.L"),(1,"blink.R")):
                motion=[]
                for i,p in enumerate(pts):
                    v=p.copy()
                    if i in skin_only and s*p.x>0:
                        v.z+=closure_delta(p.x,p.z+.021,"skin",calibration)
                    motion.append(v-p)
                deltas[name]=motion
    return pts,faces,incident,uses,fixed,uv,deltas,metadata,uv_splits

def evaluate(path):
    return evaluate_snapshot(snapshot(path))

def evaluate_snapshot(snapshot_data, mixed_floor=None):
    pts,faces,incident,uses,fixed,uv,deltas,metadata,uv_splits=snapshot_data
    stats=Counter()
    # Canonical directed outline of the removed vertex star.
    def ring(center, old):
        directed={}
        for face in old:
            if len(face)!=3:
                return None
            j=face.index(center)
            a,b=face[(j+1)%3],face[(j+2)%3]
            if a in directed:
                return None
            directed[a]=b
        start=min(directed)
        out=[start]
        while (n:=directed.get(out[-1])) not in out:
            if n is None:return None
            out.append(n)
        return out if n==start and len(out)==len(old) else None

    def norm(f, p):
        a,b,c=(p[i] for i in f)
        return (b-a).cross(c-a)
    def quality(f,p):
        a,b,c=(p[i] for i in f)
        return 2*sqrt(3)*norm(f,p).length/((a-b).length_squared+(b-c).length_squared+(c-a).length_squared)
    def fold_floor(f,normal,key):
        a,b,c=f
        e,g=pts[b]-pts[a],pts[c]-pts[a]
        de,dg=key[b]-key[a],key[c]-key[a]
        q0=normal.dot(e.cross(g));q1=normal.dot(de.cross(g)+e.cross(dg));q2=normal.dot(de.cross(dg))
        t=-q1/(2*q2) if q2>0 else -1
        return min(q0,q0+q1+q2,q0+(q1+q2*t)*t if 0<t<1 else q0)/q0
    def fit(old,new,p):
        def samples(f):
            a,b,c=(p[i] for i in f)
            for i in range(5):
                for j in range(5-i):
                    yield a+(b-a)*(i/4)+(c-a)*(j/4)
        def distance(first,second):
            ids=sorted({v for f in second for v in f})
            ix={v:i for i,v in enumerate(ids)}
            bvh=BVHTree.FromPolygons([p[i] for i in ids],[[ix[v] for v in f] for f in second],all_triangles=True)
            return max(bvh.find_nearest(s)[3] for f in first for s in samples(f))
        return max(distance(old,new),distance(new,old))
    def uv_ok(old,new):
        def oriented(f,layer):
            a,b,c=(layer[i] for i in f)
            return (b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x)
        failures=[]
        for name,layer in uv.items():
            old_areas=[oriented(t,layer) for t in old]
            total=sum(old_areas)
            uv_set={tuple(layer[i]) for t in old for i in t}
            if len(uv_set)==1:
                stats["constant_uv_"+name]+=1
                continue
            if abs(total)<=1e-12 or min(v*total for v in old_areas)<=0:
                failures.append("old_"+name)
            elif min(oriented(t,layer)*total for t in new)<=0:
                failures.append("new_"+name)
        stats.update("uv_fail_"+msg for msg in failures)
        return not failures
    proposals=[]
    for i,p in enumerate(pts):
        if i in fixed or not (.034<abs(p.x)<.090 and -.086<p.y<-.028 and 1.565<p.z<1.628):
            continue
        old=[faces[j] for j in sorted(incident[i])]
        if not 4<=len(old)<=8:
            continue
        stats["interior_stars"]+=1
        boundary=ring(i,old)
        if boundary is None or uv_splits.intersection(boundary) or len({metadata[k] for k in incident[i]})!=1:
            continue
        # Boundary geometry and UVs may be shared outside the replaced faces.
        # Removing only the center leaves every boundary vertex at its original id.
        normal=sum((norm(f,pts) for f in old),Vector()).normalized()
        if normal.length<.99 or min(norm(f,pts).dot(normal) for f in old)<=0:
            continue
        rim={tuple(sorted((a,b))) for a,b in zip(boundary,boundary[1:]+boundary[:1])}
        def pair_ok(a,b):
            e=tuple(sorted((a,b)))
            return e in rim or (e not in uses and (pts[a]-pts[b]).length>=.001)
        @lru_cache(None)
        def triangulate(a,b):
            if b-a<=1:return [()]
            entries=[]
            for j in range(a+1,b):
                f=tuple(boundary[k] for k in (a,j,b))
                if norm(f,pts).dot(normal)<=0 or not all(pair_ok(u,v) for u,v in zip(f,f[1:]+f[:1])):
                    continue
                entries.extend((*left,*right,f) for left in triangulate(a,j) for right in triangulate(j,b))
            return entries
        old_quality=min(quality(f,pts) for f in old)
        old_floor=min(fold_floor(f,normal,key) for key in deltas.values() for f in old)
        field_tuple=tuple(deltas.values())
        old_mixed=min(mixed_floor(pts,f,field_tuple) for f in old) if mixed_floor else None
        if old_floor<=0:
            continue
        for new in sorted(triangulate(0,len(boundary)-1),key=lambda x:-min(quality(t,pts) for t in x)):
            new_quality=min(quality(f,pts) for f in new)
            if new_quality < max(.30,old_quality-.015):
                break
            stats["quality_eligible_triangulations"]+=1
            if not uv_ok(old,new):
                stats["uv_reject"]+=1
                continue
            floor=min(fold_floor(f,normal,key) for key in deltas.values() for f in new)
            # Never trade current mouth/blink robustness for reduced density.
            if floor<old_floor-1e-7:
                stats["pose_reject"]+=1
                continue
            if mixed_floor:
                new_mixed=min(mixed_floor(pts,f,field_tuple) for f in new)
                if old_mixed<=0 or new_mixed<old_mixed-1e-7:
                    stats["mixed_pose_reject"]+=1
                    continue
            distances=[fit(old,new,pts)]
            if distances[0]>.0006:
                stats["distance_reject"]+=1
                continue
            for key in deltas.values():
                for amount in (.5,1.):
                    positions=[p+d*amount for p,d in zip(pts,key)]
                    distances.append(fit(old,new,positions))
            if max(distances)>.0006:
                stats["distance_reject"]+=1
                continue
            proposals.append((i,boundary,new,max(distances),new_quality-old_quality,floor,old_floor))
            break
    used=set()
    picked=[]
    for i,rim,new,d,gain,floor,old_floor in sorted(proposals,key=lambda x:(-x[4],x[3],x[0])):
        support={i,*rim}
        if support&used:
            continue
        used|=support
        picked.append(dict(center=i,side=1 if pts[i].x>0 else -1,removed_faces=2,rim=rim,replacement=new,
                           sampled_max_mm=d*1000,quality_delta=gain,pose_floor=floor,old_pose_floor=old_floor))
    def edge_audit(triangles):
        directed=Counter((a,b) for f in triangles for a,b in zip(f,f[1:]+f[:1]))
        edges={tuple(sorted(e)):directed[e]+directed[e[::-1]] for e in directed}
        boundary={e if directed[e] else e[::-1] for e,n in edges.items() if n==1}
        nonmanifold={e for e,n in edges.items() if n>2}
        same_winding={e for e,n in edges.items() if n==2 and max(directed[e],directed[e[::-1]])==2}
        return boundary,nonmanifold,same_winding

    replaced={j for item in picked for j in incident[item["center"]]}
    original=[f for j,f in enumerate(faces) if j not in replaced]
    rebuilt=original+[f for item in picked for f in item["replacement"]]
    removed={item["center"] for item in picked}
    used_after={i for f in rebuilt for i in f}
    assert not removed&used_after and not removed&fixed
    assert len(faces)-len(rebuilt)==2*len(picked)
    assert edge_audit(rebuilt)==edge_audit(faces), "Physical boundaries or edge winding changed"
    assert len({tuple(sorted(f)) for f in rebuilt})==len(rebuilt), "Duplicate triangles"
    return dict(counts=stats,eligible_stars=len(proposals),independent_count=len(picked),
                sides=Counter(x["side"] for x in picked),potential_triangle_reduction=len(picked)*2,
                locked_vertices=len(fixed),patches=picked)

if __name__=="__main__":
    args=sys.argv[sys.argv.index("--")+1:]
    result=evaluate(Path(args[0]))
    result["sampled_worst_mm"]=max((p["sampled_max_mm"] for p in result["patches"]),default=0)
    if "--details" not in args[1:]:
        del result["patches"]
    print("LOCKED_CHEEK_REMESH",json.dumps(result,sort_keys=True))
