"""Compare exact runtime topology and protected ear channels on two generated BLENDs."""
from collections import Counter
import json
from math import atan2, degrees
from pathlib import Path
import sys
import bpy

def snapshot(directory):
    bpy.ops.wm.open_mainfile(filepath=str(directory/"aster_head_runtime_morph.blend"),
                             load_ui=False,use_scripts=False)
    m=bpy.data.objects["Face"].data
    regs=[a.value for a in m.attributes["NormalRegion"].data]
    polys=[(tuple(f.vertices),tuple(f.loop_indices),r,f.material_index,f.use_smooth)
           for f,r in zip(m.polygons,regs)]
    report=json.loads((directory/"generation_report.json").read_text(encoding="utf-8"))
    anchors=report["ear_root_fit"]
    positions=[v.co.copy() for v in m.vertices]
    from mathutils import Vector
    from mathutils.kdtree import KDTree
    tree=KDTree(len(positions))
    for i,point in enumerate(positions):
        tree.insert(point,i)
    tree.balance()
    root_ids=set()
    for ear in anchors:
        for x,y,z in ear["root_positions"]+[ear["lower_bridge_root_position"]]:
            _,i,d=tree.find(Vector((x,y,z-.021)))
            assert d<.000002
            root_ids.add(i)
    # Include the +200 authoring regions if this export contains them; do
    # not infer that missing labels prove dorsal geometry was audited.
    ear_regs={47,48,147,148,157,158,247,248,347,348,357,358}
    ear_ids={i for verts,_,r,_,_ in polys if r in ear_regs for i in verts}|root_ids
    collar={j for j,(verts,_,_,_,_) in enumerate(polys) if ear_ids.intersection(verts)}
    return dict(pos=positions,polys=polys,collar=collar,root_ids=root_ids,
                ear_regions=Counter(r for _,_,r,_,_ in polys if r in ear_regs),
                edges={tuple(sorted(e.vertices)):(e.use_edge_sharp,e.use_seam,
                    m.attributes["crease_edge"].data[e.index].value) for e in m.edges},
                uv={layer.name:[tuple(d.uv) for d in layer.data] for layer in m.uv_layers},
                normals=[n.vector.copy() for n in m.corner_normals],
                motion={k.name:[d.co-p for d,p in zip(k.data,positions)]
                        for k in m.shape_keys.key_blocks[1:]},
                experiment=report.get("experimental_late_cheek"))

def compare(a,b):
    assert (a["polys"],a["edges"])==(b["polys"],b["edges"]), "Runtime identity diverged"
    assert a["root_ids"]==b["root_ids"] and a["collar"]==b["collar"]
    assert a["uv"].keys()==b["uv"].keys() and a["motion"].keys()==b["motion"].keys()
    collar=a["collar"]
    vertices={i for j in collar for i in a["polys"][j][0]}
    loops={i for j in collar for i in a["polys"][j][1]}
    def angle(u,v):
        x,y,z=tuple(u); i,j,k=tuple(v)
        cross=((y*k-z*j)**2+(z*i-x*k)**2+(x*j-y*i)**2)**.5
        return degrees(atan2(cross,x*i+y*j+z*k))
    complete_delta=[(p-q).length for p,q in zip(a["pos"],b["pos"])]
    return dict(vertices=len(a["pos"]),triangles=len(a["polys"]),protected_faces=len(collar),
        protected_vertices=len(vertices),root_count=len(a["root_ids"]),regions=a["ear_regions"],
        moved_vertices=sum(d>1e-8 for d in complete_delta),max_move_mm=1000*max(complete_delta),
        protected_move_mm=1000*max(complete_delta[i] for i in vertices),
        protected_corner_normal_change_deg=max(angle(a["normals"][i],b["normals"][i]) for i in loops),
        protected_uv_error={k:max(abs(x-y) for i in loops for x,y in zip(v[i],b["uv"][k][i]))
                            for k,v in a["uv"].items()},
        protected_morph_error_m={k:max((v[i]-b["motion"][k][i]).length for i in vertices)
                                for k,v in a["motion"].items()},
        experiment=b["experiment"])

if __name__=="__main__":
    a,b=map(Path,sys.argv[sys.argv.index("--")+1:])
    result=compare(snapshot(a),snapshot(b))
    assert result["protected_move_mm"]==0 and not any(result["protected_uv_error"].values())
    assert result["protected_corner_normal_change_deg"]<.00001
    assert not any(result["protected_morph_error_m"].values())
    print("LATE_CHEEK_RUNTIME",json.dumps(result,sort_keys=True))
