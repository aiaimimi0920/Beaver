"""Read-only authored cheek rail/late editable-domain intersection on the accepted cage."""
from collections import Counter
import json
from pathlib import Path
import sys
import bpy
from mathutils import Vector

sys.path.insert(0,str(Path(__file__).resolve().parent))
from replay_adaptive_panel import adapt as install_blink
from replay_runtime_geometry import main
from locked_cheek_remesh import capture_chart
from measure_connected_cheek_domain import describe_snapshot


def cage():
    mesh=bpy.data.objects["Face shell editable half"].data
    # Stable landmark rails from bac207d; actual adjacency/semantics validated below.
    grid=[tuple(range(35+13*j,41+13*j)) for j in range(5)]
    grid += [tuple(range(a,a+6)) for a in (274,246,218)]
    face_index={frozenset(f.vertices):f for f in mesh.polygons}
    edge_index={tuple(sorted(e.vertices)):e for e in mesh.edges}
    crease=mesh.attributes["crease_edge"]
    region=mesh.attributes["NormalRegion"]
    uv=mesh.uv_layers["UV2"]
    cells={}
    for j,(top,bottom) in enumerate(zip(grid,grid[1:])):
        for k in range(len(top)-1):
            ids=(top[k],top[k+1],bottom[k+1],bottom[k])
            poly=face_index[frozenset(ids)]
            assert set(poly.edge_keys)=={tuple(sorted(pair)) for pair in zip(ids,ids[1:]+ids[:1])}
            mapping={mesh.loops[i].vertex_index:uv.data[i].uv for i in poly.loop_indices}
            coords=[Vector(((mapping[i].x-.5)*.235,mapping[i].y*.31)) for i in ids]
            signs=[cross(b-a,c-b) for a,b,c in zip(coords,coords[1:]+coords[:1],coords[2:]+coords[:2])]
            if not (all(x>1e-12 for x in signs) or all(x< -1e-12 for x in signs)):
                raise ValueError(f"non-convex authored UV2 cell {(j,k)}")
            marked=[]
            for e in poly.edge_keys:
                edge=edge_index[e]
                if edge.use_seam or edge.use_edge_sharp or abs(crease.data[edge.index].value)>1e-6:
                    marked.append(tuple(sorted(e)))
            cells[j,k]=coords,marked,region.data[poly.index].value,ids
    return grid,cells


def cross(a,b):
    return a.x*b.y-a.y*b.x


def area(points):
    return abs(sum(cross(a,b) for a,b in zip(points,points[1:]+points[:1])))*.5


def intersection(poly,triangle):
    # Clip each authored triangle by one runtime triangle (convex), UV2 in meters.
    orientation=1 if cross(triangle[1]-triangle[0],triangle[2]-triangle[0])>0 else -1
    for a,b in zip(triangle,triangle[1:]+triangle[:1]):
        prev=poly
        poly=[]
        for p,q in zip(prev,prev[1:]+prev[:1]):
            x=orientation*cross(b-a,p-a)
            y=orientation*cross(b-a,q-a)
            if (x>=0)!=(y>=0):
                poly.append(p.lerp(q,x/(x-y)))
            if y>=0:poly.append(q)
    return area(poly)


def bounds(pts):
    return min(p.x for p in pts),min(p.y for p in pts),max(p.x for p in pts),max(p.y for p in pts)


def overlap(a,b):
    return a[0]<b[2] and b[0]<a[2] and a[1]<b[3] and b[1]<a[3]


