"""Retain authored cells through the independent ear fit and build the skin network."""


def mark_surface_cells(bm):
    faces = bm.faces.layers.int.new("BandCell")
    points = bm.verts.layers.int.new("BandPoint")
    region = bm.faces.layers.int["NormalRegion"]
    bm.verts.index_update()
    for v in bm.verts:
        v[points] = v.index + 1
    cells = []
    for f in bm.faces:
        if len(f.verts) == 4 and f[region] in (1, 2):
            cells.append([v.index for v in f.verts])
            f[faces] = len(cells)
    return cells


def recover_surface(mesh, source, chart, fork):
    from collections import defaultdict

    origin = [v.value - 1 for v in mesh.attributes["BandPoint"].data]
    tags = mesh.attributes["BandCell"].data
    regions = mesh.attributes["NormalRegion"].data
    groups = defaultdict(list)
    skin = []
    locked = set()
    by_edge = defaultdict(set)
    for f in mesh.polygons:
        row = tuple(f.vertices)
        if regions[f.index].value not in (1, 2):
            locked.update(row)
            continue
        if len(row) != 3:
            raise ValueError("Incomplete face triangulation")
        for a, b in zip(row, (*row[1:], row[0])):
            by_edge[min(a, b), max(a, b)].add(len(skin))
        tag = tags[f.index].value
        if tag:
            groups[tag - 1].append(row)
        skin.append(row)
    for key in ("BandPoint", "BandCell"):
        mesh.attributes.remove(mesh.attributes[key])
    cells = chart + [q for plan in fork for q in plan["cells"]]
    for k, triangles in groups.items():
        ids = {v for t in triangles for v in t}
        mapped = {origin[i]: i for i in ids}
        if len(triangles) == 2 and len(ids) == 4 and set(mapped) == set(source[k]):
            cells.append([mapped[i] for i in source[k]])
    used = set()
    for q in cells:
        hits = [
            k
            for a, b in zip(q, (*q[1:], q[0]))
            for k in by_edge[min(a, b), max(a, b)]
            if set(skin[k]) <= set(q)
        ]
        if len(hits) != 4 or len(set(hits)) != 2 or used.intersection(hits):
            raise ValueError("Authored cell does not match assembled skin")
        used.update(hits)
    for i, t in enumerate(skin):
        if i not in used:
            locked.update(t)
    for edge, group in by_edge.items():
        if len(group) != 2:
            locked.update(edge)
    return cells, skin, locked


def rebuild_surface(
    mesh, source, chart, fork, calibration, network, solve, polish, areas, domain
):
    import numpy as np
    from semantic_eye_runtime import closure_delta

    cells, skin, locked = recover_surface(mesh, source, chart, fork)
    crease = mesh.attributes["crease_edge"].data
    groups = mesh.attributes["FacialCreaseGroup"].data
    hard = {
        v
        for e in mesh.edges
        if e.use_edge_sharp
        or e.use_seam
        or crease[e.index].value > 0
        or groups[e.index].value
        for v in e.vertices
    }
    xyz = np.array([tuple(v.co) for v in mesh.vertices]) * 1000
    delta = (
        np.array([tuple(t.vector) for t in mesh.attributes["MouthOpenDelta"].data])
        * 1000
    )
    tri = np.asarray(skin)
    paths, pairs = network(cells, hard)

    def eye(p):
        return (
            abs(closure_delta(p[0] / 1000, p[2] / 1000 + 0.021, "skin", calibration))
            > 1e-10
        )

    # Neither the eye aperture nor its expression envelope should drift.
    # Pad the moving band and recheck the cumulative displacement below.
    def near_eye(p):
        return any(
            eye(p + np.array((dx, 0, dz)))
            for dx in (-1.8, 0, 1.8)
            for dz in (-1.8, 0, 1.8)
        )

    free = np.array(
        sorted(
            i
            for i in set(tri.flat) - locked - hard
            if abs(xyz[i, 0]) > 0.01 and not near_eye(xyz[i])
        ),
        dtype=int,
    )
    if not len(free) or not pairs:
        raise ValueError("Missing surface grid")
    selected = tri[np.isin(tri, free).any(axis=1)]
    shift, cost, steps = solve(xyz, delta, selected, paths, pairs, free, hard)
    fitted = xyz.copy()
    fitted[free] += shift
    broad = fitted.copy()
    correction, final_cost, final_steps = solve(
        fitted, delta, selected, paths, pairs, free, hard, original=xyz, forks=fork
    )
    fitted[free] += correction
    shift += correction
    refined = fitted.copy()
    residual, polish_cost, polish_steps = polish(
        fitted, xyz, broad, delta, cells, paths, free, selected, hard
    )
    fitted[free] += residual
    shift += residual
    finish, finish_cost, finish_steps = polish(
        fitted, xyz, refined, delta, cells, paths, free, selected, hard, finish=True
    )
    fitted[free] += finish
    shift += finish
    active, wedges = domain(fitted, delta, cells, paths, free, hard, fork)
    detail = {"points": len(active), "wedges": int(wedges.sum())}
    if len(active):
        correction_local, loss, count = polish(
            fitted,
            xyz,
            refined,
            delta,
            cells,
            paths,
            active,
            selected,
            hard,
            finish=True,
            wedges=wedges,
        )
        fitted[active] += correction_local
        shift[np.searchsorted(free, active)] += correction_local
        detail.update(
            steps=count,
            cost=loss,
            max_mm=float(np.linalg.norm(correction_local, axis=1).max()),
        )
    if not np.isfinite(shift).all() or any(eye(fitted[i]) for i in free):
        raise ValueError("Surface reconstruction entered a blink envelope")
    margin = areas(selected, fitted, delta)
    if min(margin) <= 0:
        raise ValueError("Rebuilt skin collapses during speech")
    for i in free:
        mesh.vertices[int(i)].co = fitted[i] / 1000
    mesh.update()
    return {
        "cells": cells,
        "free": free.tolist(),
        "hard": sorted(hard),
        "paths": len(paths),
        "coupled": len(pairs),
        "detail": detail,
        "steps": steps,
        "cost": cost,
        "refinement": {
            "steps": final_steps,
            "cost": final_cost,
            "max_mm": float(np.linalg.norm(correction, axis=1).max()),
        },
        "polish": {
            "steps": polish_steps,
            "cost": polish_cost,
            "max_mm": float(np.linalg.norm(residual, axis=1).max()),
        },
        "finish": {
            "steps": finish_steps,
            "cost": finish_cost,
            "max_mm": float(np.linalg.norm(finish, axis=1).max()),
        },
        "max_mm": float(np.linalg.norm(shift, axis=1).max()),
        "area_floor": float(min(margin)),
    }
