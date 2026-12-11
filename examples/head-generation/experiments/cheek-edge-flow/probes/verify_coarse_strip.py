import bpy,sys,json,math
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree
from collections import Counter,defaultdict
from pathlib import Path
args=sys.argv[sys.argv.index("--")+1:]
def report(p):
 return json.loads(Path(p).with_name('generation_report.json').read_text())
def read(p):
 bpy.ops.wm.open_mainfile(filepath=p,load_ui=False,use_scripts=False)
 m=bpy.data.objects["Face"].data
 x=[v.co.copy() for v in m.vertices]
 r=m.attributes["NormalRegion"]
 f=[(tuple(t.vertices),r.data[t.index].value,t.material_index) for t in m.polygons]
 e=Counter(tuple(sorted((i,j))) for t,_,_ in f for i,j in zip(t,t[1:]+t[:1]))
 k=m.shape_keys.key_blocks
 delta={q.name:[v.co-x[i] for i,v in enumerate(q.data)] for q in list(k)[1:]}
 uv=m.uv_layers["UV2"]
 clamp=lambda f:max(0,min(1,f))
 err=max(max(abs(a-b) for a,b in zip(uv.data[l.index].uv,(clamp(.5+x[l.vertex_index].x/.235),clamp((x[l.vertex_index].z+.021-1.5)/.31)))) for l in m.loops)
 cr=m.attributes["crease_edge"]
 marked={tuple(sorted(tuple(round(y,6) for y in x[i]) for i in edge.vertices)):round(cr.data[edge.index].value,5)
         for edge in m.edges if cr.data[edge.index].value>0}
 return x,f,e,delta,err,marked
a,b=map(read,args)
ra,rb=map(report,args)
def norm(q):
 return math.sqrt(sum(t*t for t in q))
def scope(p):
 return 1.545<p.z<1.611 and .023<abs(p.x)<.090 and p.y<.02
def quality(x,t):
 p,q,r=(x[i] for i in t)
 n=(q-p).cross(r-p)
 return 2*math.sqrt(3)*n.length/max(1e-16,(q-p).length_squared+(r-q).length_squared+(p-r).length_squared)
def samples(x,faces):
 for t in faces:
  a,b,c=(x[i] for i in t)
  for u,v in ((0,0),(1,0),(0,1),(.5,0),(.5,.5),(0,.5),(1/3,1/3)):
   yield a+(b-a)*u+(c-a)*v
def quant(x,q):
 x=sorted(x)
 return x[round(q*(len(x)-1))]
def nearby(src,dst,key):
 x,f,_,de,_,_=src
 y,g,_,df,_,_=dst
 if key:
  x=[u+d for u,d in zip(x,de[key])];y=[u+d for u,d in zip(y,df[key])]
 groups=[[t for t,r,_ in group if r in (1,2)] for group in (f,g)]
 tree=BVHTree.FromPolygons(y,groups[1],all_triangles=True)
 left=[];right=[]
 for p in samples(x,groups[0]):
  t=tree.find_nearest(p)
  (left if scope(p) else right).append(t[3]*1000)
 return tuple(round(v,3) for v in (quant(left,.95),max(left),quant(right,.95),max(right)))
def flow(x,f):
 d=defaultdict(set)
 fs=[t for t,r,_ in f if r==1 and scope(sum((x[i] for i in t),Vector())/3)]
 for t in fs:
  for i,j in zip(t,t[1:]+t[:1]):d[i].add(j);d[j].add(i)
 qs=[quality(x,t) for t in fs]
 length=[(x[i]-x[j]).length*1000 for i,nb in d.items() for j in nb if i<j]
 turn=[]
 for i,ns in d.items():
  if len(ns)<4:continue
  tang=[(x[j]-x[i]).normalized() for j in ns]
  # Seek continuation along an ascending cheek rail, not arbitrary diagonals.
  up=[v for v in tang if v.z>.52 and abs(v.x)<.64]
  down=[v for v in tang if v.z<-.52 and abs(v.x)<.64]
  if up and down:turn.append(min(math.degrees(u.angle(-v)) for u in up for v in down))
 return dict(faces=len(fs),thin=sum(q<.32 for q in qs),edge_mm=[round(quant(length,k),2) for k in (.1,.5,.9)],rails=len(turn),rail_turn_p90=round(quant(turn,.90),2))
def inverted(x,f,d):
 count=0;floor=1.0
 for t,r,_ in f:
  if r!=1 or not scope(sum((x[i] for i in t),Vector())/3):continue
  a,b,c=t
  u,v=x[b]-x[a],x[c]-x[a];du,dv=d[b]-d[a],d[c]-d[a]
  n=u.cross(v);aa=du.cross(dv).dot(n);bb=(du.cross(v)+u.cross(dv)).dot(n);cc=n.length_squared
  if cc<1e-22:count+=1;continue
  ts=[0,1]
  if aa>0 and 0<(-bb/(2*aa))<1:ts.append(-bb/(2*aa))
  low=min((aa*z*z+bb*z+cc)/cc for z in ts);floor=min(floor,low);count+=low<=0
 return count,floor
for name,s in [('baseline',a),('candidate',b)]:
 x,f,e,de,uv,cr=s
 print(name,'verts',len(x),'faces',len(f),'open edges',sum(i==1 for i in e.values()),'nonmanifold',sum(i>2 for i in e.values()),'UV2',uv,'creases',len(cr),flow(x,f),flush=True)
mouth=next(k for k in b[3] if 'mouth' in k.lower())
print("drift scope p95/max, outside p95/max",nearby(a,b,None),nearby(b,a,None))
print("mouth pose drift",nearby(a,b,mouth),nearby(b,a,mouth))
print("continuous pose turns",inverted(a[0],a[1],a[3][mouth]),inverted(b[0],b[1],b[3][mouth]))
print("native ear seams",ra["ear_shared_seams"]==rb["ear_shared_seams"],"crease count/coord overlap",len(a[5]),len(b[5]),len(set(a[5])&set(b[5])),"morph keys",list(b[3]),flush=True)
