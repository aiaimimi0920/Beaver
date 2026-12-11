import bpy,sys,json
from pathlib import Path
src,out=sys.argv[sys.argv.index("--")+1:]
bpy.ops.wm.open_mainfile(filepath=src,load_ui=False,use_scripts=False)
m=bpy.data.objects["Face"].data
Path(out).write_text(json.dumps(([list(v.co) for v in m.vertices],[[list(f.vertices),m.attributes["NormalRegion"].data[f.index].value] for f in m.polygons])))
