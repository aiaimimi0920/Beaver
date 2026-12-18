"""Rebuild the lateral density transition between the cheek and lower jaw."""


def unclaimed_skin(triangles, cells):
    """Connected patches after removing both triangles of every known cell."""
    from collections import defaultdict

    def edges(row):
        return zip(row, (*row[1:], row[0]))

    incidence = defaultdict(set)
    for i, face in enumerate(triangles):
        for a, b in edges(face):
            incidence[frozenset((a, b))].add(i)
    unused = set(range(len(triangles)))
    for quad in cells:
        for a, b in edges(quad):
            for i in incidence[frozenset((a, b))]:
                if set(triangles[i]) <= set(quad):
                    unused.discard(i)

    result = []
    while unused:
        todo = [unused.pop()]
        src = set()
        while todo:
            i = todo.pop()
            src.add(i)
            for a, b in edges(triangles[i]):
                neighbors = unused & incidence[frozenset((a, b))]
                todo.extend(neighbors)
                unused -= neighbors
        result.append(src)
    return result, incidence


def flank_collars(triangles, cells, hard):
    """Find the two open fans after all other authored cells have been claimed."""
    from collections import defaultdict

    components, incidence = unclaimed_skin(triangles, cells)

    def opposite(a, b, *skip):
        (v,) = [
            c
            for i in incidence[frozenset((a, b))]
            for c in triangles[i]
            if c not in (a, b, *skip)
        ]
        return v

    result = []
    for src in components:
        if len(src) != 19:
            continue
        border = defaultdict(list)
        for i in src:
            tri = triangles[i]
            for a, b in zip(tri, (*tri[1:], tri[0])):
                if len(src & incidence[frozenset((a, b))]) == 1:
                    border[a].append(b)
                    border[b].append(a)
        if len(border) != 21 or any(len(row) != 2 for row in border.values()):
            raise ValueError("Broken lateral jaw contour")
        # Orient both sides from the crease at the foot of the three
        # narrow columns, walking toward the cheek, never by exported ID.
        (crossing,) = [
            e for e, hits in incidence.items() if e <= hard and len(hits & src) == 2
        ]
        start, end = sorted(
            crossing, key=lambda i: sum(i in q for q in cells), reverse=True
        )
        (first,) = [
            i
            for i in border[start]
            if end in triangles[next(iter(incidence[frozenset((start, i))] & src))]
        ]
        ring = [start, first]
        while len(ring) < 21:
            (nxt,) = set(border[ring[-1]]) - set(ring)
            ring.append(nxt)
        if ring[5] != end or start not in border[ring[-1]]:
            raise ValueError("Missing cheek-to-jaw crease")

        # The upper step retains its original diagonals. Follow the three
        # actual pairs from the outside of the collar, not projected proximity.
        def fourth(a, b, c):
            (quad,) = [q for q in cells if {a, b, c} <= set(q)]
            (v,) = set(quad) - {a, b, c}
            return v

        heel = fourth(ring[9], ring[10], ring[13])
        post = fourth(ring[8], ring[9], heel)
        ledge = fourth(ring[7], ring[8], post)
        wing = opposite(post, ledge, ring[7], ring[8])
        tip = opposite(wing, post, ledge)
        inner = opposite(wing, tip, post)
        foot = opposite(tip, heel, post)
        outer = fourth(foot, heel, ring[13])
        cap = opposite(foot, outer, heel, ring[13])
        upper = [
            [post, wing, inner, tip],
            [post, tip, foot, heel],
            [tip, cap, outer, foot],
        ]
        result.append((sorted(src), ring, upper))
    if len(result) != 2:
        raise ValueError("Expected paired jaw flanks")
    return result


def flank_layout():
    # Three narrow intervals fold into one at a three-way support. The
    # wider adjacent bay has room for a pair of supports and a middle rail.
    # Indices are local to the oriented 21-edge collar; 21..23 are new.
    cells = [
        [1, 2, 3, 21],
        [3, 4, 5, 21],
        [5, 0, 1, 21],
        [0, 5, 6, 22],
        [22, 6, 7, 23],
        [23, 7, 8, 20],
        [0, 22, 23, 20],
        [8, 9, 19, 20],
        [10, 11, 18, 19],
        [11, 12, 15, 16],
        [11, 16, 17, 18],
    ]
    # The odd interval and opposite UV orientations at the rear seam
    # require triangular terminations. Never draw these as paired cells.
    faces = [(1, [9, 10, 19]), (1, [12, 13, 14]), (2, [12, 14, 15])]
    for i, row in enumerate(cells):
        if i in (0, 1, 2, 5, 7, 10):
            row = row[1:] + row[:1]
        tag = 1 if i < 9 else 2
        faces.extend([(tag, row[:3]), (tag, row[2:] + row[:1])])
    return cells, faces


