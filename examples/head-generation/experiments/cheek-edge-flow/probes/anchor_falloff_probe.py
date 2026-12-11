import bpy,sys,json
from pathlib import Path
args=sys.argv[sys.argv.index("--")+1:]
sys.path.insert(0,str(Path.cwd()/"examples/head-generation/facial_surface"))
src=Path(args[2]).read_text(encoding="utf-8-sig")
exec(src)
bpy.ops.wm.open_mainfile(filepath=args[0],load_ui=False,use_scripts=False)
m=bpy.data.objects["Face"].data
if not m.attributes.get("MouthOpenDelta"):
 delta=m.attributes.new("MouthOpenDelta","FLOAT_VECTOR","POINT")
 for v,k in zip(delta.data,m.shape_keys.key_blocks[1].data):v.vector=k.co-m.shape_keys.key_blocks[0].data[k.index].co
cal=json.loads(Path(args[0]).with_name("face_style.json").read_text())["calibration"]
print(fair_face_perimeter(m,cal))
Path(args[1]).write_text(json.dumps(([list(v.co) for v in m.vertices],[[list(f.vertices),m.attributes["NormalRegion"].data[f.index].value] for f in m.polygons])))
