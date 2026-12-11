import bpy,sys,json,itertools
from pathlib import Path
args=sys.argv[sys.argv.index("--")+1:]
p=Path(args[0])
src=Path(args[1]).read_text()
bpy.ops.wm.open_mainfile(filepath=str(p),load_ui=False,use_scripts=False)
obj=bpy.data.objects["Face"]
m=obj.data
if not m.attributes.get("MouthOpenDelta"):
 delta=m.attributes.new("MouthOpenDelta","FLOAT_VECTOR","POINT")
 for v,k in zip(delta.data,m.shape_keys.key_blocks[1].data):v.vector=k.co-m.shape_keys.key_blocks[0].data[k.index].co
cal=json.loads(p.with_name("face_style.json").read_text())["calibration"]
print(cal,flush=True)
v=[v.co.copy() for v in m.vertices]
faces=[[list(f.vertices),m.attributes["NormalRegion"].data[f.index].value] for f in m.polygons]
out={}
for w,z,lim,f in itertools.product((.10,.115,.13,.15),(.0128,.0165),(.290,.334),(1,2)):
 s=src.replace('x/(.20*height)',f'x/({w}*height)').replace('.0128*height',f'{z}*height').replace('.290*height',f'{lim}*height').replace('height*.290',f'height*{lim}').replace('))**2)**3','))**2)**3')
 if f==2:
  s=s.replace('max(0., 1.-(x/','max(0., 1.-(x/').replace('))**2)**3','))**2)**2')
 ns={};exec(s,ns)
 for vert,x in zip(m.vertices,v):vert.co=x
 m.update()
 r=ns['fair_face_perimeter'](m,cal)
 q=f'{w}-{z}-{lim}-{f}'
 out[q]=[r,[list(x.co) for x in m.vertices]]
Path(args[2]).write_text(json.dumps((faces,out)))
