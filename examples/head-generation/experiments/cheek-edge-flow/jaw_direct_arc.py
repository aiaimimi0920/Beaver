"""Direct arc-scale optimization, separate from the curvature-proxy probe."""
import numpy as np
from mathutils import Vector

NEUTRAL_LIMIT_MM = .60
INNER_LIMIT_MM = 20.


def turns(u, v):
    den = np.linalg.norm(u, axis=-1) * np.linalg.norm(v, axis=-1)
    return np.degrees(np.arccos(np.clip(np.sum(u*v, axis=-1) / np.maximum(den, 1e-12), -1, 1)))


def angle_stats(points):
    delta = np.diff(points, axis=0)
    lengths = np.linalg.norm(delta, axis=-1)
    arc = np.concatenate(([0.], np.cumsum(lengths)))
    vertex = turns(delta[:-1], delta[1:])
    count = round(arc[-1]/2)
    u = arc[-1]*np.arange(1,count)/count
    def sample(x):
        return np.stack([np.interp(x,arc,points[:,j]) for j in range(3)],axis=-1)
    eq = []
    for span in (4.,8.):
        x = u[(span < u) & (u < arc[-1]-span)]
        p = sample(x)
        eq.extend(turns(p-sample(x-span),sample(x+span)-p))
    return np.asarray(eq), vertex, lengths


def solve_direct_arc(points, ids, movable, side):
    base = np.array([tuple(points[i]*1000.) for i in ids])
    # Clip the audit rail to the same fixed X stop as the baseline verifier.
    if abs(base[-1,0])>64:
        a,b = base[-2:].copy()
        base[-1] = a + (b-a)*((64*side-a[0])/(b[0]-a[0]))
    free = [k for k,i in enumerate(ids) if i in movable and abs(base[k,0])<=INNER_LIMIT_MM]
    if len(free) < 3 or 0 in free or len(ids)-2 in free:
        raise ValueError("Incomplete fixed-chin or exterior tangent")
    old_eq, old_vertex, old_lengths = angle_stats(base)
    before = old_eq.max()
    current=base.copy()
    def cost(p):
        eq, raw, lengths = angle_stats(p)
        d = np.linalg.norm(p-base,axis=-1)
        if (d.max()>NEUTRAL_LIMIT_MM+1e-8 or np.any(raw>old_vertex+1.) or
                np.any(lengths<old_lengths*.93)):
            return float("inf")
        return eq.max() + .10*np.quantile(eq,.9) + .10*np.mean(d*d)
    # One deterministic bounded solve on a single objective; no model/setting sweep.
    for scale in (.16,.08,.04,.02,.01):
        for _ in range(12):
            score = cost(current)
            best = None
            for i in free:
                for axis in (1,2):
                    for direction in (-1,1):
                        p=current.copy()
                        p[i,axis]+=direction*scale
                        value=cost(p)
                        if value+1e-8 < score:
                            score,best=value,p
            if best is None:
                break
            current=best
    eq,raw,_=angle_stats(current)
    print("ARC_SOLVE", side, "stations",len(free), "exact_span_peak",before,eq.max(),
          "single_corner_peak",old_vertex.max(),raw.max(), flush=True)
    return {ids[i]:Vector(tuple((current[i]-base[i])/1000)) for i in free}
