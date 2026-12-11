"""Tessellate small surface fans without moving their surrounding rings."""


from source_pinna_retopology import ear_triangle_quality


def simplify_pinna_fans(data, roots, protected, *, cheek_patch=False, crown_patch=False, finish_patch=False, prior_normals=None):
    import bmesh
    from mathutils import Vector
    from mathutils.geometry import closest_point_on_tri

    bm = bmesh.new()
    bm.from_mesh(data)
    bm.verts.ensure_lookup_table()
    bm.normal_update()
    old = tuple(bm.verts)
    pins = {old[i] for i in set(protected).union(*map(set, roots))}
    anchors = [old[ids[0]].co.copy() for ids in roots]
    region = bm.faces.layers.int["NormalRegion"]
    mouth = bm.verts.layers.float_vector["MouthOpenDelta"]
    crease = bm.edges.layers.float.get("crease_edge")
    layers = tuple(bm.loops.layers.uv.values())
    regions = {47, 48} if crown_patch else ({1} if cheek_patch else {47, 48, 147, 148, 157, 158})

    normal_samples = {}
    if finish_patch:
        # Capture the validated shading from the same surface before changing connectivity.
        for f in bm.faces:
            if not f.smooth:
                continue
            n = f.normal * f.calc_area()
            for v in f.verts:
                if abs(v.co.x) < 1e-7:
                    continue
                for key in ((v, None), (v, f[region])):
                    normal_samples.setdefault(key, Vector((0, 0, 0)))
                    normal_samples[key] += n

    def triangulations(ring):
        if len(ring) == 2:
            yield ()
            return
        for i in range(1, len(ring) - 1):
            for left in triangulations(ring[:i+1]):
                for right in triangulations(ring[i:]):
                    yield ((ring[0], ring[i], ring[-1]),) + left + right

    def pose(v, animated):
        return v.co + v[mouth] if animated else v.co

    def evaluate(v):
        maximum_valence = 8 if finish_patch else (7 if (cheek_patch or crown_patch) else 5)
        if v in pins or not 3 <= len(v.link_faces) <= maximum_valence or len(v.link_edges) != len(v.link_faces):
            return
        anchor = anchors[0 if v.co.x < 0 else 1]
        if finish_patch:
            if not (.002 < abs(v.co.x) - abs(anchor.x) < .064 and
                    -.007 < v.co.z - anchor.z < .065 and abs(v.co.y - anchor.y) < .030):
                return
        elif crown_patch:
            # Tight upper return, with the authored ridge and surrounding ring held.
            if not (.017 < abs(v.co.x) - abs(anchor.x) < .045 and
                    .044 < v.co.z - anchor.z < .062 and -.006 < v.co.y - anchor.y < .009):
                return
        elif cheek_patch:
            # Local head-side strip in front of and above the ear return, not the jaw.
            if not (abs(v.co.x) > .060 and -.031 < v.co.z - anchor.z < .074
                    and -.050 < v.co.y - anchor.y < .009):
                return
        elif not (.002 < abs(v.co.x) - abs(anchor.x) < .031 and
                  -.009 < v.co.z - anchor.z < .027 and abs(v.co.y - anchor.y) < .026):
            return
        if any(not e.is_manifold or e.seam or not e.smooth or
               (crease is not None and e[crease] > 0) for e in v.link_edges):
            return
        fs = tuple(v.link_faces)
        tag = fs[0][region], fs[0].material_index, fs[0].smooth
        if tag[0] not in regions or any(len(f.verts) != 3 or
                (f[region], f.material_index, f.smooth) != tag for f in fs):
            return
        avg = fs[0].normal.copy()
        for f in fs[1:]:
            avg += f.normal
        avg.normalize()
        if any(f.normal.dot(avg) < (-.15 if finish_patch else (-.10 if crown_patch else .80)) for f in fs):
            return
        next_vertex, uvs = {}, {}
        for f in fs:
            for loop in f.loops:
                a, b = loop.vert, loop.link_loop_next.vert
                if a == v:
                    continue
                if b != v:
                    next_vertex[a] = b
                values = tuple(loop[l].uv.copy() for l in layers)
                if any((x-y).length > 1e-6 for x, y in zip(uvs.get(a, values), values)):
                    return
                uvs[a] = values
        start = min(next_vertex, key=lambda w: w.index)
        ring = [start]
        while len(ring) < len(fs):
            nxt = next_vertex.get(ring[-1])
            if nxt is None or nxt in ring:
                return
            ring.append(nxt)
        if next_vertex.get(ring[-1]) != start:
            return
        if cheek_patch and any(abs(w.co.x) < .055 or w.co.y < -.050 for w in ring):
            return
        border = {frozenset((a, b)) for a, b in next_vertex.items()}
        old_q = min(ear_triangle_quality(*(w.co for w in f.verts)) for f in fs)
        if finish_patch and old_q >= .36 and all((v.co - w.co).length > .0016 for w in ring):
            return
        tolerance = .00055 if finish_patch else (.0012 if crown_patch else (.00065 if cheek_patch else .0008))
        boundary_guards = []
        for u, w in (next_vertex.items() if crown_patch or finish_patch else ()):
            link = bm.edges.get((u, w))
            other = next((f for f in link.link_faces if f not in fs), None)
            if other is None or (not finish_patch and other[region] == tag[0]):
                continue
            existing = next(f for f in link.link_faces if f in fs)
            boundary_guards.append((u, w, tuple(existing.verts), tuple(other.verts)))
        def unit(tri, animated):
            p, q, r = (pose(w, animated) for w in tri)
            return (q-p).cross(r-p).normalized()
        winner = None
        for ts in triangulations(ring):
            if any(bm.faces.get(t) is not None for t in ts):
                continue
            diagonals = {frozenset((a, b)) for t in ts for a, b in zip(t, t[1:] + t[:1])} - border
            if any(bm.edges.get(tuple(e)) is not None or
                   (tuple(e)[0].co - tuple(e)[1].co).length < .001 for e in diagonals):
                continue
            qualities = []
            for animated in (False, True):
                p = pose(v, animated)
                triangles = [tuple(pose(w, animated) for w in t) for t in ts]
                if any((b-a).cross(c-a).dot(avg) <= 1e-11 for a, b, c in triangles):
                    break
                if min((p-closest_point_on_tri(p, a, b, c)).length for a, b, c in triangles) > tolerance:
                    break
                if any(unit(next(t for t in ts if u in t and w in t), animated).dot(unit(ext, animated))
                       < min(.424, unit(old_tri, animated).dot(unit(ext, animated))) - .001
                       for u,w,old_tri,ext in boundary_guards):
                    break
                if finish_patch:
                    original = [tuple(pose(w, animated) for w in f.verts) for f in fs]
                    def samples(ts):
                        for a, b, c in ts:
                            yield (a+b+c)/3
                            yield (a+b)/2
                            yield (b+c)/2
                            yield (c+a)/2
                    if any(min((p-closest_point_on_tri(p, *t)).length for t in target) > tolerance
                           for source, target in ((original, triangles), (triangles, original))
                           for p in samples(source)):
                        break
                qualities.extend(ear_triangle_quality(*t) for t in triangles)
            else:
                score = min(qualities)
                floor, gain_floor = (.14, .025) if finish_patch else ((.095, .025) if crown_patch else (.17, .035))
                if score >= max(floor, old_q + gain_floor) and (winner is None or score > winner[0]):
                    winner = score, v, ts, uvs, tag, score - old_q
        return winner

    try:
        removed = []
        gains = []
        touched = set()
        for _ in range(16 if crown_patch else (48 if cheek_patch else 24)):
            candidates = filter(None, (evaluate(v) for v in bm.verts))
            result = max(candidates, key=lambda r: (r[-1], -r[1].index), default=None)
            if result is None:
                break
            _, v, ts, uvs, tag, gain = result
            removed.append(v.co.x)
            gains.append(gain)
            rim = set(uvs)
            touched.update(rim)
            bmesh.ops.delete(bm, geom=[v], context="VERTS")
            for tri in ts:
                f = bm.faces.new(tri)
                f[region], f.material_index, f.smooth = tag
                for loop in f.loops:
                    for layer, uv in zip(layers, uvs[loop.vert]):
                        loop[layer].uv = uv
            pins.update(rim)
            bm.normal_update()
        remap = {}
        if removed:
            bm.verts.index_update()
            remap = {i: v.index for i, v in enumerate(old) if v.is_valid}
            if finish_patch and prior_normals is not None:
                for (v, kind), n in normal_samples.items():
                    if v in touched and v.is_valid and n.length > 1e-12:
                        prior_normals[v.index, kind] = n.normalized()
            bm.to_mesh(data)
            data.update()
        return {"removed_per_ear": [sum(x * s > 0 for x in removed) for s in (-1, 1)],
                "triangles_removed": 2 * len(removed), "min_quality_gain": min(gains, default=0.)}, remap
    finally:
        bm.free()
