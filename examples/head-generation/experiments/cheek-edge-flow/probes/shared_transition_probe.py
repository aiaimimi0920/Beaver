"""Probe moving the old interior seam together with its adjoining quad band."""
import bpy,sys,json,math
from pathlib import Path
from mathutils import Vector
from mathutils.bvhtree import BVHTree
blend,out=sys.argv[sys.argv.index("--")+1:]
bpy.ops.wm.open_mainfile(filepath=blend,load_ui=False,use_scripts=False)
m=bpy.data.objects["Face shell editable half"].data
base=[v.co.copy() for v in m.vertices]
# Known editable cage from bac207d. Two real additional columns to the
# left of the old locked edge at index 37 + 13*row. Outer edge stays pinned.
grid=[tuple(range(35+13*j,42+13*j)) for j in range(5)]
vertical=list(zip(*grid));horizontal=grid
exists={frozenset(f.vertices) for f in m.polygons}
quads=[(a,b,d,c) for arow,brow in zip(grid,grid[1:]) for (a,b),(c,d) in zip(zip(arow,arow[1:]),zip(brow,brow[1:]))]
assert all(frozenset(f) in exists for f in quads)
tree=BVHTree.FromPolygons(base,quads)
pins={i for e in m.edges if e.use_seam or e.use_edge_sharp for i in e.vertices}
crease=m.attributes.get("crease_edge")
if crease:pins.update(i for e in m.edges if crease.data[e.index].value>1e-6 for i in e.vertices)
free={grid[j][i]:(j,i) for j in range(1,len(grid)-1) for i in range(1,len(grid[0])-1) if grid[j][i] not in pins}
assert any(i==2 for j,i in free.values()),"Old seam did not enter free interior"
def rails(points,paths,span):
 def pt(r,s,u):
  j=next((k for k in range(len(r)-1) if u<=s[k+1]),len(r)-2)
  return r[j].lerp(r[j+1],(u-s[j])/(s[j+1]-s[j]))
 vals=[]
 for k,line in enumerate(paths):
  r=[points[i] for i in line];s=[0.]
  for p,q in zip(r,r[1:]):s.append(s[-1]+(q-p).length)
  for j,u in enumerate(s[1:-1],1):
   if u<span or u+span>s[-1]:continue
   a=r[j]-pt(r,s,u-span);b=pt(r,s,u+span)-r[j]
   vals.append((math.degrees(a.angle(b)),k,j))
 a=sorted(v[0] for v in vals)
 return len(a),round(a[round((len(a)-1)*.9)],2),round(a[-1],2),max(vals)[1:]
def quality(points):
 def face(t):
  a,b,c,d=(points[i] for i in t)
  return (b-a).cross(d-a)+(d-c).cross(b-c)
 return min(face(t).dot(orig)/orig.length_squared for t,orig in initial if orig.length_squared>1e-15)
def center(q,a,b):
 d0,d1=(q-a).length,(q-b).length
 return (a*d1+b*d0)/(d0+d1)
initial=[]
for t in quads:
 a,b,c,d=(base[i] for i in t)
 initial.append((t,(b-a).cross(d-a)+(d-c).cross(b-c)))
stat=lambda p:[rails(p,l,s) for s in (.004,.008) for l in (horizontal,vertical)]
v0=stat(base)
print('SHARED_TRANSITION baseline',v0, 'free',len(free),flush=True)
rows=[]
for lateral in (.25,.5,.75):
 for cap in (.00075,.0015,.0025):
  points=list(base)
  for _ in range(8):
   nxt=list(points)
   for v,(j,i) in free.items():
    p=points[v]
    h=center(p,points[grid[j][i-1]],points[grid[j][i+1]])
    z=center(p,points[grid[j-1][i]],points[grid[j+1][i]])
    target=p.lerp(z.lerp(h,lateral),.48)
    delta=target-base[v]
    if delta.length>cap:target=base[v]+delta.normalized()*cap
    loc,_,_,_=tree.find_nearest(target)
    if loc is not None and (loc-base[v]).length<=cap+1e-6:nxt[v]=loc
   points=nxt
  m=stat(points);f=quality(points)
  ok=f>.85 and all(a[0]==b[0] and b[1]<=a[1] and b[2]<=a[2] for a,b in zip(v0,m)) and m!=v0
  print('SHARED_TRANSITION',lateral,cap,m,'quad_area',round(f,3),'pass',ok,flush=True)
  rows.append(dict(lateral=lateral,cap_m=cap,stats=m,area_ratio=f,neutral_pass=ok))
Path(out).write_text(json.dumps(dict(baseline=v0,free=len(free),cases=rows),indent=2))
