"""Expand one row to test the former transverse peak without editing the input mesh."""
import bpy,sys,json,math
from pathlib import Path
from mathutils import Vector
from mathutils.bvhtree import BVHTree
blend,out=sys.argv[sys.argv.index("--")+1:]
bpy.ops.wm.open_mainfile(filepath=blend,load_ui=False,use_scripts=False)
m=bpy.data.objects["Face shell editable half"].data
base=[v.co.copy() for v in m.vertices]
# Known editable cage from bac207d. Follow the actual next ring, whose
# indices are not an arithmetic continuation; keep the outer boundary pinned.
old_grid=[tuple(range(35+13*j,42+13*j)) for j in range(5)]
grid=[row[:-1] for row in old_grid]+[tuple(range(274,280))]
vertical=list(zip(*grid));horizontal=grid
old_vertical=list(zip(*old_grid))
exists={frozenset(f.vertices) for f in m.polygons}
quads=[(a,b,d,c) for arow,brow in zip(grid,grid[1:]) for (a,b),(c,d) in zip(zip(arow,arow[1:]),zip(brow,brow[1:]))]
assert all(frozenset(f) in exists for f in quads)
tree=BVHTree.FromPolygons(base,quads)
peak=grid[4][4]
incident_faces=[list(f.vertices) for f in m.polygons if peak in f.vertices]
incident_edges=[e for e in m.edges if peak in e.vertices]
fold=m.attributes.get("crease_edge")
edge_uses={tuple(sorted(e.vertices)):sum(tuple(sorted(e.vertices)) in f.edge_keys for f in m.polygons) for e in incident_edges}
def distinct_uv(layer):
 return {tuple(round(x,6) for x in layer.data[loop].uv)
         for f in m.polygons for loop in f.loop_indices if m.loops[loop].vertex_index==peak}
neighbors=dict(vertex=peak, faces=incident_faces, edges=[
 dict(other=next(i for i in e.vertices if i!=peak), uses=edge_uses[tuple(sorted(e.vertices))],
      seam=e.use_seam,sharp=e.use_edge_sharp,crease=fold.data[e.index].value if fold else 0)
 for e in incident_edges], uv_island_count={layer.name:len(distinct_uv(layer)) for layer in m.uv_layers})
print('PEAK',neighbors,flush=True)
terminal=grid[5][4]
print("NEXT_STATION",terminal,[(list(e.vertices),e.use_seam,e.use_edge_sharp,fold.data[e.index].value if fold else 0) for e in m.edges if terminal in e.vertices], [list(f.vertices) for f in m.polygons if terminal in f.vertices],flush=True)
pins={i for e in m.edges if e.use_seam or e.use_edge_sharp for i in e.vertices}
crease=m.attributes.get("crease_edge")
if crease:pins.update(i for e in m.edges if crease.data[e.index].value>1e-6 for i in e.vertices)
free={grid[j][i]:(j,i) for j in range(1,len(grid)-1) for i in range(1,len(grid[0])-1) if grid[j][i] not in pins}
assert peak in free and max(neighbors["uv_island_count"].values(),default=1)<=1 and all(e["uses"]==2 for e in neighbors["edges"]), "Former peak is not ordinary interior"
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
def triangle_normal(points,t):
 a,b,c=(points[i] for i in t)
 return (b-a).cross(c-a)
def triangle_aspect(points,t,normal):
 a,b,c=(points[i] for i in t)
 return normal.length/sum((v-u).length_squared for u,v in ((a,b),(b,c),(c,a)))
triangles=[t for a,b,c,d in quads for t in ((a,b,d),(b,c,d),(c,d,a),(d,a,b))]
# Every affected cell is covered; test each diagonal independently and reject
# collapse or severe distortion, instead of summing opposite signed normals.
initial=[(t,triangle_normal(base,t)) for t in triangles]
assert min(n.length_squared for t,n in initial)>1e-16
def quality(points):
 def ratios(t,old):
  new=triangle_normal(points,t)
  return (new.dot(old)/old.length_squared,triangle_aspect(points,t,new)/triangle_aspect(base,t,old))
 return tuple(map(min,zip(*(ratios(t,old) for t,old in initial))))
def center(q,a,b):
 d0,d1=(q-a).length,(q-b).length
 return (a*d1+b*d0)/(d0+d1)
stat=lambda p:[rails(p,l,s) for s in (.004,.008) for l in (horizontal,vertical,old_grid,old_vertical)]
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
  ok=min(f)>.85 and all(a[0]==b[0] and b[1]<=a[1] and b[2]<=a[2] for a,b in zip(v0,m)) and all(m[i][2]<v0[i][2] for i in (0,2,4,6))
  print('SHARED_TRANSITION',lateral,cap,m,'triangle_ratios',f,'pass',ok,flush=True)
  rows.append(dict(lateral=lateral,cap_m=cap,stats=m,cell_ratios=f,neutral_pass=ok))
Path(out).write_text(json.dumps(dict(peak=neighbors,baseline=v0,free=len(free),cases=rows),indent=2))
