"""Assemble the ears and their skin attachments before the expression keys."""


def finish_pinna(
    data,
    crown,
    corners,
    offsets,
    faceuv,
    tools,
    *,
    volume=None,
    attachments=None,
    vault=None,
    caps=None,
    taper=None,
    contour=None,
):
    from itertools import pairwise
    from types import SimpleNamespace

    import numpy as np

    (
        root_chain,
        form,
        weave,
        fair,
        solve,
        detail,
        maps,
        light,
        install,
        decode,
        quantize,
    ) = tools
    if data.shape_keys:
        raise ValueError("Pinna generation must precede all expression keys")
    if caps and not (volume and vault):
        raise ValueError("Pinna caps require the seated return")
    if taper and not caps:
        raise ValueError("Pinna taper requires the rolled end caps")
    if contour:
        if not caps or taper:
            raise ValueError("The continuous cheek requires the unextended caps")
        shape, sweep, bridge, bridge_uv = contour
    before = np.array([v.co[:] for v in data.vertices])
    faces = np.array([f.vertices[:] for f in data.polygons])
    tags = np.array([a.value for a in data.attributes["NormalRegion"].data])
    skin = faces[tags == 1]
    original_cuts = set()
    decoded = decode(data, corners, sharp_edges=original_cuts)
    skin_light = decoded.reshape(-1, 3, 3)[tags == 1]
    add_v, add_f = len(before), len(faces)
    if volume:
        seat, shell, depth, register = volume
        registrations = []
        form, pressure = shell(form, solve[-1], depth, vault=vault)
        solve = (*solve[:-1], pressure)
    plans = []
    tapers = []
    for side, tag in ((-1, 47), (1, 48)):
        root, old, slots = root_chain(faces, tags, tag)
        mirror = np.array([side, 1, 1])
        # These eight welds own the lower normal fit. The terminal rolls may
        # also relocate a few shared vertices; neither belongs to the free pool.
        joint = root[1:9] if volume else root[:0]
        if volume:
            goal, entry, updated = register(before[root], side, attachments, seat)
            before[joint] = goal
            registrations.append((entry, updated))
        cheek = []
        for i, j in pairwise(root):
            pair = (i, j) if side > 0 else (j, i)
            (face,) = skin[np.isin(skin, pair).sum(1) == 2].tolist()
            start = face.index(pair[0])
            if face[(start + 1) % 3] != pair[1]:
                raise ValueError("Reversed cheek attachment")
            cheek.append(face[start - 1])
        cage = weave(before[root] * mirror * 1000, form)
        anchor = np.array([skin_light[skin == k][0] for k in root])
        fair(cage, before[cheek] * mirror * 1000, anchor * mirror, solve)
        inside = np.setdiff1d(np.arange(len(cage.pos)), cage.line)
        if len(inside) < len(old) or len(cage.tri) < len(slots):
            raise ValueError("Insufficient pinna samples to reuse the original slots")
        free = np.r_[old, np.arange(add_v, add_v + len(inside) - len(old))]
        target = np.r_[slots, np.arange(add_f, add_f + len(cage.tri) - len(slots))]
        add_v += len(free) - len(old)
        add_f += len(target) - len(slots)
        ids = np.empty(len(cage.pos), int)
        ids[cage.line], ids[inside] = root, free
        # Paint belongs to the settled chart. Only the light projection (UV2)
        # should follow a new attachment; do not remap the whole pigment arc.
        swatch = detail(cage)[:, ::side]
        projected = joint
        ends = None
        span = None
        if caps:
            # Both charts use the same pre-roll scale. Validate their union
            # before installing the ear, never re-fit the finished mesh.
            curve = taper(cage) if taper else None
            stations, upper, lower = caps(cage, taper=curve)
            if curve is not None:
                tapers.append({"side": side, "support": ids[curve[0]].tolist()})
            weld = root[stations]
            goal = (cage.pos[cage.line[stations]] * mirror / 1000).astype(np.float32)
            before[weld] = goal
            projected = np.union1d(joint, weld)
            ends = {
                "side": side,
                "weld": weld.tolist(),
                "upper": ids[upper].tolist(),
                "lower": ids[lower].tolist(),
            }
            if contour:
                span = shape(
                    before,
                    skin,
                    faces[tags == 2],
                    crown["cells"],
                    cage,
                    ids,
                    side,
                    sweep,
                )
                projected = np.union1d(projected, span.projected)
                stations = np.arange(len(root))
                goal = before[root]
            for station, point in zip(stations, goal, strict=True):
                if 0 < station < len(root) - 1:
                    updated[station - 1] = (point + [0, 0, 0.021]).tolist()
        plans.append(
            SimpleNamespace(
                side=side,
                root=root,
                joint=joint,
                projected=projected,
                ends=ends,
                span=span,
                old=old,
                slots=slots,
                free=free,
                target=target,
                xyz=cage.pos[inside] * mirror / 1000,
                bottom=old,
                tri=ids[cage.tri][:, ::side],
                tags=tag + np.repeat(cage.zones, 2),
                detail=swatch,
                record={
                    "side": side,
                    "root": root.tolist(),
                    "old_slots": slots.tolist(),
                    "slots": target.tolist(),
                    "core": ids[cage.core].tolist(),
                    "rim": ids[cage.rim].tolist(),
                    "rear": ids[cage.rear].tolist(),
                    "cells": ids[cage.quads][:, ::side].tolist(),
                    "front": cage.front,
                    "cost": cage.cost,
                },
            )
        )
    position = np.empty((add_v, 3))
    order = np.empty((add_f, 3), int)
    position[: len(before)] = before
    order[: len(faces)] = faces
    for plan in plans:
        position[plan.free] = plan.xyz.astype(np.float32)
        order[plan.target] = plan.tri
    free = np.concatenate([a.free for a in plans])
    ear_pool = free
    bridges = []
    if contour:
        position, order, bridges = bridge(plans, position, order, crown, solve[0])
        free = np.concatenate([ear_pool, *(b.free for b in bridges)])
    protected = set(offsets).union(crown["hard"])
    if len(np.unique(order)) != len(position) or protected.intersection(free):
        raise ValueError("Pinna overlapped protected facial controls")

    # The generated swatch has a single tint and no ear-specific motion
    # or bone weights. Do not silently drop such controls on another source.
    tint = np.empty((len(before), 4), np.float32)
    data.color_attributes["Color"].data.foreach_get("color", tint.ravel())
    source = np.concatenate([a.old for a in plans])
    motion = data.attributes["MouthOpenDelta"].data
    if np.ptp(tint[source], axis=0).any() or any(
        data.vertices[i].groups or any(motion[i].vector) for i in source
    ):
        raise ValueError("Expected rigid, uniformly tinted ear interiors")
    donor = np.full((len(free), 1), source[0], int)
    tex = maps(data, position, order, plans, faceuv)
    if contour:
        for plan in plans:
            bridge_uv(plan, order, tex)
    directions, fans, codes = light(
        faces,
        tags,
        decoded,
        corners,
        position,
        order,
        plans,
        fair_weld=vault is not None,
    )

    # Retire automatic shading cuts only inside the old ear. A seam,
    # authored crease or even a sharp edge on the attachment survives.
    body = set(source)
    crease = data.attributes["crease_edge"].data
    group = data.attributes["FacialCreaseGroup"].data
    for e in data.edges:
        if not body.intersection(e.vertices):
            continue
        if e.use_seam or crease[e.index].value or group[e.index].value:
            raise ValueError("Tagged edge inside the pinna")
        if e.use_edge_sharp:
            e.use_edge_sharp = False
    install(
        data,
        [*plans, *bridges],
        order,
        position,
        free,
        np.zeros((len(free), 3)),
        tex,
        donor,
        np.ones_like(donor, float),
    )
    # Preserve the decoded skin partitions too. Blender can put a cut one
    # spoke into the temple even when the two quantized directions coincide.
    # Re-encoding just the ear tip would silently discard that skin edge.
    roots = {i for plan in plans for i in plan.root}
    cuts = {
        edge
        for edge in original_cuts
        if roots.intersection(edge) and not body.intersection(edge)
    }
    skin_partitions = [list(edge) for edge in sorted(cuts)]
    cuts.update(tuple(sorted(plan.root[-2:])) for plan in plans)
    for edge in data.edges:
        key = tuple(sorted(edge.vertices))
        if key in cuts:
            edge.use_edge_sharp = True
            cuts.remove(key)
    if cuts:
        raise ValueError("Missing pinna or adjacent skin partition")
    directions, shading = quantize(
        directions, fans, codes, lambda v: decode(data, v), fine=True
    )
    crown["pinna"] = {
        "source_vertices": len(before),
        "free": ear_pool.tolist(),
        "skin_partitions": skin_partitions,
        "shading": shading,
        "panels": [p.record for p in plans],
    }
    if volume:
        crown["pinna"]["seat"] = [p.joint.tolist() for p in plans]
        if vault:
            crown["pinna"]["vault"] = True
        if caps:
            crown["pinna"]["caps"] = [p.ends for p in plans]
        if taper:
            crown["pinna"]["taper"] = tapers
        for plan, (entry, updated) in zip(plans, registrations, strict=True):
            plan.record["seat_input"] = entry["root_positions"][:8]
            entry["root_positions"] = updated
            if caps:
                entry["lower_bridge_root_position"] = (
                    before[plan.root[0]] + [0, 0, 0.021]
                ).tolist()
    return directions