def evaluate(data,grid,cells):
    xyz,faces,_,_,fixed,uv,*_=data
    domains=describe_snapshot(data,include_faces=True)
    results={}
    for side,domain in domains.items():
        parent=set(max((d for d in domain["largest_disks"] if d["simple_uv2_boundary"]),
                       key=lambda d:d["triangles"])["face_ids"])
        uses=Counter(tuple(sorted((a,b))) for i in parent
                     for a,b in zip(faces[i],faces[i][1:]+faces[i][:1]))
        rim={i for e,n in uses.items() if n==1 for i in e}
        inner={i for i in parent if not rim.intersection(faces[i])}
        coords={i:Vector((side*(v.x-.5)*.235,v.y*.31)) for i,v in uv["UV2"].items()}
        tris={i:[coords[v] for v in faces[i]] for i in sorted(parent)}
        tri_boxes={i:bounds(t) for i,t in tris.items()}
        observed={}
        for key,(quad,marked,region,_) in cells.items():
            authored=[quad[:3],[quad[0],quad[2],quad[3]]]
            patch=area(authored[0])+area(authored[1])
            bb=bounds(quad)
            per_tri={i:sum(intersection(p,t) for p in authored) for i,t in tris.items()
                     if overlap(bb,tri_boxes[i])}
            a=sum(val for i,val in per_tri.items() if i in inner)
            b=sum(val for i,val in per_tri.items() if i not in inner)
            if patch==0 or a+b>patch*1.001:
                raise ValueError(f"degenerate/overlapping UV2 domain at {key}")
            observed[key]=(patch,a,b,region,marked)
        # Report the largest UV-contained rectangular strip, and exactly which original
        # marked edges it would touch. This is coverage, not pose/shape acceptance.
        choices=[]
        for j0 in range(len(grid)-1):
            for j1 in range(j0+1,len(grid)):
                for k0 in range(len(grid[0])-1):
                    for k1 in range(k0+1,len(grid[0])):
                        sub=[observed[j,k] for j in range(j0,j1) for k in range(k0,k1)]
                        if any(a/p<.99999 for p,a,b,reg,marks in sub):
                            continue
                        marked={e for _,_,_,_,marks in sub for e in marks}
                        sub_edge_count=Counter(tuple(sorted((a,b))) for j in range(j0,j1) for k in range(k0,k1)
                             for ids in [cells[j,k][3]] for a,b in zip(ids,ids[1:]+ids[:1]))
                        area_mm2=sum(p for p,*_ in sub)*1e6
                        choices.append(dict(cells=len(sub),rows=j1-j0,cols=k1-k0,
                            corners=[grid[j][k] for j,k in ((j0,k0),(j0,k1),(j1,k1),(j1,k0))],
                            candidate_uv_area_mm2=round(area_mm2,3),
                            marked_edges=len(marked),marked_interior=sum(sub_edge_count[e]==2 for e in marked)))
        results[side]=dict(parent_triangles=len(parent),inner_triangles=len(inner),
                           inner_uv_area_mm2=round(1e6*sum(area(tris[i]) for i in inner),3),
                           cells={f"{j},{k}":[round(100*a/p,1),round(100*b/p,1),r,len(m)]
                                  for (j,k),(p,a,b,r,m) in observed.items()},
                           candidates=sorted(choices,key=lambda ch:(-ch["cells"],ch["marked_interior"],-ch["candidate_uv_area_mm2"]))[:6])
    return results


def adapt(directory, code, scope):
    grid,cells=cage()
    code=install_blink(directory,code,scope)
    def audit(mesh,ears,prior,cal):
        data=capture_chart(mesh,ears,prior,cal)
        print("AUTHORED_QUAD_STRIP",json.dumps(evaluate(data,grid,cells),sort_keys=True),flush=True)
        return {"applied":False,"probe_only":True}
    scope["apply_locked_cheek_chart"]=audit
    return code


if __name__=="__main__":
    # Verify both clip windings and full / partial / disjoint coverage before replay.
    a,b,c,d=(Vector(p) for p in ((0,0),(2,0),(2,2),(0,2)))
    p=[a,b,d]
    for t,target in ((p,2),([a,b,c],1),([b,c,b+c],0)):
        assert abs(intersection(p,t)-target)<1e-7
        assert abs(intersection(p,list(reversed(t)))-target)<1e-7
    main(adapt=adapt)