def fit_flank(points, move, triangles, cells, nodes, hard, network, solve, polish):
    import numpy as np

    free = np.asarray(nodes)[[3, 4, 6, 7, 8, 9, 10, 11, 18, 20, 21, 22, 23]]
    movable = set(free)
    if movable & hard:
        raise ValueError("Flank enters a crease")
    paths, pairs = network(cells, hard)
    selected = {i: row for i, row in enumerate(paths) if movable.intersection(row)}
    index = {i: k for k, i in enumerate(selected)}
    links = [(index[i], index[j], d) for i, j, d in pairs if i in index and j in index]
    routes = list(selected.values())
    local = np.asarray([t for t in triangles if movable.intersection(t)])
    grid = [row for row in cells if movable.intersection(row)]
    start = points.copy()
    # Open the nearly straight upper sector before fitting both speech poses.
    center = (points[nodes[3]] + points[nodes[5]]) / 2
    points[nodes[4]] = center + 0.12 * (center - points[nodes[21]])
    shift, _, _ = solve(points, move, local, routes, links, free, hard)
    points[free] += shift
    shift, _, _ = polish(
        points, start, start, move, grid, routes, free, local, hard, finish=True
    )
    points[free] += shift
    return free.tolist()


def weave_flanks(
    mesh,
    bands,
    network,
    solve,
    polish,
    areas,
    insets,
    fair,
    calibration,
    orbit,
    links,
    descent,
    forks,
    profile,
    release,
    profile_steps,
    chin,
    chin_steps,
    temples,
    temple_steps,
    panels,
    lateral,
    lateral_steps,
    canthus,
    trim,
    lower=None,
    entry=None,
    course=None,
    spacing=None,
    finish=None,
):
    import bmesh
    import numpy as np
    from semantic_eye_runtime import closure_delta

    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bm.verts.ensure_lookup_table()
        region = bm.faces.layers.int["NormalRegion"]
        delta = bm.verts.layers.float_vector["MouthOpenDelta"]
        crease = bm.edges.layers.float.get("crease_edge")
        layers = list(bm.loops.layers.uv.values())
        skin = [f for f in bm.faces if f[region] in (1, 2)]
        tris = [[v.index for v in f.verts] for f in skin]
        hard = set(bands["hard"])
        cells = bands["cells"]
        collars = flank_collars(tris, cells, hard)
        plans = []
        chart, split = flank_layout()
        layouts = insets(tris, cells, hard)
        jaw = [
            (ids, ring, chart, split, None, (), upper) for ids, ring, upper in collars
        ]
        extra = []
        replaced = set()
        original = list(bm.verts)
        for ids, ring, grid, cut, blends, removed, upper in jaw + [
            (*row, []) for row in layouts
        ]:
            src = {skin[i] for i in ids}
            verts = [original[i] for i in ring]
            inner = {
                e
                for f in src
                for e in f.edges
                if e.is_manifold and set(e.link_faces) <= src
            }
            if blends is None:
                inner.remove(bm.edges.get((verts[0], verts[5])))
            elif any(f[region] != 1 for f in src):
                raise ValueError("Inset crosses normal regions")
            if any(not e.smooth or e.seam or (crease and e[crease]) for e in inner):
                raise ValueError("Protected lateral edge")
            uv = {}
            for f in src:
                for loop in f.loops:
                    sample = np.array([tuple(loop[u].uv) for u in layers])
                    if not np.array_equal(uv.setdefault(loop.vert, sample), sample):
                        raise ValueError("Lateral patch crosses UV islands")
            before = [[skin[i][region], *tris[i]] for i in ids]
            reverse = any(
                a == ring[1] and b == ring[0]
                for _, *face in before
                for a, b in zip(face, face[1:] + face[:1])
            )
            ((material, smooth),) = {(f.material_index, f.smooth) for f in src}
            for i in ids:
                bm.faces.remove(skin[i])
            for e in sorted(inner, key=lambda e: e.index):
                bm.edges.remove(e)
            for top, left, right, depth, t in (
                []
                if blends
                else [
                    (3, 1, 0, 0.40, 0.50),
                    (6, 0, 20, 0.50, 0.32),
                    (7, 0, 20, 0.52, 0.68),
                ]
            ):
                a, b, c = (verts[i] for i in (top, left, right))
                v = bm.verts.new(a.co.lerp(b.co.lerp(c.co, t), depth), a)
                v[delta] = a[delta].lerp(b[delta].lerp(c[delta], t), depth)
                uv[v] = (1 - depth) * uv[a] + depth * ((1 - t) * uv[b] + t * uv[c])
                verts.append(v)
            for mix in blends or ():
                source = [(verts[j], w) for j, w in mix.items()]
                v = bm.verts.new(
                    sum(np.array(a.co) * w for a, w in source), source[0][0]
                )
                v[delta] = sum(np.array(a[delta]) * w for a, w in source)
                uv[v] = sum(uv[a] * w for a, w in source)
                verts.append(v)
            bm.verts.index_update()
            nodes = [v.index for v in verts]
            for tag, row in cut:
                corners = [verts[i] for i in row]
                f = bm.faces.new(corners[::-1] if reverse else corners)
                f.material_index, f.smooth, f[region] = material, smooth, tag
                for loop in f.loops:
                    for layer, value in zip(layers, uv[loop.vert], strict=True):
                        loop[layer].uv = value
            added = [[nodes[i] for i in row] for row in grid] + upper
            plan = {"nodes": nodes, "source": before, "cells": added}
            if blends:
                plan["removed"] = removed
                replaced.update(i for i, _ in removed)
                extra.append(plan)
            else:
                plans.append(plan)
        cells[:] = [q for i, q in enumerate(cells) if i not in replaced]
        for plan in plans + extra:
            cells.extend(plan["cells"])
        if any(v.index != i for i, v in enumerate(original)):
            raise ValueError("Flank changed the original vertex order")
        verts = list(bm.verts)
        points = np.array([tuple(v.co) for v in verts]) * 1000
        motion = np.array([tuple(v[delta]) for v in verts]) * 1000
        triangles = [
            [v.index for v in f.verts] for f in bm.faces if f[region] in (1, 2)
        ]
        for plan in plans:
            for index in (17, 19):
                v = verts[plan["nodes"][index]]
                if (
                    v.index in hard
                    or not v.is_manifold
                    or v.is_boundary
                    or any(f[region] not in (1, 2) for f in v.link_faces)
                    or any(
                        not e.smooth or e.seam or (crease and e[crease])
                        for e in v.link_edges
                    )
                ):
                    raise ValueError("Protected underside junction")
            free = fit_flank(
                points,
                motion,
                triangles,
                cells,
                plan["nodes"],
                hard,
                network,
                solve,
                polish,
            )
            for i in free:
                if verts[i].is_boundary or any(
                    f[region] not in (1, 2) for f in verts[i].link_faces
                ):
                    raise ValueError("Lateral fit crosses the jaw rim")
                verts[i].co = points[i] / 1000
            bands["free"].extend(free)
        paths, pairs = network(cells, hard)
        local = np.asarray(triangles), np.asarray(cells), np.asarray(paths)

        def blink(p):
            return 1000 * closure_delta(
                p[0] / 1000, p[2] / 1000 + 0.021, "skin", calibration
            )

        for plan in extra:
            active = fair(
                points,
                motion,
                *local,
                plan,
                hard,
                polish,
                pairs=pairs,
                movable=bands["free"],
            )
            for i in active:
                v = verts[i]
                if v.is_boundary or any(f[region] != 1 for f in v.link_faces):
                    raise ValueError("Inset crosses the skin boundary")
                for x, _, z in (v.co, points[i] / 1000):
                    if abs(closure_delta(x, z + 0.021, "skin", calibration)) > 1e-10:
                        raise ValueError("Inset enters blink envelope")
                v.co = points[i] / 1000
                if i not in bands["free"]:
                    bands["free"].append(i)
            if not plan["removed"]:
                # This is not a general release of the masked eye vertices.
                # Only depth can vary: the closure field uses X and Z alone.
                for i in orbit(points, *local, plan, hard, blink, links, descent):
                    v = verts[i]
                    if v.is_boundary or any(f[region] != 1 for f in v.link_faces):
                        raise ValueError("Orbital strip crosses the skin boundary")
                    v.co.y = points[i, 1] / 1000
        stops = {
            v.index
            for v in verts
            if v.is_boundary and any(f[region] not in (1, 2) for f in v.link_faces)
        }
        changed = profile(
            points,
            motion,
            local,
            bands,
            forks,
            plans,
            polish,
            links,
            descent,
            stops,
            profile_steps,
        )
        rim = {i for plan in bands["profile"] for i in plan["arc"][1:-1]}
        end = {i for plan in bands["profile"] for i in plan["bridge"][-3:-1]}
        for i in changed:
            v = verts[i]
            allowed = (2,) if i in rim else (1,) if i in end else (1, 2)
            if v.is_boundary != (i in rim or i in end) or any(
                f[region] not in allowed for f in v.link_faces
            ):
                raise ValueError("Unexpected profile boundary")
            if abs(blink(points[i])) > 1e-7:
                raise ValueError("Profile entered the socket")
            v.co = points[i] / 1000
        release(bm, bands, region, delta, layers)
        if any(v.index != i for i, v in enumerate(verts)):
            raise ValueError("Commissure changed the original vertex order")
        chin(
            bm,
            bands,
            forks,
            region,
            delta,
            layers,
            blink,
            network,
            links,
            descent,
            chin_steps,
        )
        temples(
            bm,
            bands,
            extra,
            region,
            delta,
            layers,
            blink,
            network,
            links,
            descent,
            temple_steps,
        )
        lateral(
            bm,
            bands,
            panels,
            region,
            delta,
            layers,
            blink,
            network,
            links,
            descent,
            lateral_steps,
        )
        # BMesh copies the donor's custom layers, including the pre-decimation
        # normal samples. They are valid only at the old material locations.
        # Let the regular area-weighted pass measure the actual new surface.
        reset = set(range(len(original), len(bm.verts)))
        for plan in bands["temples"] + bands["preauricular"]:
            reset.update(plan["inside"])
        if reset & hard:
            raise ValueError("Normal resampling reached a crease")
        priors = [
            bm.verts.layers.float_vector[name]
            for name in ("EarSidePriorAll", "EarSidePriorSkin", "EarSidePriorSeam")
        ]
        for v in bm.verts:
            if v.index in reset:
                for layer in priors:
                    v[layer] = (0, 0, 0)
        paths, pairs = network(cells, hard)
        points = np.array([v.co[:] for v in bm.verts]) * 1000
        motion = np.array([v[delta][:] for v in bm.verts]) * 1000
        skin = np.array(
            [[v.index for v in f.verts] for f in bm.faces if f[region] in (1, 2)]
        )
        # Use the final adjacent diagonals, not the pre-temple triangulation.
        bm.verts.ensure_lookup_table()
        for i in trim(points, motion, bands["profile"], hard):
            v = bm.verts[i]
            if not v.is_boundary or any(f[region] != 2 for f in v.link_faces):
                raise ValueError("Underside trim left its boundary")
            v.co = points[i] / 1000
        orbits = [p["orbit"] for p in extra if "orbit" in p]
        if len(orbits) != 2:
            raise ValueError("Missing paired orbital returns")
        final = skin, np.asarray(cells), np.asarray(paths)

        def interior(i, allowed=(1,)):
            v = bm.verts[i]
            if (
                not v.is_manifold
                or v.is_boundary
                or any(f[region] not in allowed for f in v.link_faces)
            ):
                raise ValueError("Surface finish left the interior skin")
            return v

        for patch in orbits:
            active = canthus(points, motion, *final, patch, hard, blink, links, descent)
            for i in active:
                interior(i).co = points[i] / 1000
        if lower:
            for i in lower(points, motion, *final, plans, bands, blink):
                interior(i, (1, 2)).co = points[i] / 1000
        if entry:
            moved, keyed = entry(points, motion, *final, bands, blink)
            for i in moved | keyed:
                v = interior(i)
                if i in moved:
                    v.co = points[i] / 1000
                if i in keyed:
                    v[delta] = motion[i] / 1000
        reference = None
        if course:
            fields = region, delta, layers
            skin = course(bm, bands, points, motion, skin, paths, *fields, blink)
            paths, pairs = network(cells, hard)
            if spacing:
                skin = spacing(
                    bm, bands, points, motion, skin, paths, *fields, blink, plans
                )
            if finish:
                reference = points.copy()
                finish(bm, bands, points, motion, skin, paths, *fields, blink)
        floor = min(areas(skin, points, motion))
        if not np.isfinite(points).all() or floor <= 0:
            raise ValueError("Unstable lateral surface")
        bands.update(
            paths=len(paths),
            coupled=len(pairs),
            flanks=plans,
            insets=extra,
            area_floor=float(floor),
        )
        bm.normal_update()
        bm.to_mesh(mesh)
        mesh.update()
        return reference
    finally:
        bm.free()
