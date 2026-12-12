"""Compare exact protected runtime surfaces and real mixed-pose triangle floors."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys
import bpy

sys.path.insert(0,str(Path(__file__).resolve().parent))
from verify_locked_cheek_mixed_poses import audit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from authored_jaw_band import _rim_metrics


def lower_rim(mesh, regions):
    edges=Counter(e for f,r in zip(mesh.polygons,regions) if r in (1,2) for e in f.edge_keys)
    graph=defaultdict(set)
    for (a,b),n in edges.items():
        if n==1:graph[a].add(b);graph[b].add(a)
    points=[v.co.copy() for v in mesh.vertices]
    low=min(points[i].z for i in graph)
    seed=max((i for i in graph if abs(points[i].x)<.00015 and points[i].z<low+.031),
             key=lambda i:points[i].y)
    output={}
    for side in (-1,1):
        nexts=[i for i in graph[seed] if side*points[i].x>.00015]
        if len(nexts)!=1:raise ValueError("Ambiguous chin rim")
        path=[seed,nexts[0]]
        while side*points[path[-1]].x<.064:
            nexts=graph[path[-1]]-{path[-2]}
            if len(nexts)!=1:raise ValueError("Ambiguous active jaw rail")
            nxt=nexts.pop()
            if nxt in path:raise ValueError("Jaw rail returned before target")
            path.append(nxt)
        trace=[points[i] for i in path]
        a,b=trace[-2:]
        trace[-1]=a.lerp(b,(side*.064-a.x)/(b.x-a.x))
        output[side]={"start":list(trace[0]),**_rim_metrics(trace)}
    return output

def runtime_signature(directory):
    bpy.ops.wm.open_mainfile(filepath=str(directory/"aster_head_runtime_morph.blend"),
                             load_ui=False,use_scripts=False)
    m=bpy.data.objects["Face"].data
    regs=[a.value for a in m.attributes["NormalRegion"].data]
    keys=list(m.shape_keys.key_blocks)[1:]
    edge=Counter()
    watch=Counter()
    uv_names=list(m.uv_layers.keys())
    for f,region in zip(m.polygons,regs):
        edge.update(f.edge_keys)
        # Exact eye/lip and ear geometry and deformation increments, not only
        # nearest coordinate or face count. Also protect adjacent skin.
        ids=tuple(f.vertices)
        if region in (1,2) and all(m.vertices[i].co.z<1.567 for i in ids):
            continue
        corners=tuple((tuple(m.vertices[i].co),
                       tuple(tuple(m.uv_layers[k].data[l].uv) for k in uv_names),
                       tuple(tuple(key.data[i].co-m.vertices[i].co) for key in keys))
                      for i,l in zip(ids,f.loop_indices))
        oriented=min(corners[j:]+corners[:j] for j in range(len(corners)))
        watch[region,oriented]+=1
    return dict(vertices=len(m.vertices),faces=len(m.polygons),
                perimeter_edges=sum(v==1 for v in edge.values()),nonmanifold=sum(v>2 for v in edge.values()),
                uv_names=uv_names, keys=[k.name for k in keys], lower_rim=lower_rim(m,regs)),watch


def main():
    before,after=map(Path,sys.argv[sys.argv.index("--")+1:])
    a,old=runtime_signature(before)
    b,new=runtime_signature(after)
    old_pose=audit(after,before)
    new_pose=audit(before,after)
    n0=sum((old-new).values())
    n1=sum((new-old).values())
    region_counts=Counter()
    for (r,_),n in (old-new).items():region_counts[r]+=n
    result=dict(before=a,after=b,protected_baseline_faces=sum(old.values()),
                missing_protected=n0,added_protected=n1,missing_by_region=dict(region_counts),
                pose_changed_before=old_pose,pose_changed_after=new_pose)
    print("AUTHORED_JAW_BAND_RUNTIME",json.dumps(result,sort_keys=True),flush=True)


if __name__=="__main__":
    main()
