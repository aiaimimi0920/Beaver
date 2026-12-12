import json
from pathlib import Path
import sys
import bpy
p=Path(sys.argv[sys.argv.index("--")+1])
bpy.ops.wm.open_mainfile(filepath=str(p/"aster_head_runtime_morph.blend"),load_ui=False,use_scripts=False)
sys.path.insert(0,str(p))
import ast

source=(p/"semantic_eye_runtime.py").read_text(encoding="utf-8")
nodes=[n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name in {"angular_coordinate","eye_warp","upper_shape","lower_coordinate","lower_shape","closure_delta"}]
exec(compile(ast.Module(body=nodes,type_ignores=[]),"<native blink field>","exec"))
m=bpy.data.objects["Face"].data
cal=json.loads((p/"generation_report.json").read_text(encoding="utf-8"))["style_parameters"]["calibration"]
r=m.attributes["NormalRegion"]
skin={i for f, region in zip(m.polygons,r.data) if region.value==1 for i in f.vertices}
skin-={i for f, region in zip(m.polygons,r.data) if region.value!=1 for i in f.vertices}
worst=0; mvs=0
for i in skin:
    co=m.vertices[i].co
    for side,name in ((-1,"blink.L"),(1,"blink.R")):
        v=co.copy()
        if side*co.x>0:
            v.z+=closure_delta(co.x,co.z+.021,"skin",cal)
        truth=m.shape_keys.key_blocks[name].data[i].co
        worst=max(worst,(v-truth).length)
        mvs+=v.z!=co.z
assert worst==0 and mvs
print("BLINK_PREDICTOR_PARITY",len(skin),mvs,worst)