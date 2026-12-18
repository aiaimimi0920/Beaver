"""Join the compact forehead to the lateral flow, before the expression keys."""


def return_wedge(panel, skin, pieces, incidence, hard):
    """Walk the actual nine-edge disk, beginning on the last four forehead rows."""
    from itertools import pairwise

    import numpy as np

    side = panel["side"]
    start = [row[-1] for row in panel["rails"][-4:]]
    if side not in (-1, 1) or len(set(start)) != 4 or not hard.issuperset(start):
        raise ValueError("Missing temple fold")
    edge = frozenset(start[:2])
    (piece,) = [p for p in pieces if len(p) == 9 and p & incidence[edge]]
    source = skin[sorted(piece)]
    lines = [(a, b) for row in source[:, ::-side] for a, b in pairwise([*row, row[0]])]
    boundary = set(lines) - {(b, a) for a, b in lines}
    follow = dict(boundary)
    if (
        len(set(lines)) != 27
        or len(boundary) != 9
        or len(follow) != 9
        or set(follow) != set(follow.values())
    ):
        raise ValueError("Broken temple rim")
    rim = [start[0]]
    for _ in range(8):
        rim.append(follow[rim[-1]])
    if len(set(rim)) != 9 or rim[:4] != start or follow[rim[-1]] != rim[0]:
        raise ValueError("Unexpected temple winding")
    open_edges = [
        i
        for i, pair in enumerate(pairwise([*rim, rim[0]]))
        if len(incidence[frozenset(pair)]) == 1
    ]
    if open_edges != [4, 5, 6] or hard.intersection(source.flat) != set(rim[:5]):
        raise ValueError("Changed temple seam or crown opening")
    (center,) = set(source.flat) - set(rim)
    local = np.array([*rim, center])
    # Both samples below use the original fan. A flipped source diagonal
    # changes the source surface even when the nine-edge boundary agrees.
    expected = local[
        [
            [3, 4, 5],
            [2, 3, 5],
            [5, 9, 2],
            [1, 2, 9],
            [9, 8, 1],
            [0, 1, 8],
            [9, 6, 7],
            [8, 9, 7],
            [9, 5, 6],
        ]
    ]
    if set(map(frozenset, source)) != set(map(frozenset, expected)):
        raise ValueError("Unexpected temple fan")
    return local, source


def return_layout(p, side):
    """Barycentric handles on two incident faces, not absolute vertex positions."""
    import numpy as np

    samples = np.array([[1, 2, 9], [5, 9, 2]])
    weights = np.array([[0.11, 0.14, 0.75], [0.37, 0.27, 0.36]])
    pos = np.einsum("ij,ijk->ik", weights, p[samples]).astype(np.float32)
    points = np.vstack([p[:9], pos])
    # Carry the two directions through 9. Stop at 10 (three-way), rather
    # than pairing across the pole or pretending the cap has four corners.
    cells = np.array(
        [[2, 3, 5, 10], [1, 2, 10, 9], [0, 1, 9, 8], [8, 9, 6, 7], [9, 10, 5, 6]]
    )
    triangles = cells[:, [1, 2, 3, 3, 0, 1]].reshape(-1, 3)
    target = np.vstack([triangles, [3, 4, 5]])
    norm = np.linalg.norm
    edges = points[np.roll(cells, -1, 1)] - points[cells]
    unit = edges / norm(edges, axis=2, keepdims=True)
    corners = np.cross(np.roll(unit, 1, 1), unit)
    axis = corners.mean(1, keepdims=True)
    clearance = (corners * axis).sum(2) / norm(axis, axis=2)
    a, b = np.diff(points[[[1, 9, 6], [8, 9, 10]]], axis=1).transpose(1, 0, 2)
    turn = np.degrees(np.arctan2(norm(np.cross(a, b), axis=1), (a * b).sum(1)))
    x, y = np.diff(points[target], axis=1).transpose(1, 0, 2)
    normals = np.cross(x, y)
    if not (
        (points[:, 0] * side > 0).all()
        and (normals @ normals.mean(0) > 0).all()
        and clearance.min() > 0.75
        and turn.max() < 11
    ):
        raise ValueError("Unstable temple return")
    return samples, weights, pos, cells[:, ::-side], target[:, ::-side]


