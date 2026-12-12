"""Measure fixed authored rail samples transferred to matching runtime triangles."""
import bpy
import json
from math import ceil, degrees
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import barycentric_transform
from pathlib import Path
import sys

def load(d,name,obj):
    bpy.ops.wm.open_mainfile(filepath=str(d/name),load_ui=False,use_scripts=False)
    return bpy.data.objects[obj].data

def positions(m):
    return [v.co.copy() for v in m.vertices]

def measure(a,b):
    m=load(a,"aster_head_editable.blend","Face shell editable half")
    cage=positions(m)
    old=[tuple(range(35+13*j,42+13*j)) for j in range(5)]
    grid=[row[:-1] for row in old]+[tuple(range(274,280)),tuple(range(246,252)),tuple(range(218,224))]
    layer=m.attributes["crease_edge"]
    crease={frozenset(e.vertices) for e in m.edges if layer.data[e.index].value>1e-6}
    groups=(grid,list(zip(*grid)))
    baseline=load(a,"aster_head_runtime_morph.blend","Face")
    p=positions(baseline)
    r=baseline.attributes["NormalRegion"]
    faces=[tuple(f.vertices) for f in baseline.polygons]
    tri=[f for f,n in zip(faces,r.data) if n.value==1 and len(f)==3]
    bvh=BVHTree.FromPolygons(p,tri,all_triangles=True)
    cand=load(b,"aster_head_runtime_morph.blend","Face")
    assert faces==[tuple(f.vertices) for f in cand.polygons]
    q=positions(cand)
    def paths(group):
        for rail in group:
            ids=[rail[0]]
            for i,j in zip(rail,rail[1:]):
                if frozenset((i,j)) in crease:
                    if len(ids)>2:yield ids
                    ids=[j]
                else:
                    ids.append(j)
            if len(ids)>2:yield ids
    def sampled(ids,side):
        def flip(v):return Vector((side*v.x,v.y,v.z))
        pts=[]
        for i,j in zip(ids,ids[1:]):
            n=max(1,ceil((cage[i]-cage[j]).length/.0007))
            pts.extend(flip(cage[i].lerp(cage[j],k/n)) for k in range(n))
        pts.append(flip(cage[ids[-1]]))
        prev,next_ = [],[]
        for v in pts:
            s,_,j,d=bvh.find_nearest(v,.004)
            if j is None:
                return None
            inds=tri[j]
            prev.append(s)
            next_.append(barycentric_transform(s,*(p[i] for i in inds),*(q[i] for i in inds)))
        return prev,next_
    def turns(x,y,span):
        distance=[0.]
        for u,v in zip(x,x[1:]):
            distance.append(distance[-1]+(v-u).length)
        def interp(pts,target):
            j=next(j for j in range(len(distance)-1) if distance[j+1]>=target and distance[j+1]>distance[j])
            return pts[j].lerp(pts[j+1],(target-distance[j])/(distance[j+1]-distance[j]))
        turns=[]
        for i,d in enumerate(distance[1:-1],1):
            if d<span or d+span>distance[-1]:
                continue
            pair=[]
            for pts in (x,y):
                first=pts[i]-interp(pts,d-span)
                last=interp(pts,d+span)-pts[i]
                pair.append(degrees(first.angle(last)))
            turns.append(pair)
        return turns
    result={}
    for side in (-1,1):
        for label,rails in zip(("transverse","longitudinal"),groups):
            found=[sampled(ids,side) for ids in paths(rails)]
            for span in (.004,.008):
                pairs=[pair for curve in found if curve for pair in turns(*curve,span)]
                if pairs:
                    stats=[]
                    for values in zip(*pairs):
                        values=sorted(values)
                        stats.append([values[round(.9*(len(values)-1))],values[-1]])
                    result[f"{side}_{label}_{span}"]={"samples":len(pairs),"p90_peak_before_after":stats,
                                                       "skipped_rails":sum(x is None for x in found)}
    return result

if __name__=="__main__":
    print("AUTHORED_GUIDE_PROJECTION",json.dumps(measure(*map(Path,sys.argv[sys.argv.index("--")+1:]))))
