"""Run one isolated jaw-owner probe against the real baseline Blender replay."""
import json
from pathlib import Path
import sys
import bpy
sys.path.insert(0,str(Path(__file__).resolve().parent))
import trace_jaw_stages as t
from verify_authored_jaw_runtime import lower_rim
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from jaw_only_ownership import snapshot, anchored_jaw_skin


def main():
    directory, plan, destination = sys.argv[sys.argv.index("--")+1:]
    result={}
    guide=[]
    t.stages={}
    def adapt(directory,runtime,scope):
        runtime=t.patch(directory,runtime,scope)
        def finish(data):
            t.capture("base_terminal",data)
            region=[a.value for a in data.attributes["NormalRegion"].data]
            result["base_raw"]=lower_rim(data,region)
            result["guard"]=anchored_jaw_skin(data,guide[0])
            result["candidate_raw"]=lower_rim(data,region)
            t.capture("candidate_terminal",data)
        scope["capture_guide"]=lambda data: guide.append(snapshot(data))
        scope["finish"]=finish
        anchor='        capture("first_UV2", data)\n'
        assert runtime.count(anchor)==1
        return runtime.replace(anchor,anchor+"        capture_guide(data)\n",1)+"        finish(data)\n"
    sys.argv=["probe","--",directory,plan]
    t.replay(adapt=adapt)
    bpy.ops.wm.open_mainfile(filepath=str(Path(directory)/"aster_head_runtime_morph.blend"),
                            load_ui=False,use_scripts=False)
    t.capture("actual_export",bpy.data.objects["Face"].data)
    a=t.stages["base_terminal"]
    b=t.stages["candidate_terminal"]
    assert t.stages["actual_export"]==a, "Base geometry did not reproduce the hand-test export"
    result["measurement"]=t.evaluate(a,b)
    result["changed_coordinates"]=sum(p!=q for p,q in zip(a[0],b[0]))
    result["connectivity_identical"]=a[1]==b[1]
    result["protected_faces_exact"]=all(
        all(a[0][i]==b[0][i] for i in ids) for r,ids in a[1]
        if r not in t.SKIN or max(a[0][i][2] for i in ids)>=t.COLLAR_Z)
    Path(destination).write_text(json.dumps(result,indent=2),encoding="utf-8")
    print("JAW_ONLY",json.dumps({k:v for k,v in result.items() if k!="measurement"}),flush=True)


if __name__=="__main__":
    main()
