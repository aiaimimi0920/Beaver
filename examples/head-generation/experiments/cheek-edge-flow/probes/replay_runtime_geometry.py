"""Replay emitted runtime geometry from one editable export; never save the scene.

Inputs: directory containing a trusted generated editable BLEND and emitted
modules, and its matching source-plan JSON. The replay executes those local
generation sources in Blender and merely reports counters and ear digests.
"""
import ast
import json
from pathlib import Path
import sys
import bmesh
import bpy


def main(*, adapt=None):
    directory, plan_path = map(Path, sys.argv[sys.argv.index("--")+1:])
    bpy.ops.wm.open_mainfile(filepath=str(directory/"aster_head_editable.blend"),
                             load_ui=False,use_scripts=False)
    report=json.loads((directory/"generation_report.json").read_text(encoding="utf-8"))
    plan=json.loads(plan_path.read_text(encoding="utf-8"))
    code=plan["helpers"][plan["prefix"]+"pipeline_runtime.py"]
    stop='        report["ear_shared_seams"] = verify_ear_seams(data, report["ear_root_fit"])'
    assert code.count(stop)==1
    code=code.split(stop)[0].replace("        from ears import verify_ear_seams\n","")
    parts=[bpy.data.objects[row["name"]] for row in report["parts"]]
    groups={"Face":[o for o in parts if o.get("npr_role")=="Face"]}
    sys.path.insert(0,str(directory))
    # Final reporting overwrites the pre-join anchor positions. Recover those
    # positions from the actual standalone authored ear and its bridge topology.
    for entry in report["ear_root_fit"]:
        ear=bpy.data.objects[entry["name"]].data
        n=entry["root_vertices"]
        root_ids=[0,*[1+6*k for k in range(n-2)],1+6*(n-2)]
        bridge_ids=[len(ear.vertices)-2,2+6*(n-2),0]
        assert set(ear.polygons[-2].vertices)==set(bridge_ids)
        def original_pos(i):
            p=ear.vertices[i].co
            return [p.x,p.y,p.z+.021]
        entry["root_positions"]=[original_pos(i) for i in root_ids]
        entry["lower_bridge_root_position"]=original_pos(bridge_ids[0])
        entry["lower_bridge_triangle_positions"]=[original_pos(i) for i in bridge_ids]
    import types
    face=types.ModuleType("face")
    face.STYLE=report["style_parameters"]
    face.__file__=str(directory/"face.py")
    sys.modules["face"]=face
    source=Path(face.__file__).read_text(encoding="utf-8")
    source="\n".join(line for line in source.splitlines() if not line.startswith("from facial_surface_runtime import "))
    exec(compile(source,face.__file__,"exec"),face.__dict__)
    import ear_silhouette

    def trace(label,mesh):
        import hashlib
        region=mesh.attributes["NormalRegion"]
        ear={47,48,147,148,157,158}
        faces=[(region.data[f.index].value,tuple(sorted(tuple(mesh.vertices[i].co) for i in f.vertices)))
               for f in mesh.polygons if region.data[f.index].value in ear]
        digest=hashlib.sha256(repr(sorted(faces)).encode()).hexdigest()[:16]
        print("TRACE",label,len(mesh.vertices),len(mesh.edges),len(mesh.polygons),len(faces),digest,flush=True)

    def wrap(name):
        original=getattr(ear_silhouette,name)
        def counted(data,*args,**kwargs):
            result=original(data,*args,**kwargs)
            tag=name+str(sorted((k,v) for k,v in kwargs.items() if isinstance(v,bool)))
            trace(tag,data)
            return result
        setattr(ear_silhouette,name,counted)

    for name in ("simplify_pinna_fans","rebuild_ear_side_panel","rebuild_crown_rail","fit_posterior_ear_return"):
        wrap(name)

    tree=ast.parse(code)
    lines=code.splitlines(keepends=True)
    for node in sorted(ast.walk(tree),key=lambda n:getattr(n,"end_lineno",0) or 0,reverse=True):
        if not isinstance(node,(ast.Assign,ast.Expr)) or node.col_offset!=8:
            continue
        line=lines[node.lineno-1]
        # A helper may read report[...] at the same indentation. Only
        # instrument stage writes, not local lookups inside such helpers.
        if line.lstrip().startswith(('report[', 'bm.to_mesh(')):
            label=line.strip().split('=')[0].strip()
            lines.insert(node.end_lineno, "        trace("+repr(label)+",members[0].data)\n")

    def faceuv(x,y):
        return max(0,min(1,.5+x/.235)),max(0,min(1,(y-1.5)/.31))

    scope=dict(bpy=bpy,bmesh=bmesh,groups=groups,report=report,trace=trace,
               C=report["style_parameters"]["calibration"],faceuv=faceuv)
    from mathutils import Vector
    from collections import Counter
    import math
    scope.update(math=math,Vector=Vector,Counter=Counter)
    geometry=plan["helpers"][plan["prefix"]+"pipeline_geometry.py"]
    start=0
    end=geometry.index("from main_curve import is_collinear_refinement",start)
    exec(compile(geometry[start:end],"<emitted jaw geometry>","exec"),scope)
    runtime="".join(lines)
    if adapt is not None:
        runtime=adapt(directory,runtime,scope)
    exec(compile(runtime,"<emitted geometry replay>","exec"),scope)

if __name__=="__main__":
    main()
