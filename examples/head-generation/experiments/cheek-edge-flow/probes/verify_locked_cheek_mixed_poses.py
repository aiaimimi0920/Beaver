"""Audit exported replacement triangle area over simultaneous shape-key weights."""
from itertools import product
import json
from pathlib import Path
import sys
import bpy
from mathutils import Matrix, Vector

def load(d):
    bpy.ops.wm.open_mainfile(filepath=str(d/"aster_head_runtime_morph.blend"),
                             load_ui=False,use_scripts=False)
    return bpy.data.objects["Face"].data

def identity(mesh,poly):
    p=tuple(tuple(mesh.vertices[i].co) for i in poly.vertices)
    return min(p[i:]+p[:i] for i in range(len(p)))

def minimum(g,h):
    n=len(g)
    floor=1.; minimum_weights=[0.]*n
    for pattern in product((-1,0,1),repeat=n):
        free=[i for i in range(n) if pattern[i]<0]
        u=[max(t,0) for t in pattern]
        if free:
            m=[[2*h[i][j] for j in free] for i in free]
            rhs=[-g[i]-2*sum(h[i][j]*u[j] for j in range(n) if j not in free) for i in free]
            if len(free)==1:
                if abs(m[0][0])<1e-12:
                    continue
                sol=[rhs[0]/m[0][0]]
            else:
                mm=Matrix(m)
                if abs(mm.determinant())<1e-12:
                    continue
                sol=mm.inverted()@Vector(rhs)
            if any(not (0<t<1) for t in sol):
                continue
            for i,t in zip(free,sol):
                u[i]=t
        score=1+sum(x*y for x,y in zip(g,u))+sum(h[i][j]*u[i]*u[j] for i in range(n) for j in range(n))
        if score<floor:
            floor=score; minimum_weights=u
    return floor,minimum_weights

def audit(start,other):
    a=load(start)
    before={identity(a,f) for f in a.polygons}
    b=load(other)
    keys=list(b.shape_keys.key_blocks)[1:]
    added=[tuple(f.vertices) for f in b.polygons if identity(b,f) not in before]
    worst=1.; min_pos=None; min_weights={}
    for a,d,c in added:
        va,vd,vc=(b.vertices[i].co for i in (a,d,c))
        p,q=vd-va,vc-va
        normal=p.cross(q)
        norm=normal.length_squared
        assert norm>0
        dp,dq,active=[],[],[]
        for key in keys:
            x,y,z=(key.data[i].co-v for i,v in zip((a,d,c),(va,vd,vc)))
            if (y-x).length or (z-x).length:
                active.append(key.name)
                dp.append(y-x)
                dq.append(z-x)
        g=[normal.dot(x.cross(q)+p.cross(y))/norm for x,y in zip(dp,dq)]
        h=[[normal.dot(x.cross(v)+u.cross(y))/(2*norm) for u,v in zip(dp,dq)] for x,y in zip(dp,dq)]
        value,weights=minimum(g,h)
        if value<worst:
            worst=value; min_pos=[tuple(v) for v in (va,vd,vc)]; min_weights=dict(zip(active,weights))
    return dict(replacement_faces=len(added),min_combined_area_ratio=worst,
                key_names=[k.name for k in keys],min_triangle_positions=min_pos,min_weights=min_weights)

if __name__=="__main__":
    a,b=map(Path,sys.argv[sys.argv.index("--")+1:])
    report=audit(a,b)
    assert report["replacement_faces"] and report["min_combined_area_ratio"]>0
    print("LOCKED_CHEEK_MIXED_POSES",json.dumps(report,sort_keys=True))
