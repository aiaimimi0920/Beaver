"""Audit exported fixed-rim cheek remesh against the accepted runtime model."""
import json
from collections import Counter
from math import atan2,degrees
from pathlib import Path
import sys
import bpy

def snapshot(p):
    def load(file):
        bpy.ops.wm.open_mainfile(filepath=str(p/file),load_ui=False,use_scripts=False)
        return bpy.data.objects["Face"].data
    m=load("aster_head_runtime_morph.blend")
    xyz=[tuple(v.co) for v in m.vertices]
    keys=list(m.shape_keys.key_blocks)[1:]
    deltas={k.name:[tuple(d.co-v.co) for d,v in zip(k.data,m.vertices)] for k in keys}
    region=[v.value for v in m.attributes["NormalRegion"].data]
    ear_regions={47,48,147,148,157,158,247,248,347,348,357,358}
    ear={i for f,r in zip(m.polygons,region) if r in ear_regions for i in f.vertices}
    protected={i for f,r in zip(m.polygons,region) if r!=1 or ear.intersection(f.vertices) for i in f.vertices}
    cn=[tuple(n.vector) for n in m.corner_normals]
    uv=[(layer.name,[tuple(l.uv) for l in layer.data]) for layer in m.uv_layers]
    faces=Counter()
    channels={}
    keep=Counter()
    edges=Counter()
    for f,r in zip(m.polygons,region):
        idx=tuple(f.vertices)
        coords=tuple(xyz[i] for i in idx)
        roll=min(range(len(coords)),key=lambda i:coords[i:]+coords[:i])
        key=(r,f.material_index,f.use_smooth,coords[roll:]+coords[:roll])
        faces[key]+=1
        for a,b in zip(coords,coords[1:]+coords[:1]):
            edges[a,b]+=1
        if r==1 and not ear.intersection(idx):
            continue
        keep[key]+=1
        ll=tuple(f.loop_indices)
        ll=ll[roll:]+ll[:roll]
        ii=idx[roll:]+idx[:roll]
        channels.setdefault(key,[]).append((tuple(cn[l] for l in ll),
                tuple((name,tuple(v[l] for l in ll)) for name,v in uv),
                tuple((name,tuple(v[i] for i in ii)) for name,v in deltas.items())))
    boundary={(a,b):n for (a,b),n in edges.items() if not edges[b,a]}
    crease=m.attributes["crease_edge"]
    marked=Counter((tuple(sorted(xyz[i] for i in e.vertices)), crease.data[e.index].value,
                    e.use_edge_sharp,e.use_seam) for e in m.edges
                   if crease.data[e.index].value or e.use_edge_sharp or e.use_seam)
    by_point={}
    for i,point in enumerate(xyz):
        by_point.setdefault(point,[]).append(tuple(v[i] for v in deltas.values()))
    report=json.loads((p/"generation_report.json").read_text(encoding="utf-8"))
    return dict(xyz=xyz,faces=faces,channels=channels,keep=keep,boundary=boundary,marked=marked,
                by_point=by_point,report=report,bridge_coords=[[xyz[i] for i in ear["lower_bridge_vertex_ids"]] for ear in report["ear_root_fit"]],ear_faces=sum(1 for f,r in zip(m.polygons,region) if r in ear_regions or ear.intersection(f.vertices)),
                protected_vertices=len(protected))

def angle(u,v):
    x,y,z=u;i,j,k=v
    cr=((y*k-z*j)**2+(z*i-x*k)**2+(x*j-y*i)**2)**.5
    return degrees(atan2(cr,x*i+y*j+z*k))

def compare(a,b):
    assert a["boundary"]==b["boundary"], "Open boundary geometry/direction changed"
    assert a["marked"]==b["marked"], "Marked crease/sharp/seam changed"
    assert a["keep"]==b["keep"], "Protected winding or geometry differs"
    assert a["by_point"].keys()>=b["by_point"].keys(), "Survivor locations moved"
    bad_motion=sum(not Counter(a["by_point"][point])>=Counter(pose) for point,pose in b["by_point"].items())
    assert bad_motion==0, f"{bad_motion} surviving positions changed morph deltas"
    changed_uv=0
    peak=0
    for key in a["keep"]:
        first=sorted(a["channels"][key],key=lambda t:(t[1],t[2],t[0]))
        second=sorted(b["channels"][key],key=lambda t:(t[1],t[2],t[0]))
        for x,y in zip(first,second):
            changed_uv+=x[1]!=y[1]
            peak=max(peak,*(angle(u,v) for u,v in zip(x[0],y[0])))
    assert not changed_uv and peak<.0002,(changed_uv,peak)
    report=b["report"]["experimental_cheek_remesh"]
    assert report["applied"] and report["removed_vertices"]==len(a["xyz"])-len(b["xyz"])
    assert report["removed_triangles"]==sum(a["faces"].values())-sum(b["faces"].values())
    return dict(vertices=[len(a["xyz"]),len(b["xyz"])],
                triangles=[sum(a["faces"].values()),sum(b["faces"].values())],
                marks=sum(a["marked"].values()),boundaries=len(a["boundary"]),
                protected_faces=sum(a["keep"].values()),ear_faces=a["ear_faces"],
                protected_normals_max_change_deg=peak,protected_uv_changed=changed_uv,
                survivor_morph_changes=bad_motion,experiment=report,
                ear_bridge_metadata_current=a["bridge_coords"]==b["bridge_coords"],
                ear_seams_unchanged=a["report"]["ear_shared_seams"]==b["report"]["ear_shared_seams"])

if __name__=="__main__":
    a,b=map(Path,sys.argv[sys.argv.index("--")+1:])
    print("LOCKED_CHEEK_EXPORT_AUDIT",json.dumps(compare(snapshot(a),snapshot(b)),sort_keys=True))
