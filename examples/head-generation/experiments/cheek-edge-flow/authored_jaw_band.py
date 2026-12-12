"""Experimental source-stage retiming of a connected chin-to-ear support band."""
from collections import Counter, defaultdict
from math import degrees, sqrt
from mathutils import Vector


def _arc(points):
    values=[0.]
    for p,q in zip(points,points[1:]):
        values.append(values[-1]+(q-p).length)
    return values


def _sample(points, arc, x, *, curved=False):
    for j in range(len(arc)-1):
        if x<=arc[j+1]+1e-10:
            break
    a,b=points[j:j+2]
    h=arc[j+1]-arc[j]
    t=max(0.,min(1.,(x-arc[j])/h))
    line=a.lerp(b,t)
    if not curved:return line
    def tangent(k):
        left,right=max(0,k-1),min(len(points)-1,k+1)
        return (points[right]-points[left])/(arc[right]-arc[left])
    delta=(a*(1-3*t*t+2*t*t*t)+b*(3*t*t-2*t*t*t)
           +h*(t-2*t*t+t*t*t)*tangent(j)+h*(t*t*t-t*t)*tangent(j+1))-line
    if delta.length>.00045:delta*=.00045/delta.length
    return line+delta


def _rim_metrics(line):
    arc=_arc(line)
    count=round(arc[-1]/.002)
    turns=[]
    for i in range(1,count):
        u=arc[-1]*i/count
        for distance in (.004,.008):
            if distance<u<arc[-1]-distance:
                p=_sample(line,arc,u)
                turns.append(degrees((p-_sample(line,arc,u-distance)).angle(
                    _sample(line,arc,u+distance)-p)))
    turns.sort()
    return dict(max_edge_mm=1000*max(b-a for a,b in zip(arc,arc[1:])),
                min_edge_mm=1000*min(b-a for a,b in zip(arc,arc[1:])),
                turn_p90=turns[round(.9*(len(turns)-1))],peak=max(turns))


def retime_authored_jaw_band(vertices, faces, start, end):
    """Preserve the generator's graph; redistribute rail and support station positions together."""
    old=[Vector(p) for p in vertices]
    uses=Counter(tuple(sorted((a,b))) for f in faces for a,b in zip(f,f[1:]+f[:1]))
    rim=defaultdict(set)
    links=defaultdict(set)
    at_face=defaultdict(set)
    for (a,b),n in uses.items():
        links[a].add(b);links[b].add(a)
        if n==1:rim[a].add(b);rim[b].add(a)
    for j,f in enumerate(faces):
        for i in f:at_face[i].add(j)
    first=[i for i in rim[start] if old[i].x>1e-8]
    if len(first)!=1:raise ValueError("Missing one-sided chin rail")
    path=[start,first[0]]
    while path[-1]!=end:
        options=rim[path[-1]]-{path[-2]}
        if len(options)!=1:
            raise ValueError("Expected a single exterior rail before the ear root")
        p=options.pop()
        if p in path or old[p].x<=1e-8 or len(path)>=32:
            raise ValueError("Exterior rail did not reach its locked end")
        path.append(p)
    if len(path)<7:raise ValueError("Too few chin/cheek stations")
    points=[old[i] for i in path]
    arc=_arc(points)
    before=_rim_metrics(points)
    gap=max(range(len(path)-1),key=lambda j:arc[j+1]-arc[j])
    # Small neighboring support edges cannot absorb a wide swing by themselves.
    # Extend redistribution from the chin midline to the fixed upper anchor.
    if not 0<gap<len(path)-2 or before["max_edge_mm"]<24:
        raise ValueError("Expected one wide junction bounded by existing stations")
    equal=[j*arc[-1]/(len(path)-1) for j in range(len(path))]
    rim_shift={i:_sample(points,arc,.30*arc[j]+.70*equal[j],curved=True)-old[i]
               for j,i in enumerate(path[1:-1],1)}
    # Two real rings carry the tangential station moves to neighboring faces.
    # Keep every other exterior edge and the center crease physically unchanged.
    rail=set(path)
    near={i for j in rim_shift for i in links[j]}-rail
    wide={i for j in near for i in links[j]}-rail
    # Stay below the ear/lip levels and on the rear-facing portion of the chin.
    support={i for i in near|wide if i not in rim and old[i].x>1e-7
             and old[i].z<old[end].z-.004 and old[i].y>-.066}
    incident={k for i in list(rim_shift)+sorted(support) for k in at_face[i]}
    if len(support)<5:raise ValueError(f"No meaningful neighboring support band ({len(support)})")
    weights={i:[(j,1/max(.002,(old[i]-old[j]).length)) for j in sorted(links[i])]
             for i in support}
    displacement={i:Vector((0.,0.,0.)) for i in support}
    for _ in range(32):
        field=displacement|rim_shift
        displacement={i:sum((field[j]*w for j,w in ns if j in field),Vector((0.,0.,0.)))/
                        sum(w for _,w in ns) for i,ns in weights.items()}
    trend=displacement|rim_shift
    def normal(p,t):
        a,b,c=(p[i] for i in t)
        return (b-a).cross(c-a)
    def quality(p,t,n):
        a,b,c=(p[i] for i in t)
        return n.length/((b-a).length_squared+(c-b).length_squared+(a-c).length_squared)
    tris=[]
    for j in sorted(incident):
        face=faces[j]
        if len(face) not in (3,4):raise ValueError("Unexpected chin support cell")
        for k in range(1 if len(face)==3 else 4):
            t=tuple(face[(k+l)%len(face)] for l in range(3))
            n=normal(old,t)
            if n.length_squared<1e-18:raise ValueError("Degenerate source triangle")
            tris.append((t,n,quality(old,t,n)))
    zero=Vector((0.,0.,0.))
    # Solve the exact interval of admissible displacements for each edge:
    # ||edge + s*delta||^2 <= target^2. Use the smallest feasible delta
    # instead of stepping over the safe interval with arbitrary trial scales.
    low,high=0.,1.
    target=.0008599*before["max_edge_mm"]
    for i,j in zip(path,path[1:]):
        edge=old[j]-old[i]
        delta=trend.get(j,zero)-trend.get(i,zero)
        a=delta.length_squared
        b=2*edge.dot(delta)
        c=edge.length_squared-target*target
        if a<1e-18:
            if c>0:raise ValueError("Pinned edge exceeds the jaw spacing target")
            continue
        disc=b*b-4*a*c
        if disc<0:raise ValueError("No exact jaw spacing interval")
        root=sqrt(disc)
        low=max(low,(-b-root)/(2*a))
        high=min(high,(-b+root)/(2*a))
    if low>high:raise ValueError("Incompatible authored rim spacing intervals")
    scale=low
    new=old.copy()
    for i,d in trend.items():new[i]=old[i]+scale*d
    after=_rim_metrics([new[i] for i in path])
    ratios=[]
    for t,n,q in tris:
        nn=normal(new,t)
        ratios.append((nn.dot(n)/n.length_squared,quality(new,t,nn)/q))
    winding,shape=map(min,zip(*ratios))
    result=dict(before=before,after=after,scale=scale,winding_floor=winding,
                shape_floor=shape,interior_stations=len(support),
                touched_faces=len(incident),rim_stations=len(path))
    if not (winding>=.8 and shape>=.86 and after["max_edge_mm"]<=.86*before["max_edge_mm"]
            and after["turn_p90"]<=before["turn_p90"]+.25 and after["peak"]<=before["peak"]+.25):
        raise ValueError(f"Authored support band rejected: {result}")
    for i in trend:vertices[i]=tuple(new[i])
    return result
