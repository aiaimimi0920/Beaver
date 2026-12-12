"""Find a connected, UV-consistent cheek panel for the next re-topology experiment."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from locked_cheek_remesh import snapshot

def describe(p):
    return describe_snapshot(snapshot(p))

def describe_snapshot(data, *, include_faces=False):
    xyz,faces,_,uses,fixed,uv,_,meta,splits=data
    boundary_vertices=fixed|splits
    results={}
    for side in (-1,1):
        chosen=set()
        uv_signs={}
        geom=Counter()
        for j,t in enumerate(faces):
            if len(t)!=3 or boundary_vertices.intersection(t):
                continue
            if not all(.034<side*xyz[i].x<.090 and -.086<xyz[i].y<-.028 and 1.565<xyz[i].z<1.628 for i in t):
                continue
            signs=[]
            for name,layer in sorted(uv.items()):
                a,b,c=(layer[i] for i in t)
                det=(b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x)
                if abs(det)<=1e-12 and max((a-b).length,(a-c).length)<=1e-8:
                    signs.append(0)
                else:
                    signs.append(1 if det>1e-12 else -1 if det< -1e-12 else None)
            if None in signs:
                geom["ambiguous_uv_triangles"]+=1
                continue
            chosen.add(j)
            uv_signs[j]=tuple(signs)
        edges=defaultdict(list)
        for j in chosen:
            f=faces[j]
            for a,b in zip(f,f[1:]+f[:1]):
                edges[tuple(sorted((a,b)))].append(j)
        adj=defaultdict(set)
        for j in chosen:
            f=faces[j]
            for a,b in zip(f,f[1:]+f[:1]):
                e=tuple(sorted((a,b)))
                if uses[e]!=2:
                    continue
                for k in edges[e]:
                    if k!=j and uv_signs[k]==uv_signs[j] and meta[k]==meta[j]:
                        adj[j].add(k)
        comps=[]
        while chosen:
            stack=[chosen.pop()]
            ids=set(stack)
            while stack:
                for k in adj[stack.pop()]:
                    if k not in ids:
                        ids.add(k);chosen.remove(k);stack.append(k)
            tris=[faces[k] for k in ids]
            incidence=Counter(tuple(sorted((a,b))) for t in tris for a,b in zip(t,t[1:]+t[:1]))
            hull=[e for e,n in incidence.items() if n==1]
            degree=Counter(v for e in hull for v in e)
            verts={v for t in tris for v in t}
            if not degree:continue
            hull_adj=defaultdict(set)
            for x,y in hull:hull_adj[x].add(y);hull_adj[y].add(x)
            origin=next(iter(degree));stack=[origin];seen={origin}
            while stack:
                ns=hull_adj[stack.pop()]-seen
                seen.update(ns);stack.extend(ns)
            euler=len(verts)-len(incidence)+len(tris)
            disk=all(n==2 for n in degree.values()) and seen==set(degree) and euler==1 and max(incidence.values())<=2
            flat=uv["UV2"]
            def hit(e,f):
                a,b=(flat[i] for i in e);c,d=(flat[i] for i in f)
                def cross(a,b,c):
                    return (b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x)
                def orient(x):
                    return 1 if x>1e-12 else -1 if x < -1e-12 else 0
                def contains(a,b,c):
                    return all(min(x,y)-1e-9<=z<=max(x,y)+1e-9 for x,y,z in zip(a,b,c))
                ab,ac,cd,ce=(orient(x) for x in (cross(a,b,c),cross(a,b,d),cross(c,d,a),cross(c,d,b)))
                return ((ab*ac<0 and cd*ce<0) or (not ab and contains(a,b,c))
                        or (not ac and contains(a,b,d)) or (not cd and contains(c,d,a))
                        or (not ce and contains(c,d,b)))
            simple_uv2 = disk and len({tuple(flat[i]) for i in degree})==len(degree) and not any(
                hit(e,f) for j,e in enumerate(hull) for f in hull[j+1:] if not set(e).intersection(f))
            span=[round(1000*(max(xyz[v][axis] for v in verts)-min(xyz[v][axis] for v in verts)),3) for axis in range(3)]
            item=dict(triangles=len(tris),inner_vertices=len(verts)-len(degree),
                      rim_vertices=len(degree),span_xyz_mm=span,one_disk=disk,simple_uv2_boundary=simple_uv2)
            if include_faces:
                item["face_ids"]=sorted(ids)
            comps.append(item)
        results[side]=dict(component_count=len(comps),ambiguous_uv_triangles=geom["ambiguous_uv_triangles"],
                           largest=sorted(comps,key=lambda c:-c["triangles"])[:3],
                           largest_disks=sorted((c for c in comps if c["one_disk"]),key=lambda c:-c["triangles"])[:3])
    return results

if __name__=="__main__":
    print("CHEEK_CONNECTED_DOMAIN",json.dumps(describe(Path(sys.argv[sys.argv.index("--")+1])),sort_keys=True))
