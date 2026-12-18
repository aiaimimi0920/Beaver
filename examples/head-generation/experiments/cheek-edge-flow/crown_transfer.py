"""One retirement pass before custom-normal encoding and shape-key creation."""


def compact_crown(
    data,
    bands,
    corners,
    offsets,
    faceuv,
    network,
    steps,
    bridge=None,
    sole=None,
    fan=None,
):
    """Keep earlier reports in planning space. Emit a distinct final topology."""
    import bmesh
    import numpy as np

    graph, domain, solve, install, solver, decode, quantize = steps
    layout, project = solver[:2]
    bm = bmesh.new()
    try:
        if data.shape_keys:
            raise ValueError("Crown must precede expression keys")
        bm.from_mesh(data)
        vertices = list(bm.verts)
        region = bm.faces.layers.int["NormalRegion"]
        delta = bm.verts.layers.float_vector["MouthOpenDelta"]
        layers = list(bm.loops.layers.uv.values())
        uv2 = [layer.name for layer in layers].index("UV2")
        points = np.array([v.co[:] for v in vertices]) * 1000
        skin = np.array(
            [[v.index for v in f.verts] for f in bm.faces if f[region] in (1, 2)]
        )
        cells, hard = bands["cells"], set(bands["hard"])
        paths, _ = network(cells, hard)
        _, incidence = graph(skin.tolist(), cells)
        charts = [
            domain(points, skin, cells, paths, hard, incidence, side)
            for side in (-1, 1)
        ]
        source = charts[1]
        fitted, triangles, cost, count = solve(
            points, skin, cells, hard, source, network, solver
        )
        master = np.r_[source.rim, source.body[: len(fitted)]]
        original = {
            tuple(face.vertices): [corners[i] for i in face.loop_indices]
            for face in data.polygons
        }
        if len(original) != len(data.polygons):
            raise ValueError("Ambiguous face normals")
        # A dense export already includes the fan-space encoding. Sample
        # that field for new points only; re-encoding boundary normals would
        # perturb unaffected faces on the far side of the border.
        encoded = decode(data, corners)
        decoded = {
            tuple(face.vertices): encoded[list(face.loop_indices)]
            for face in data.polygons
        }
        retire, panels = set(), []
        installed = {}

        def paint(
            before, target, inside, rim, xyz, donors=None, blend=None, speech=None
        ):
            # Copy the authored split field on this half only. Never average
            # through the center crease or inherit a recycled slot's normal.
            normals, field = {}, {}
            for tri in before:
                for i, n in zip(tri, original[tuple(tri)], strict=True):
                    value = np.asarray(n[:])
                    if np.linalg.norm(normals.setdefault(i, value) - value) > 1e-6:
                        raise ValueError("Split inside a crown normal chart")
                for i, n in zip(tri, decoded[tuple(tri)], strict=True):
                    if np.max(abs(field.get(i, n) - n)) > 0.00015:
                        raise ValueError("Split in the encoded forehead chart")
                    field[i] = n

            def transfer(uv, src):
                coords = (xyz / 1000).astype(np.float32)
                if not len(inside):
                    return coords, coords, ()
                if donors is None:
                    hits, w = project(points, src, coords.astype(float) * 1000)
                    samples, weights = project(points, src, xyz)
                    motion = np.zeros_like(coords)
                else:
                    samples = hits = donors
                    weights = w = blend
                    raw = np.array(
                        [[vertices[i][delta][:] for i in row] for row in hits]
                    )
                    motion = np.einsum("ni,nij->nj", w, raw)
                    if speech is not None:
                        motion = speech(
                            coords, motion, target, lambda i: vertices[i][delta][:]
                        )
                shaded = np.array([[field[i] for i in row] for row in hits])
                new = np.einsum("ni,nij->nj", w, shaded)
                new /= np.linalg.norm(new, axis=1, keepdims=True)
                normals.update(zip(inside, new, strict=True))
                maps = np.array([[uv[i] for i in row] for row in samples])
                maps = np.einsum("ni,nijk->njk", weights, maps)
                maps[:, uv2] = [
                    faceuv(float(x), float(z) + 0.021) for x, _, z in coords
                ]
                return coords, motion, maps

            install(
                bm,
                vertices,
                region,
                delta,
                layers,
                before,
                target,
                inside,
                rim,
                transfer,
                retire=retire,
                keep_matching=speech is not None,
            )
            # The installer may reverse a whole disk to match its rim.
            # A concave exterior half-cell can have three rim vertices:
            # only actual installed triangles own these split normals.
            for tri in target:
                key = frozenset(tri)
                if key in installed:
                    raise ValueError("Duplicate crown triangle")
                installed[key] = normals

        for chart in charts:
            rails, grid, tips = layout(chart)
            inside = rails[:, 1:-1].ravel()
            ids = np.r_[chart.rim, inside]
            mirror = [chart.side, 1, 1]
            if (
                np.linalg.norm(
                    points[source.rim] * mirror - points[chart.rim], axis=1
                ).max()
                > 0.02
                or set(chart.body) & (set(offsets) | hard)
                or any(vertices[i][delta].length for i in np.unique(chart.source))
            ):
                raise ValueError("Crown overlaps a moving or unmatched feature")
            perm = np.full(len(points), -1)
            perm[master] = ids
            target = perm[triangles][:, :: chart.side]
            paint(chart.source, target, inside, chart.rim, fitted * mirror)
            panels.append(
                {
                    "side": chart.side,
                    "source_inside": chart.body.tolist(),
                    "removed_cells": chart.removed.tolist(),
                    "rim": chart.rim,
                    "rails": rails,
                    "cells": grid,
                    "tips": tips,
                }
            )

        if len(retire) != 138:
            raise ValueError("Incomplete crown compaction")
        removed = [i for row in panels for i in row["removed_cells"]]
        kept = np.delete(cells, removed, axis=0)
        jaw = []
        if bridge:
            kept, jaw = bridge(points, skin, bands, kept, offsets, network, paint)
            if len(retire) != 140 or len(jaw) != 2:
                raise ValueError("Incomplete jaw compaction")
        underside = []
        if sole:
            join, trace, sectors, controls, material = sole

            def write_sole(before, target, inside, drop, rim, tags):
                from itertools import pairwise

                transfer = material(
                    before,
                    target,
                    inside,
                    tags,
                    controls(inside, drop, rim),
                    points,
                    original,
                    decoded,
                    vertices,
                    delta,
                    uv2,
                    faceuv,
                    installed,
                )
                install(
                    bm,
                    vertices,
                    region,
                    delta,
                    layers,
                    before,
                    target,
                    inside,
                    rim,
                    transfer,
                    retire=retire,
                    sectors=tags,
                )
                # These two old fans are still distinct even when their
                # normals fall below Blender's automatic splitting angle.
                # Preserve their three shared cuts, not an atlas seam.
                chain = [rim[0], inside[0], inside[1], inside[4]]
                for i, j in pairwise(chain):
                    edge = bm.edges.get((vertices[i], vertices[j]))
                    if edge is None or {f[region] for f in edge.link_faces} != {1, 2}:
                        raise ValueError("Lost chin shading boundary")
                    edge.smooth = False

            kept, underside = join(
                points, skin, bands, kept, offsets, network, write_sole, trace, sectors
            )
            if len(retire) != 150 or len(underside) != 2:
                raise ValueError("Incomplete chin compaction")
        returns = []
        if fan:
            kept, returns = fan(points, skin, bands, kept, offsets, network, paint)
            if len(retire) != 150 or len(returns) != 2:
                raise ValueError("Chin fan must reuse both interior samples")
        result = []
        order = []
        for face in bm.faces:
            row = tuple(v.index for v in face.verts)
            order.append(row)
            normals = installed.pop(frozenset(row), None)
            if normals is None:
                result.extend(original[row])
            else:
                result.extend(tuple(normals[i]) for i in row)
        if installed:
            raise ValueError("Crown normal assignment missed a face")
        # At the one open rim edge below each ear the normal encoding
        # depends on both sides of the jaw. Preserve its decoded direction
        # on the whole unsplit fan, including the underside outside this disk.
        for panel in jaw:
            pin = panel["rim"][5]
            fan = encoded[
                [loop.index for loop in data.loops if loop.vertex_index == pin]
            ]
            if len(fan) != 4 or np.ptp(fan, axis=0).max() > 0.00015:
                raise ValueError("Split normal on the jaw bridge rim")
            for k in np.flatnonzero(np.ravel(order) == pin):
                result[k] = tuple(fan[0])
        # Every deleted slot was strictly interior. Remap everything once
        # and verify Blender's actual loop order before encoding normals.
        for i in sorted(retire):
            if vertices[i].link_edges or vertices[i].link_faces:
                raise ValueError("Crown retirement would remove a live edge")
            bm.verts.remove(vertices[i])
        bm.verts.index_update()
        index = np.array(
            [v.index if i not in retire else -1 for i, v in enumerate(vertices)]
        )
        if not np.array_equal(index[index >= 0], np.arange(len(bm.verts))):
            raise ValueError("Unexpected crown vertex permutation")
        bm.to_mesh(data)
        data.update()
        if not np.array_equal(index[order], [tuple(f.vertices) for f in data.polygons]):
            raise ValueError("Crown changed corner order")
    finally:
        bm.free()

    final = index[kept].tolist()
    for row in panels:
        for key in ("rim", "rails", "cells", "tips"):
            row[key] = index[row[key]].tolist()
        final.extend(row["cells"])
    anchors = sorted(index[list(hard)].tolist())
    through, coupled = network(final, set(anchors))
    if -1 in anchors or np.min(final) < 0:
        raise ValueError("Crown removed a live surface station")
    active = np.array([row["rails"] for row in panels])[:, :, 1:-1].ravel()
    for row in jaw:
        for key in ("rim", "inside", "split"):
            row[key] = index[row[key]].tolist()
        active = np.r_[active, row["inside"], row["rim"][5]]
    for row in underside:
        for key in ("rim", "inside", "cells"):
            row[key] = index[row[key]].tolist()
        # The first two stations deliberately have two normal fans.
        active = np.r_[active, row["inside"][2:]]
    for row in returns:
        for key in ("rim", "inside", "cells"):
            row[key] = index[row[key]].tolist()
        active = np.r_[active, row["inside"]]
    result, shading = quantize(
        result, index[order], active, lambda directions: decode(data, directions)
    )
    mapped = {int(index[i]): value for i, value in offsets.items()}
    receipt = {
        "index_space": "surface_bands, source_inside, removed_cells and retired precede compaction; all other crown IDs are final",
        "source_vertices": len(index),
        "retired": sorted(map(int, retire)),
        "panels": panels,
        **({"jaw_bridge": jaw} if jaw else {}),
        **({"chin_sole": underside} if underside else {}),
        **({"chin_fan": returns} if returns else {}),
        "shading": shading,
        "cost": cost,
        "steps": count,
        "cells": final,
        "hard": anchors,
        "paths": len(through),
        "coupled": len(coupled),
    }
    return result, mapped, receipt
