"""Opt-in cheek transition tied to the accepted editable-generation chart."""

def rechart_fold_transition(m, *, apply=False):
    import math
    from mathutils.bvhtree import BVHTree
    base=[v.co.copy() for v in m.vertices]
    # Known editable cage from bac207d. Follow the actual next ring, whose
    # indices are not an arithmetic continuation; keep the outer boundary pinned.
    old_grid=[tuple(range(35+13*j,42+13*j)) for j in range(5)]
    grid=[row[:-1] for row in old_grid]+[tuple(range(274,280)),tuple(range(246,252)),tuple(range(218,224))]
    vertical=list(zip(*grid));horizontal=grid
    old_vertical=list(zip(*old_grid))
    exists={frozenset(f.vertices) for f in m.polygons}
    quads=[(a,b,d,c) for arow,brow in zip(grid,grid[1:]) for (a,b),(c,d) in zip(zip(arow,arow[1:]),zip(brow,brow[1:]))]
    assert all(frozenset(f) in exists for f in quads), "Baseline quad chart changed"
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
     return len(a),round(a[round((len(a)-1)*.9)],2),round(a[-1],2),paths[max(vals)[1]][max(vals)[2]]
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

    # This experiment remaps sample positions on the existing surface instead of
    # averaging coordinates, holding the documented crease and patch boundary fixed.
    def turn(a,b,c):
     return math.degrees((b-a).angle(c-b))

    # Vertical continuation must follow the generated feature when marked.
    # 79->92->279 would mix a crease edge and an unmarked cross-edge.
    marked={frozenset(e.vertices) for e in m.edges if fold and fold.data[e.index].value>1e-6}
    def blend_paths(paths):
     for path in paths:
      for a,b,c in zip(path,path[1:],path[2:]):
       if (frozenset((a,b)) in marked) != (frozenset((b,c)) in marked):
        continue
       yield a,b,c

    across=tuple(blend_paths(horizontal))
    along=tuple(blend_paths(vertical))
    cells_by_point={i:[] for i in free}
    for cell,normal in initial:
     for i in set(cell)&free.keys():
      cells_by_point[i].append((cell,normal,triangle_aspect(base,cell,normal)))

    def same_feature_segments(paths):
     for path in paths:
      start=0
      marks=[frozenset((a,b)) in marked for a,b in zip(path,path[1:])]
      for i in range(1,len(marks)):
       if marks[i]!=marks[i-1]:
        if i-start>=2:yield path[start:i+1]
        start=i
      if len(path)-start>=3:yield path[start:]
    semantic_rails=tuple(tuple(same_feature_segments(paths)) for paths in (horizontal,vertical))
    def chord_stats(points):
     return [rails(points,paths,span) for span in (.004,.008)
             for paths in (*semantic_rails,old_grid,old_vertical)]

    def scored(points, triples):
     return [turn(*(points[i] for i in triple)) for triple in triples]
    def metrics(points, triples):
     angles=sorted(scored(points,triples))
     return [round(angles[round(.9*(len(angles)-1))],2),round(angles[-1],2)]
    def accept_cell(points,cell,normal,shape):
     n=triangle_normal(points,cell)
     return n.dot(normal) >= .9*normal.length_squared and triangle_aspect(points,cell,n)>=.88*shape
    def safe_point(points,i,loc):
     for neighbor in adjacency[i]:
      if (loc-points[neighbor]).length < .001:
       return False
     return all(accept_cell(points,cell,n,q) for cell,n,q in cells_by_point[i])
    adjacency={i:[] for i in free}
    for e in m.edges:
     a,b=e.vertices
     if a in adjacency:adjacency[a].append(b)
     if b in adjacency:adjacency[b].append(a)
    target=(90,91,92)
    assert target in across and (79,92,279) not in along and frozenset((79,92)) in marked

    def optimize(cap):
     points=list(base)
     for step in (.0004,.0002,.0001,.00005):
      for _ in range(10):
       changed=False
       for i,(j,k) in free.items():
        h=(base[grid[j][k+1]]-base[grid[j][k-1]]).normalized()
        v=(base[grid[j+1][k]]-base[grid[j-1][k]]).normalized()
        related_h=[t for t in across if i in t]
        related_v=[t for t in along if i in t]
        def objective():
         ah,av=scored(points,related_h),scored(points,related_v)
         def energy(angles):return sum(a*a+0.001*a**4 for a in angles)
         return energy(ah)+energy(av) + 2.0e8*(points[i]-base[i]).length_squared
        old=points[i];best=old;score=objective()
        for axis in (h,-h,v,-v,(h+v).normalized(),(-h-v).normalized(),(h-v).normalized(),(v-h).normalized()):
         loc,_,_,_=tree.find_nearest(old+axis*step)
         if loc is None or (loc-base[i]).length > cap:continue
         points[i]=loc
         nz=objective()
         if nz<score-1e-7 and safe_point(points,i,loc):
          score=nz;best=loc
        points[i]=best
        changed|=(best-old).length>1e-9
       if not changed:break
     return points

    # The projected triangle area over a linear shape key is quadratic. Check the
    # exact interior minimum as well as both endpoints; a two-pose test can miss a flip.
    delta=m.attributes["MouthOpenDelta"]
    motion=[item.vector.copy() for item in delta.data]
    def area_floor(points,t,normal):
     a,b,c=t
     u,v=points[b]-points[a],points[c]-points[a]
     du,dv=motion[b]-motion[a],motion[c]-motion[a]
     def projected(n):return n.dot(normal)/normal.length_squared
     q0=projected(u.cross(v))
     q1=projected(du.cross(v)+u.cross(dv))
     q2=projected(du.cross(dv))
     vertex=-q1/(2*q2) if q2>0 else -1
     return min(q0,q0+q1+q2,q0+(q1+q2*vertex)*vertex if 0<vertex<1 else q0)
    touched=[(t,n) for t,n in initial if any(i in free for i in t)]
    base_floor=min(area_floor(base,t,n) for t,n in touched)

    points=optimize(.00075)
    before,after=chord_stats(base),chord_stats(points)
    mouth_floor=min(area_floor(points,t,n) for t,n in touched)
    assert all(a[0]==b[0] and b[1]<=a[1] and b[2]<=a[2] for a,b in zip(before,after))
    assert min(quality(points))>=.90 and mouth_floor>=base_floor
    active=sum(motion[i].length>1e-8 for i in free)
    assert active>0, "Fixture has no real MouthOpen motion in the moving vertices"
    if apply:
        for i in free:
            m.vertices[i].co=points[i]
        m.update()
    return dict(before=before,after=after,triangle_ratios=quality(points),mouth_floor_before=base_floor,
                mouth_floor_after=mouth_floor,active_motion=active,applied=apply,
                max_move_mm=max((points[i]-base[i]).length for i in free)*1000,
                audit=neighbors)


if __name__=="__main__":
    import bpy
    import json
    import sys
    from pathlib import Path
    blend,out=sys.argv[sys.argv.index("--")+1:]
    bpy.ops.wm.open_mainfile(filepath=blend,load_ui=False,use_scripts=False)
    m=bpy.data.objects["Face shell editable half"].data
    Path(out).write_text(json.dumps(rechart_fold_transition(m),indent=2),encoding="utf-8")
