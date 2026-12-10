"""Topology-aware fairing of a welded lower ear without moving its insertion."""
def solve_rim_fairing(points, faces, fold_pairs, edges, free, aim, poses):
    """Fit a smooth lobe turn while limiting strain and existing fold angles."""
    import numpy as np

    def add(target, rows, values):
        np.add.at(target, rows, values)

    def norm3(x):
        return np.sqrt(np.einsum("ij,ij->i", x, x))

    def normal_data(co):
        a, b, c = co[faces].transpose(1, 0, 2)
        u, v = b - a, c - a
        raw = np.cross(u, v)
        lengths = np.maximum(norm3(raw), 1e-10)
        unit = raw / lengths[:, None]
        i, j = fold_pairs.T
        dot = np.clip(np.einsum("ij,ij->i", unit[i], unit[j]), -1 + 1e-11, 1 - 1e-11)
        return u, v, lengths, unit, dot, np.arccos(dot)

    a, b = edges.T
    before = norm3(points[a] - points[b])
    weight = 4.0 / np.maximum(before, .25)
    limits = [normal_data(points + pose)[-1] for pose in poses]
    stiffness = 26.0
    anchor = np.array([.81, 1., .81])

    def energy(p, gradient):
        displacement = p[free] - points[free]
        error = displacement - aim
        dv = p[a] - p[b]
        dl = np.maximum(norm3(dv), 1e-10)
        dl_err = dl - before
        value = np.sum(error**2 * anchor) + np.sum(dl_err**2 * weight)
        grad = np.zeros_like(p)
        if gradient:
            grad[free] = 2 * anchor * error
            g = (2 * weight * dl_err / dl)[:, None] * dv
            add(grad, a, g)
            add(grad, b, -g)
        for base, pose in zip(limits, poses):
            u, v, length, unit, dot, angle = normal_data(p + pose)
            high = np.maximum(angle - np.maximum(base, np.radians(35)), 0)
            medium = np.maximum(angle - np.maximum(base, np.radians(22)), 0)
            penalty = high + .20 * medium
            value += stiffness**2 / len(poses) * np.sum(penalty**2)
            if not gradient:
                continue
            dtheta = 2 * stiffness**2 / len(poses) * penalty * ((high > 0) + .20 * (medium > 0))
            slope = -dtheta / np.sqrt(1 - dot**2)
            i, j = fold_pairs.T
            normal_grad = np.zeros_like(unit)
            add(normal_grad, i, (slope / length[i])[:, None] * (unit[j] - dot[:, None] * unit[i]))
            add(normal_grad, j, (slope / length[j])[:, None] * (unit[i] - dot[:, None] * unit[j]))
            gu = np.cross(v, normal_grad)
            gv = np.cross(normal_grad, u)
            add(grad, faces[:, 0], -gu - gv)
            add(grad, faces[:, 1], gu)
            add(grad, faces[:, 2], gv)
        return value, grad

    # Backtracked nonlinear conjugate gradient; no external solver is required.
    candidate = points.copy()
    direction = previous = None
    step = .01
    bounds = np.array([3.5, 8., 3.5])
    for _ in range(640):
        value, g = energy(candidate, True)
        g = g[free]
        beta = 0. if previous is None else max(0., np.sum(g * (g - previous)) /
                                                max(np.sum(previous**2), 1e-16))
        direction = -g if direction is None else -g + min(beta, 2.) * direction
        if np.sum(g * direction) >= 0:
            direction = -g
        step = min(step * 1.25, .10)
        trial = candidate.copy()
        for _ in range(15):
            trial[free] = points[free] + np.clip(
                candidate[free] + step * direction - points[free], -bounds, bounds)
            if energy(trial, False)[0] < value - 1e-8:
                break
            step *= .5
        else:
            if previous is None:
                break
            direction = previous = None
            step = .001
            continue
        candidate = trial
        previous = g
    return candidate