def transfer_lateral_disks(data, corners, faceuv, steps, panels):
    """Rebuild two disks between normal fitting and key creation, without reindexing."""
    import bmesh
    import numpy as np

    install, decode, quantize = steps
    if data.shape_keys:
        raise ValueError("Lateral fit must precede expression keys")
    encoded = decode(data, corners)
    original = {tuple(f.vertices): list(f.loop_indices) for f in data.polygons}
    if len(original) != len(data.polygons):
        raise ValueError("Ambiguous temple normal source")
    bm = bmesh.new()
    try:
        bm.from_mesh(data)
        vertices = list(bm.verts)
        region = bm.faces.layers.int["NormalRegion"]
        delta = bm.verts.layers.float_vector["MouthOpenDelta"]
        layers = list(bm.loops.layers.uv.values())
        uv2 = [layer.name for layer in layers].index("UV2")
        skin = np.array(
            [[v.index for v in f.verts] for f in bm.faces if f[region] in (1, 2)]
        )
        active, installed = [], {}

        def write(source, target, inside, rim, hits, weights, pos):
            normals, field = {}, {}
            for row in source:
                for i, k in zip(row, original[tuple(row)], strict=True):
                    n, value = np.asarray(corners[k][:]), encoded[k]
                    if (
                        norm_diff(normals.setdefault(i, n), n) > 1e-6
                        or norm_diff(field.setdefault(i, value), value) > 0.00015
                    ):
                        raise ValueError("Split inside a temple normal chart")
            light = np.array([[field[i] for i in row] for row in hits])
            new = np.einsum("ij,ijk->ik", weights, light)
            new /= np.linalg.norm(new, axis=1, keepdims=True)
            normals.update(zip(inside, new, strict=True))

            def transfer(uv, _):
                maps = np.array([[uv[i] for i in row] for row in hits])
                maps = np.einsum("ij,ijkl->ikl", weights, maps)
                maps[:, uv2] = [faceuv(float(x), float(z) + 0.021) for x, _, z in pos]
                raw = np.array([[vertices[i][delta][:] for i in row] for row in hits])
                motion = np.einsum("ij,ijk->ik", weights, raw)
                if not np.array_equal((pos + motion).astype(np.float32), pos):
                    raise ValueError("Lateral chart enters the speaking mask")
                return pos, motion, maps

            install(
                bm,
                vertices,
                region,
                delta,
                layers,
                source,
                target,
                inside,
                rim,
                transfer,
            )
            for tri in target:
                installed[frozenset(tri)] = normals
            active.extend(inside.tolist())

        def norm_diff(a, b):
            return np.max(np.abs(a - b))

        reports = panels(skin, vertices, delta, write)
        if [p["side"] for p in reports] != [-1, 1]:
            raise ValueError("Missing or repeated lateral chart")
        order, result = [], []
        for face in bm.faces:
            row = tuple(v.index for v in face.verts)
            order.append(row)
            field = installed.pop(frozenset(row), None)
            if field is None:
                result.extend(corners[i] for i in original[row])
            else:
                result.extend(tuple(field[i]) for i in row)
        if installed or any(i != v.index for i, v in enumerate(vertices)):
            raise ValueError("Temple normal or vertex order mismatch")
        bm.to_mesh(data)
        data.update()
        if order != [tuple(f.vertices) for f in data.polygons]:
            raise ValueError("Temple return changed corner order")
    finally:
        bm.free()
    result, shading = quantize(
        result, order, active, lambda directions: decode(data, directions)
    )
    return result, shading, reports


def weave_temple_return(data, crown, corners, offsets, faceuv, network, steps):
    """Replace only the unpaired static triangles; do not remap any existing slot."""
    import numpy as np

    graph, *transfer = steps
    cells, hard = crown["cells"], set(crown["hard"])

    def panels(skin, vertices, delta, write):
        pieces, incidence = graph(skin.tolist(), cells)
        reports = []
        for panel in crown["panels"]:
            side = panel["side"]
            local, source = return_wedge(panel, skin, pieces, incidence, hard)
            if set(offsets).intersection(local) or any(
                vertices[i][delta].length for i in local
            ):
                raise ValueError("Moving temple fan")
            p = np.array([vertices[i].co[:] for i in local])
            samples, weights, pos, grid, tris = return_layout(p, side)
            ids = np.r_[local, len(vertices)]
            inside, rim = ids[9:], ids[:9]
            target, hits = ids[tris], ids[samples]
            write(source, target, inside, rim, hits, weights, pos)
            reports.append(
                {
                    "side": side,
                    "rim": rim.tolist(),
                    "inside": inside.tolist(),
                    "source": source.tolist(),
                    "cells": ids[grid].tolist(),
                    "tip": target[-1].tolist(),
                }
            )
        return reports

    result, shading, reports = transfer_lateral_disks(
        data, corners, faceuv, transfer, panels
    )
    cells.extend(q for report in reports for q in report["cells"])
    paths, coupled = network(cells, hard)
    if len(paths) != crown["paths"] + 4 or len(coupled) != crown["coupled"]:
        raise ValueError("Unexpected temple paths")
    crown.update(
        paths=len(paths),
        temple_return={"panels": reports, "shading": shading},
    )
    return result
