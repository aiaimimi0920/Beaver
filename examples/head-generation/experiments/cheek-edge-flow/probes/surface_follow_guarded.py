"""Neutral feasibility only: redistribute coarse edges on accepted continuous surface."""
import bpy,math,sys,json
from pathlib import Path
from collections import defaultdict,Counter
from mathutils import Vector
from mathutils.bvhtree import BVHTree
a,b,p=sys.argv[sys.argv.index("--")+1:]
def read(s):
 bpy.ops.wm.open_mainfile(filepath=s,load_ui=False,use_scripts=False)
 m=bpy.data.objects["Face"].data
 x=[v.co.copy() for v in m.vertices]
 r=m.attributes["NormalRegion"];cn=m.attributes.get("crease_edge")
 f=[(tuple(q.vertices),r.data[q.index].value) for q in m.polygons]
 pin={i for e in m.edges if e.use_seam or e.use_edge_sharp or (cn and cn.data[e.index].value>1e-5) for i in e.vertices}
 return x,f,pin
x,fs,_=read(a);y,gs,pin=read(b)
skin=[t for t,r in fs if r==1]
# Sample the same front cheek, excluding all hard seams and actual corners.
def band(u):
 return .024<abs(u.x)<.088 and 1.547<u.z<1.607 and u.y<.005
mesh=[t for t,r in gs if r==1]
tree=BVHTree.FromPolygons(x,skin,all_triangles=True)
nb=defaultdict(set);inc=defaultdict(list);edge=Counter()
for t,r in gs:
 for i in t:inc[i].append((t,r))
for t in mesh:
 for i,j in zip(t,t[1:]+t[:1]):
  nb[i].add(j);nb[j].add(i);edge[tuple(sorted((i,j)))]+=1
pin.update(i for e,n in edge.items() if n==1 for i in e)
ids={i for i,q in enumerate(y) if band(q) and i not in pin and len(nb[i])>=4 and all(r==1 for _,r in inc[i])}
targets={}
for i in ids:
 loc,n,j,d=tree.find_nearest(y[i])
 if loc is not None and d<.003:
  # Skip nearest points on different anatomical sides or source features.
  if y[i].x*loc.x>0 and loc.y<.01:targets[i]=loc
def quality(points):
 turns=[];thin=0
 for i in ids:
  vec=[(points[j]-points[i]).normalized() for j in nb[i]]
  up=[v for v in vec if v.z>.52 and abs(v.x)<.64]
  down=[v for v in vec if v.z<-.52 and abs(v.x)<.64]
  if up and down:turns.append(min(math.degrees(u.angle(-v)) for u in up for v in down))
 for t in mesh:
  if not all(band(points[i]) for i in t):continue
  a,b,c=(points[i] for i in t)
  q=2*math.sqrt(3)*(b-a).cross(c-a).length/((b-a).length_squared+(c-b).length_squared+(a-c).length_squared)
  thin+=q<.32
 vals=sorted(turns)
 return len(vals),vals[round(.9*(len(vals)-1))],thin
def valid(points):
 for t in mesh:
  if not any(i in targets for i in t):continue
  a,b,c=(y[i] for i in t)
  old=(b-a).cross(c-a)
  a,b,c=(points[i] for i in t)
  new=(b-a).cross(c-a)
  if new.dot(old)<.25*old.length_squared:return False
 return True
print("coarse uncorrected",quality(y),"projectable",len(targets),flush=True)
for horizontal,vertical in ((.60,.24),(.64,.3),(.54,.30)):
 z=list(y)
 for i,loc in targets.items():z[i]=loc
 for _ in range(15):
  v=list(z)
  for i in targets:
   tang={j:(z[j]-z[i]).normalized() for j in nb[i]}
   aims=[]
   for axis,w in ((0,horizontal),(2,vertical)):
    pairs=[(x,q) for x,u in tang.items() if u[axis]>.53
           for q,t in tang.items() if t[axis]<-.53]
    if not pairs:continue
    l,r=max(pairs,key=lambda t:-tang[t[0]].dot(tang[t[1]]))
    l0,l1=(z[l]-z[i]).length,(z[r]-z[i]).length
    c=z[l].lerp(z[r],l0/(l0+l1))
    aims.append((c-z[i])*w)
   q=z[i]+sum(aims,Vector())
   q=q.lerp(targets[i],.065)
   cand,n,index,d=tree.find_nearest(q)
   if (cand-targets[i]).length>=.002:continue
   def tri_quality(t,new):
    a,b,c=(new if j==i else z[j] for j in t)
    n=(b-a).cross(c-a)
    return n,2*math.sqrt(3)*n.length/max(1e-16,(b-a).length_squared+(c-b).length_squared+(a-c).length_squared)
   valid_move=True
   for t,r in inc[i]:
    n,q=tri_quality(t,z[i]);m,s=tri_quality(t,cand)
    if m.dot(n)<.40*n.length_squared or s<min(.335,.99*q):
     valid_move=False;break
   if valid_move:
    z[i]=cand
    v[i]=cand
  z=v
 print("BIDIRECTIONAL",horizontal,vertical,quality(z),"oriented",valid(z),flush=True)
 Path(p.replace(".json",f"-{horizontal}-{vertical}.json")).write_text(json.dumps(([list(k) for k in z],gs)))
