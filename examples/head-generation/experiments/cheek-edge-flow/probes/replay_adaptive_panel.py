"""Run the whole-panel chart against the real, read-only Blender runtime replay."""
import ast
import json
from pathlib import Path
import sys
import types
sys.path.insert(0,str(Path(__file__).resolve().parent))
from cheek_pose_floor import triangle_mix_floor
from locked_cheek_remesh import capture_chart
from measure_connected_cheek_domain import describe_snapshot
from replay_runtime_geometry import main
from adaptive_panel import adaptive_panel

def adapt(directory, code, scope):
    # Load only the exact retained blink expressions, avoiding rig/export side effects.
    s_eye=types.ModuleType("semantic_eye_runtime")
    ds=(directory/"semantic_eye_runtime.py").read_text(encoding="utf-8")
    keep={"angular_coordinate","eye_warp","upper_shape","lower_coordinate","lower_shape","closure_delta"}
    nodes=[n for n in ast.parse(ds).body if isinstance(n,ast.FunctionDef) and n.name in keep]
    if {n.name for n in nodes}!=keep:
        raise ValueError("Missing native blink expression")
    exec(compile(ast.Module(body=nodes,type_ignores=[]),"<closure replay>","exec"),s_eye.__dict__)
    sys.modules["semantic_eye_runtime"]=s_eye
    def run(mesh,ears,prior,cal):
        data=capture_chart(mesh,ears,prior,cal)
        domains=describe_snapshot(data,include_faces=True)
        disks={side:max((x for x in d["largest_disks"] if x["simple_uv2_boundary"]),
                        key=lambda x:x["triangles"])["face_ids"] for side,d in domains.items()}
        result={flag:adaptive_panel(data,disks,triangle_mix_floor,enforce_quality=flag) for flag in (False,True)}
        print("ADAPTIVE_CHEEK_PANEL",json.dumps(result,sort_keys=True),flush=True)
        return {"applied":False,"probe_only":True}
    marker='        report["experimental_cheek_remesh"] = apply_locked_cheek_chart(data, report["ear_root_fit"], pinna_prior_normals, C)'
    if code.count(marker)!=1:
        raise ValueError("Expected guarded cheek-remesh replay stage")
    scope["apply_locked_cheek_chart"]=run
    return code

if __name__=="__main__":
    main(adapt=adapt)