def smooth_lobe_turn(data, roots, protected, *, upper_bowl=False):
    """Refit only ear-local vertices, including a soft one-ring transition."""
    from collections import defaultdict
    import numpy as np
    from mathutils import Vector
    from mathutils.kdtree import KDTree

    ear = {47, 48, 147, 148, 157, 158}
    points = np.array([tuple(v.co) for v in data.vertices]) * 1000
    shape = np.array([tuple(a.vector) for a in data.attributes["MouthOpenDelta"].data]) * 1000
    faces = [tuple(f.vertices) for f in data.polygons]
    tags = [a.value for a in data.attributes["NormalRegion"].data]
    members, fixed, edges = set(), set(protected).union(*map(set, roots)), defaultdict(list)
    for k, (face, tag) in enumerate(zip(faces, tags)):
        (members if tag in ear else fixed).update(face)
        if tag in ear and len(face) != 3:
            return {"vertices": 0}
        for x, y in zip(face, face[1:] + face[:1]):
            edges[tuple(sorted((x, y)))].append(k)

    def taper(t):
        t = min(1., max(0., t))
        return t * t * (3. - 2. * t)

    def target(i):
        p = points[i]
        origin = points[roots[0 if p[0] < 0 else 1][0]]
        l, d, h = abs(p[0]) - abs(origin[0]), p[1] - origin[1], p[2] - origin[2]
        if upper_bowl:
            # Ease the lateral overhang of the middle helix, not the base or crown.
            weight = (taper((l - 15) / 12) * taper((56 - l) / 12) *
                      taper((h - 13) / 12) * taper((52 - h) / 13) *
                      taper((d - 3) / 10) * taper((27 - d) / 8))
            return (-6.5 * weight * np.sign(p[0]), 0., 0.)
        w = (taper((l - 2) / 7) * taper((35 - l) / 16) *
             taper((h + 12) / 6) * taper((13 - h) / 14) *
             taper((d + 4) / 8) * taper((28 - d) / 8))
        low, front = taper((5 - h) / 10), taper((12 - d) / 8)
        return (0., -6.72 * w * (low + (1. - low) * front), 0.)

    # Preserve the two bridges supporting the underside silhouette.
    axis = np.array(list(edges), dtype=int)
    for side, root_ids in zip((-1, 1), roots):
        x = points[:, 0] * side
        for station in abs(points[root_ids[0], 0]) + np.arange(0., 11., .5):
            cut = (x[axis[:, 0]] > station) != (x[axis[:, 1]] > station)
            start, stop = axis[cut].T
            if not len(start):
                continue
            t = (station - x[start]) / (x[stop] - x[start])
            y = points[start, 1] + t * (points[stop, 1] - points[start, 1])
            on_rim = y >= y.max() - .01
            fixed.update(start[on_rim])
            fixed.update(stop[on_rim])
    may_move = members - fixed
    targets = {i: target(i) for i in may_move}
    seeds = {i for i,v in targets.items() if any(abs(axis) > 1e-4 for axis in v)}
    free = set(seeds)
    for x,y in edges:
        if x in seeds and y in may_move:
            free.add(y)
        if y in seeds and x in may_move:
            free.add(x)
    if not free:
        return {"vertices": 0}
    connected = [e for e in edges if free.intersection(e)]
    pairs = [p for p in edges.values() if len(p) == 2 and
             all(tags[i] in ear for i in p) and any(free.intersection(faces[i]) for i in p)]
    if not pairs:
        return {"vertices": 0}
    selected = sorted({i for pair in pairs for i in pair})
    lookup = {i:j for j,i in enumerate(selected)}
    work_faces = np.array([faces[i] for i in selected])
    guard_faces = np.array([f for f,r in zip(faces,tags) if r in ear and free.intersection(f)])
    work_pairs = np.array([[lookup[i] for i in pair] for pair in pairs])
    ids = np.array(sorted(free))
    ideal = np.array([targets[i] for i in ids])
    poses = (np.zeros_like(points), shape)
    solved = solve_rim_fairing(points, work_faces, work_pairs, np.array(connected), ids, ideal, poses)

    def normals(p, ts):
        a,b,c = p[ts].transpose(1,0,2)
        return np.cross(b-a,c-a)

    def angles(p):
        n = normals(p, work_faces)
        n /= np.maximum(np.linalg.norm(n,axis=1),1e-12)[:,None]
        a,b = n[work_pairs].transpose(1,0,2)
        return np.degrees(np.arccos(np.clip((a*b).sum(1),-1,1)))

    def passes(t):
        for pose in poses:
            before = normals(points + pose, guard_faces)
            after = normals(t + pose, guard_faces)
            if np.any((before*after).sum(1) < .42*(before*before).sum(1)):
                return False
            a,b = angles(points+pose),angles(t+pose)
            if ((b > 65).sum() > (a > 65).sum() or b.max() > a.max()+.05 or
                    np.sort(b)[-8:].mean() > np.sort(a)[-8:].mean()+.05):
                return False
        # Test all potential neighbors, not only connected vertices.
        tree = KDTree(len(points))
        for i,p in enumerate(t):
            tree.insert(Vector(p),i)
        tree.balance()
        return all(j==i or distance+.02 >= min(1.,np.linalg.norm(points[i]-points[j]))
                   for i in ids for _,j,distance in tree.find_range(Vector(t[i]),1.))

    for gain in (1., .92, .84, .72, .60, .48):
        final = points + (solved-points)*gain
        if passes(final):
            for i in ids:
                data.vertices[int(i)].co = Vector(final[i]/1000)
            data.update()
            return {"vertices": len(ids), "scale": gain,
                    "maximum_move_m": float(np.linalg.norm(final[ids]-points[ids],axis=1).max()/1000)}
    return {"vertices": 0}
