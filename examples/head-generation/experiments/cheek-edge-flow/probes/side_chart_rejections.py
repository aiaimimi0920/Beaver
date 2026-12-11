import bpy,sys,json
from pathlib import Path
from mathutils import Vector
from mathutils.kdtree import KDTree
args=sys.argv[sys.argv.index("--")+1:]
p=Path(args[0]); src=Path("examples/head-generation/facial_surface/source_ear_side_panel.py").read_text()
bpy.ops.wm.open_mainfile(filepath=args[0],load_ui=False,use_scripts=False)
obj=bpy.data.objects["Face"]; m=obj.data
kd=KDTree(len(m.vertices))
for v in m.vertices:kd.insert(v.co,v.index)
kd.balance()
report=json.loads(p.with_name("generation_report.json").read_text())
roots=[[kd.find(Vector((x,y,z-.021)))[1] for x,y,z in item["root_positions"]] for item in report["ear_root_fit"]]
protected=[kd.find(Vector((x,y,z-.021)))[1] for item in report["ear_root_fit"] for x,y,z in [item["lower_bridge_root_position"]]]
if not m.attributes.get("MouthOpenDelta"):
 delta=m.attributes.new("MouthOpenDelta","FLOAT_VECTOR","POINT")
 for v,k in zip(delta.data,m.shape_keys.key_blocks[1].data):v.vector=k.co-m.shape_keys.key_blocks[0].data[k.index].co
obj.shape_key_clear()
actual='side*p.x > .052 and -.062 < p.y < .036 and 1.612 < p.z < 1.732'
for n,range_ in enumerate((
 'side*p.x > .053 and -.026 < p.y < .035 and 1.565 < p.z < 1.606',
 'side*p.x > .045 and -.04 < p.y < .035 and 1.65 < p.z < 1.735',
 'side*p.x > .055 and -.037 < p.y < .035 and 1.57 < p.z < 1.735',
 'side*p.x > .065 and -.022 < p.y < .035 and 1.57 < p.z < 1.735',
)):
 for radius in (.007,):
  mesh=m.copy()
  f=src.replace(actual,range_).replace('.007**2',str(radius)+'**2').replace('and all(inside(v.co) for v in f.verts))','and side*f.normal.x > .28 and all(inside(v.co) for v in f.verts))')
  import re
  serial=[0]
  def why(m):
   serial[0]+=1
   return m[1]+f'print("chart guard {serial[0]}",side); return'
  f=re.sub(r'(?m)^([ ]+)return$',why,f)
  scope={};exec(f,scope); res,_=scope["rebuild_ear_side_panel"](mesh,roots,protected)
  print("Face chart diagnostic",n,radius,res,flush=True)
  bpy.data.meshes.remove(mesh)
