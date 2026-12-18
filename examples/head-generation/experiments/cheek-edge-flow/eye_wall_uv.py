"""Parametrize the extruded eye walls that the frontal projection collapses."""


def _wall_ribbon(faces, station, xyz):
    """Unroll each flat-color lash by physical arc length, with one seam per cycle."""
    from collections import defaultdict
    from itertools import pairwise

    import numpy as np

    graph = defaultdict(set)
    for tri in faces:
        a, b = sorted({station[i] for i in tri})
        graph[a].add(b)
        graph[b].add(a)
    if any(len(n) > 2 for n in graph.values()):
        raise ValueError("Branched wall")
    remaining = set(graph)
    result = {}
    while remaining:
        start = min(remaining, key=lambda i: (len(graph[i]), i))
        path = [start]
        while True:
            i = path[-1]
            remaining.discard(i)
            options = graph[i] - set(path[-2:-1])
            if not options:
                break
            j = min(options)
            path.append(j)
            if j == start:
                break
        d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(xyz[path], axis=0), axis=1))]
        # Match the authored flat-swatch mapping (0.07 over 350 mm).
        # Filling the entire island for tiny walls draws in adjacent mip colors.
        v = 0.945 + 0.2 * (d - 0.5 * d[-1])
        if v.min() < 0.91 or v.max() > 0.98:
            raise ValueError("Flat wall exceeds swatch")
        for j, (a, b) in enumerate(pairwise(path)):
            result[tuple(sorted((a, b)))] = {a: v[j], b: v[j + 1]}
    return result


def unfold_eye_walls(mesh, ordinals):
    import numpy as np

    allowed = (
        "Expanding recessed eye pocket ",
        "Upper lash ",
        "Inner forked lash blade ",
        "Upper swept lash tuft ",
        "Attached outer lash wing ",
        "Outer lateral eye liner ",
        "Outer companion lash ",
        "Lower outer lash tuft ",
        "Embedded lateral child ",
    )
    tags = {tag for name, tag in ordinals.items() if name.startswith(allowed)}
    regions = mesh.attributes["NormalRegion"].data
    xyz = np.array([tuple(v.co) for v in mesh.vertices])
    layer = mesh.uv_layers["UVMap"].data
    uv = np.array([tuple(item.uv) for item in layer])
    uv[:, 1] = 1 - uv[:, 1]
    walls = []
    station = {}
    depth = {}
    for f in mesh.polygons:
        if regions[f.index].value % 1000 not in tags:
            continue
        ids = list(f.vertices)
        loops = list(f.loop_indices)
        for k in range(3):
            if not np.array_equal(uv[loops[k]], uv[loops[k - 1]]):
                continue
            a, b = sorted([ids[k], ids[k - 1]], key=lambda j: xyz[j, 1])
            if not np.array_equal(xyz[a, ::2], xyz[b, ::2]) or xyz[b, 1] <= xyz[a, 1]:
                raise ValueError("Collapsed UV is not an extrusion")
            half = (xyz[b, 1] - xyz[a, 1]) / 2
            for i, side in [(a, -half), (b, half)]:
                if station.setdefault(i, a) != a or depth.setdefault(i, side) != side:
                    raise ValueError("Ambiguous wall depth")
            v = uv[loops[k], 1]
            if 0.405 < v < 0.495:
                kind = "pocket"
            elif 0.86 < v < 0.89:
                kind = "ink"
            elif 0.9 < v < 1:
                kind = "flat"
            else:
                raise ValueError("Unknown eye atlas island")
            walls.append((kind, ids, loops))
            break
    for _, ids, _ in walls:
        for i in ids:
            station.setdefault(i, i)
            depth.setdefault(i, 0)
    ribbons = _wall_ribbon(
        [ids for kind, ids, _ in walls if kind == "flat"], station, xyz
    )
    counts = {"flat": 0, "ink": 0, "pocket": 0}
    for kind, ids, loops in walls:
        counts[kind] += 1
        edge = tuple(sorted({station[i] for i in ids}))
        for i, l in zip(ids, loops, strict=True):
            u, v = uv[l]
            side = depth[i]
            if kind == "pocket":
                # Inset only the back edge within the painted sclera.
                if side > 0:
                    u, v = np.array([u, v]) + ([0.775, 0.45] - np.array([u, v])) / 256
            elif kind == "ink":
                # Preserve U exactly: it drives the black-to-plum gradient.
                v += (0.02 / 0.35) * side
            else:
                # The atlas is twice as wide as it is high.
                u += 0.1 * side
                v = ribbons[edge][station[i]]
            layer[l].uv = (u, 1 - v)
        a, b, c = np.array([tuple(layer[l].uv) for l in loops])
        if abs(np.linalg.det([b - a, c - a])) < 1e-10:
            raise ValueError("Collapsed eye wall after unfold")
    if min(counts.values()) == 0:
        raise ValueError("Missing eye wall domain")
    return counts
