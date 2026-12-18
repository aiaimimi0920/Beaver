"""Three-way skin release at the two sealed ends of the lip contour."""


def commissure_rim(cells, lip, points, motion, side):
    """Trace both sectors from the seam extremum, independently of mesh order."""
    tip = max(lip, key=lambda i: side * points[i, 0])
    removed = [(i, q) for i, q in enumerate(cells) if tip in q]
    if len(removed) != 2:
        raise ValueError("Expected two original lip sectors")
    (hub,) = (set(removed[0][1]) & set(removed[1][1])) - {tip}
    lobes = []
    for _, q in removed:
        (seam,) = (set(q) & lip) - {tip}
        (wing,) = set(q) - {tip, seam, hub}
        if q[(q.index(tip) + 2) % 4] != wing:
            raise ValueError("Invalid commissure sector")
        lobes.append((seam, wing))
    (lower, below), (upper, above) = sorted(lobes, key=lambda pair: motion[pair[0], 2])
    if not motion[lower, 2] < motion[tip, 2] < motion[upper, 2]:
        raise ValueError("No differential opening at the lip tip")
    return [tip, lower, below, hub, above, upper], removed


def commissure_fan(positions, displacements, uv):
    """Use affine stencils in a local four-point frame; no absolute coordinates."""
    import numpy as np

    # Triangle strips across the two old sectors carried almost 360 degrees
    # at a single lip tip. Leave the two triangles touching the seal intact.
    # Split the interior fan into a lower, central and upper path and end the
    # extra directions at the flanking five-valent junctions.
    cells = [[0, 1, 2, 6], [6, 2, 3, 8], [0, 6, 8, 7], [0, 7, 4, 5], [7, 8, 3, 4]]

    def offsets(field, coefficients):
        tip, low, high, hub = field[[0, 2, 4, 3]]
        frame = np.stack([low - tip, high - tip, hub - tip])
        return tip + np.tensordot(coefficients, frame, axes=1)

    # Separate rest and speech handles: the former fair the diagonal hinges;
    # making them identical compresses the upper sector at full jaw opening.
    # All four stencils use the original hub. Moving the hub first would
    # compress the new center-to-hub edge and pinch the upper open sector.
    p = positions.copy()
    p[3] = offsets(positions, [0.31741, 0.09522, 0.56794])
    inner = offsets(
        positions,
        [
            [0.33843, -0.01958, 0.21208],
            [0.00719, 0.32750, 0.15231],
            [0.13410, 0.13813, 0.28309],
        ],
    )
    move = offsets(
        displacements,
        [
            [0.41611, 0.03411, 0.02657],
            [0.06797, 0.22287, 0.17358],
            [0.15129, 0.22060, 0.17182],
        ],
    )
    # Positive interior blends on each chart, including the inactive mask.
    maps = offsets(uv, [[0.38, 0, 0.26], [0, 0.38, 0.26], [0, 0, 0.68]])
    return (
        cells,
        np.vstack((p, inner)),
        np.vstack((displacements, move)),
        np.concatenate((uv, maps)),
    )


def release_commissures(bm, bands, region, delta, layers):
    import numpy as np

    vertices = list(bm.verts)
    points = np.array([v.co[:] for v in vertices])
    motion = np.array([v[delta][:] for v in vertices])
    lip = {v.index for v in vertices if {f[region] for f in v.link_faces} == {1, 10}}
    if len(lip) != 60 or not lip <= set(bands["hard"]):
        raise ValueError("Expected the protected oral collar")
    cells = bands["cells"]
    plans = []
    retired = set()
    for side in (-1, 1):
        ids, removed = commissure_rim(cells, lip, points, motion, side)
        if not set(ids[2:5]) <= set(bands["free"]):
            raise ValueError("Commissure enters a protected chart")
        verts = [vertices[i] for i in ids]
        src = sorted(
            (f for f in verts[0].link_faces if set(f.verts) <= set(verts)),
            key=lambda f: f.index,
        )
        if len(src) != 4 or any(f[region] != 1 for f in src):
            raise ValueError("Unexpected commissure footprint")
        edge = bm.edges.get((verts[0], verts[3]))
        crease = bm.edges.layers.float.get("crease_edge")
        if (
            not edge
            or not edge.is_manifold
            or not edge.smooth
            or edge.seam
            or (crease and edge[crease])
        ):
            raise ValueError("Protected commissure diagonal")
        bridge = list(edge.link_faces)
        if not set(bridge) <= set(src):
            raise ValueError("Lip sector diagonal changed")
        uv = {}
        for f in src:
            for loop in f.loops:
                row = np.array([loop[layer].uv[:] for layer in layers])
                if not np.array_equal(uv.setdefault(loop.vert, row), row):
                    raise ValueError("Commissure spans a split UV")
        grid, p, move, maps = commissure_fan(
            points[ids], motion[ids], np.array([uv[v] for v in verts])
        )
        before = [[f[region], *(v.index for v in f.verts)] for f in src]
        reverse = any(
            a == ids[1] and b == ids[0]
            for _, *face in before
            for a, b in zip(face, face[1:] + face[:1])
        )
        ((mat, smooth),) = {(f.material_index, f.smooth) for f in src}
        for f in bridge:
            bm.faces.remove(f)
        bm.edges.remove(edge)
        verts[3].co = p[3]
        for j in range(6, 9):
            v = bm.verts.new(p[j], verts[3])
            v[delta] = move[j]
            verts.append(v)
            uv[v] = maps[j]
        bm.verts.index_update()
        nodes = [v.index for v in verts]
        for a, b, c, d in grid:
            for tri in ((a, b, c), (a, c, d)):
                if 1 in tri or 5 in tri:
                    continue
                f = bm.faces.new([verts[j] for j in (tri[::-1] if reverse else tri)])
                f[region], f.material_index, f.smooth = 1, mat, smooth
                for loop in f.loops:
                    for layer, value in zip(layers, uv[loop.vert], strict=True):
                        loop[layer].uv = value
        added = [[nodes[i] for i in q] for q in grid]
        plans.append(
            {
                "side": side,
                "nodes": nodes,
                "source": before,
                "removed": removed,
                "cells": added,
            }
        )
        retired.update(i for i, _ in removed)
    cells[:] = [q for i, q in enumerate(cells) if i not in retired]
    cells.extend(q for plan in plans for q in plan["cells"])
    bands["commissures"] = plans
