import bpy,math,sys,json
from pathlib import Path
from mathutils import Vector
from mathutils.bvhtree import BVHTree
blend,out=sys.argv[sys.argv.index("--")+1:]
bpy.ops.wm.open_mainfile(filepath=blend,load_ui=False,use_scripts=False)
o=bpy.data.objects["Face shell editable half"]
m=o.data;pts=[v.co.copy() for v in m.vertices]
# Five complete rows of existing polygons earlier than the eye ring.
# The extractor walks by actual editable-quad shared edges, from measured corner row.
def next_face(edge,face):
 aa,bb=edge
 return next((q for q in m.polygons if q.index!=face and len(q.vertices)==4
             and any({a,b}=={aa,bb} for a,b in zip(q.vertices,tuple(q.vertices[1:])+tuple(q.vertices[:1])))),None)
# Known editable face corners on the exact tested revision; no fixed indices
# are intended for the generator. Follow structural parametric cage keys there.
lo=[(37,38,51,50),(38,39,52,51),(39,40,53,52),(40,41,54,53)]
fmap={tuple(q.vertices):q.index for q in m.polygons}
rows=[[a for a,b,c,d in lo]+[lo[-1][1]]]
qrows=[];ok=True
for j in range(4):
 qrows.append(lo)
 rows.append([d for a,b,c,d in lo]+[lo[-1][2]])
 if j==3:break
 upper=[]
 for a,b,c,d in lo:
  f=next_face((c,d),fmap[(a,b,c,d)])
  if f is None:
   ok=False;break
  v=list(f.vertices);k=v.index(d)
  v=v[k:]+v[:k]
  if v[1]!=c:
   ok=False;break
  vv=tuple(v)
  fmap[vv]=f.index;upper.append(vv)
 if not ok:break
 lo=upper
assert ok, rows
F=[t for r in qrows for t in r]
tree=BVHTree.FromPolygons(pts,F)
n=len(rows)-1;k=len(rows[0])-1
corners=[pts[rows[0][0]],pts[rows[0][-1]],pts[rows[-1][0]],pts[rows[-1][-1]]]
def sample(ids):
 v=[pts[i] for i in ids];ss=[0.]
 for a,b in zip(v,v[1:]):ss.append(ss[-1]+(b-a).length)
 def s(t):
  q=t*ss[-1]
  j=next((i for i in range(len(v)-1) if q<=ss[i+1]),len(v)-2)
  r=(q-ss[j])/(ss[j+1]-ss[j])
  return v[j].lerp(v[j+1],r)
 return s
b,t,l,r=map(sample,(rows[0],rows[-1],[line[0] for line in rows],[line[-1] for line in rows]))
def evaluate(u,v):
 p0,p1,p2,p3=corners
 c=p0.lerp(p1,u).lerp(p2.lerp(p3,u),v)
 p=b(u).lerp(t(u),v)+l(v).lerp(r(v),u)-c
 near,normal,index,delta=tree.find_nearest(p)
 if near is None or delta>.003:raise ValueError("unbound Coons point")
 return near
def measure(p,rails):
 turns=[]
 for rail in rails:
  for u,v,w in zip(rail,rail[1:],rail[2:]):
   turns.append(math.degrees((p[v]-p[u]).angle(p[w]-p[v])))
 return [round(x,3) for x in (sum(turns)/len(turns),sorted(turns)[round(.9*(len(turns)-1))],max(turns))]
vertical=list(zip(*rows))
print('PATCH',rows, 'before horizontal/vertical',measure(pts,rows),measure(pts,vertical),flush=True)
for mix in (.25,.50,.75,1.0):
 P=list(pts)
 for j in range(1,n):
  for i in range(1,k):
   v=rows[j][i]
   target=sample(rows[j])(i/k).lerp(sample(vertical[i])(j/n),.5)
   delta=target-pts[v]
   if delta.length>.0025:delta=delta.normalized()*.0025
   q=pts[v]+delta*mix
   P[v]=tree.find_nearest(q)[0]
 def area(t,x):
  a,b,c,d=(x[i] for i in t)
  return (b-a).cross(d-a)+(d-c).cross(b-c)
 print('GUIDE_CAGE',mix,measure(P,rows),measure(P,vertical),'max moved mm',max((v-w).length*1000 for v,w in zip(P,pts)),'normal gate',min(area(t,P).dot(area(t,pts))/area(t,pts).length_squared for t in F))
Path(out).write_text(json.dumps(([list(v) for v in pts],rows,F,[list(v) for v in P])))
