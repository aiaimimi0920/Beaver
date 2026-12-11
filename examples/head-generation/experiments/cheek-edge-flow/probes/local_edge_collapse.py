import bpy,sys,math,json
from pathlib import Path
from collections import defaultdict, Counter
from mathutils.bvhtree import BVHTree
p=Path(sys.argv[sys.argv.index("--")+1])
bpy.ops.wm.open_mainfile(filepath=str(p),load_ui=False,use_scripts=False)
m=bpy.data.objects["Face"].data
co=[v.co.copy() for v in m.vertices]
keys=list(m.shape_keys.key_blocks)
poses=[co]+[[q.co.copy() for q in k.data] for k in keys[1:]]
regs=m.attributes['NormalRegion'];crease=m.attributes.get('crease_edge')
faces={f.index:tuple(f.vertices) for f in m.polygons}
inc=defaultdict(set);share=defaultdict(set)
def edge(a,b):return tuple(sorted((a,b)))
for k,t in faces.items():
 for a,b in zip(t,t[1:]+t[:1]):
  inc[a].add(k);share[edge(a,b)].add(k)
protected={v for e in m.edges if e.use_seam or e.use_edge_sharp or (crease and crease.data[e.index].value>0) or len(share[edge(*e.vertices)])!=2 for v in e.vertices}
def allow(i):
 x,y,z=co[i]
 return i not in protected and .046<abs(x)<.103 and -.046<y<.030 and 1.57<z<1.735 and all(regs.data[k].value==1 for k in inc[i])
def sort_edges():
 return sorted(( (co[a]-co[b]).length,a,b) for a,b in share if allow(a) and allow(b))
def calc(t,pos):
 a,b,c=(pos[i] for i in t);area=(b-a).cross(c-a)
 return area, 2*math.sqrt(3)*area.length/((b-a).length_squared+(c-b).length_squared+(a-c).length_squared)
def sample(tris,pos):
 edges={edge(a,b) for t in tris for a,b in zip(t,t[1:]+t[:1])}
 return [(pos[a]+pos[b])*.5 for a,b in edges]+[(pos[a]+pos[b]+pos[c])/3 for a,b,c in tris]+[pos[i] for t in tris for i in t]
def attempt(a,b):
 affected=inc[a]|inc[b]; both=inc[a]&inc[b]
 if len(both)!=2 or max(len(inc[a]),len(inc[b]))>9:return
 neighbors=lambda v:{i for k in inc[v] for i in faces[k]}-{v}
 if len(neighbors(a)&neighbors(b))!=2:return
 old=[faces[k] for k in sorted(affected)]
 new={k:tuple(b if i==a else i for i in faces[k]) for k in sorted(affected-both)}
 if any(len(set(t))!=3 for t in new.values()):return
 worst=0
 for pose in poses:
  q0=[calc(t,pose)[1] for t in old]; q1=[]
  for k,t in new.items():
   norm,q=calc(t,pose); prev,_=calc(faces[k],pose)
   if q<.19 or norm.dot(prev)<.42*prev.length_squared:return
   q1.append(q)
  if min(q1)<min(q0)-.02 or sum(q<.34 for q in q1)>=sum(q<.34 for q in q0):return
  for source,target in ((old,list(new.values())),(list(new.values()),old)):
   indices=sorted({i for t in target for i in t});remap={i:j for j,i in enumerate(indices)}
   tree=BVHTree.FromPolygons([pose[i] for i in indices],[[remap[i] for i in t] for t in target],all_triangles=True)
   d=max(tree.find_nearest(v)[3] for v in sample(source,pose))
   if d>.00060:return
   worst=max(worst,d)
 return worst, affected,new
tally=[]
for length,a,b in sort_edges():
 if length>.004:break
 if not allow(a) or not allow(b) or edge(a,b) not in share:continue
 for dead,keep in ((a,b),(b,a)):
  result=attempt(dead,keep)
  if result:break
 else:continue
 worst, affected,new=result
 # disallow overlapping patches so per-edge distance limits cannot accumulate
 protected.update(i for k in affected for i in faces[k])
 for k in affected:
  t=faces.pop(k)
  for u,v in zip(t,t[1:]+t[:1]):
   inc[u].remove(k);key=edge(u,v)
   share[key].remove(k)
   if not share[key]:del share[key]
 for k,t in new.items():
  faces[k]=t
  for u,v in zip(t,t[1:]+t[:1]):
   inc[u].add(k);share[edge(u,v)].add(k)
 tally.append((dead,keep,length,worst))
print("Safe collapses",len(tally),"removed faces",len(tally)*2,"max surface deviation",max([t[-1] for t in tally],default=None), "left right",Counter(int(co[t[0]].x>0) for t in tally),flush=True)
print("Face collapse pairs",tally)
