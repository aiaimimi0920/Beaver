"""Isolated neutral jaw strip geometry evaluation; no project files written."""
import bpy,sys,json,math
from pathlib import Path
from collections import Counter,defaultdict
from mathutils import Vector
from mathutils.bvhtree import BVHTree

blend,batch,out=sys.argv[sys.argv.index("--")+1:]
bpy.ops.wm.open_mainfile(filepath=blend,load_ui=False,use_scripts=False)
data=bpy.data.objects["Face"].data
faces,candidates=json.loads(Path(batch).read_text())
report,coords=candidates["0.115-0.0165-0.334-2"]
points=list(map(Vector,coords))
cre=data.attributes.get("crease_edge")
pins={i for e in data.edges if e.use_seam or e.use_edge_sharp or (cre and cre.data[e.index].value>0) for i in e.vertices}
uses=defaultdict(list); nb=defaultdict(set); counts=Counter()
for j,(f,r) in enumerate(faces):
 for v in f: uses[v].append(j)
 for x,y in zip(f,f[1:]+f[:1]):
  nb[x].add(y);nb[y].add(x);counts[tuple(sorted((x,y)))]+=1
rim=defaultdict(set)
for (x,y),n in counts.items():
 if n==1:rim[x].add(y);rim[y].add(x)
seed=max((i for i in rim if abs(points[i].x)<1e-7 and points[i].z<1.548),key=lambda i:points[i].y)
order=[seed];prev,cur=seed,min(rim[seed])
while cur!=seed:
 order.append(cur);prev,cur=cur,next(iter(rim[cur]-{prev}))

def variants(c):
 if len(c)==2:return [()]
 if len(c)<3:return []
 return [a+b+((c[0],c[k],c[-1]),) for k in range(1,len(c)-1)
         for a in variants(c[:k+1]) for b in variants(c[k:])]
def shape(t):
 a,b,c=(points[i] for i in t)
 n=(b-a).cross(c-a)
 q=2*math.sqrt(3)*n.length/max(1e-16,(b-a).length_squared+(c-b).length_squared+(a-c).length_squared)
 return n,q
def samples(tris):
 for t in tris:
  a,b,c=(points[i] for i in t)
  for u in range(9):
   for v in range(9-u):
    yield a+(b-a)*(u/8)+(c-a)*(v/8)
def drift(a,b):
 def one(a,b):
  tree=BVHTree.FromPolygons(points,b,all_triangles=True)
  return max(tree.find_nearest(x)[3] for x in samples(a))
 return max(one(a,b),one(b,a))
trials=[]; rejected=Counter()
for k,v in enumerate(order):
 if not .005 < abs(points[v].x)<.061 or not points[v].z<1.59:continue
 if v in pins or len(rim[v])!=2:
  rejected["protected"]+=1;continue
 idx=uses[v];old=[tuple(faces[j][0]) for j in idx]
 if len(old)<2 or len(old)>6 or any(len(t)!=3 or faces[j][1]!=faces[idx[0]][1] for j,t in zip(idx,old)):
  rejected["region"]+=1;continue
 succ={}
 for t in old:
  n=t.index(v);a,b=t[(n+1)%3],t[(n+2)%3]
  succ[a]=b
 starts=set(succ)-set(succ.values())
 if len(starts)!=1:continue
 ring=[starts.pop()]
 while ring[-1] in succ and len(ring)<=len(old):ring.append(succ[ring[-1]])
 if len(ring)!=len(old)+1:continue
 base=[shape(t) for t in old];axis=sum((n for n,q in base),Vector())
 for new in variants(ring):
  score=[shape(t) for t in new]
  if min(q for _,q in score)<max(.30,min(q for _,q in base)*.94) or any(n.dot(axis)<=0 for n,q in score):
   rejected["shape"]+=1;continue
  if any((a in nb[b]) and tuple(sorted((a,b))) not in {tuple(sorted(e)) for e in zip(ring,ring[1:])} for t in new for a,b in zip(t,t[1:]+t[:1])):
   rejected["existing_edge"]+=1;continue
  dist=drift(old,new)
  if dist>.00065:
   rejected["drift"]+=1;continue
  # Do not create a sharp hinge on the surviving rail or excessively long segment.
  a,b=order[k-1],order[(k+1)%len(order)]
  if (points[b]-points[a]).length>.013 or max((points[a]-points[order[k-2]]).angle(points[b]-points[a]),(points[b]-points[a]).angle(points[order[(k+2)%len(order)]]-points[b]))>math.radians(15):
   rejected["rail_turn"]+=1;continue
  trials.append((v,idx,tuple(ring),new,round(dist*1000,3),min(q for _,q in score),min(q for _,q in base)))
print("TRIALS",[(v,round(points[v].x*1000,2),e,round(q,2),round(oq,2)) for v,idx,ring,n,e,q,oq in trials],dict(rejected),flush=True)
lost=set();replacement=[];used=set();drops=[]
for v,ids,ring,n,e,q,oq in sorted(trials,key=lambda row:(row[4],-row[5])):
 if ({v}|set(ring))&used:continue
 lost.update(ids);used.update(ring);used.add(v);drops.append((v,e,q,oq))
 replacement.extend((list(t),faces[ids[0]][1]) for t in n)
final=[f for j,f in enumerate(faces) if j not in lost]+replacement
Path(out).write_text(json.dumps((coords,final)))
print("STRIP",len(order),len(drops),drops,"faces",len(faces),len(final),flush=True)
