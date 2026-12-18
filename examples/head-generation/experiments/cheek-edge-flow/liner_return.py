"""Rebuild side ink as a single projected sheet with a matched return."""


def assemble_liner_return(mesh):
    from itertools import pairwise

    regions = mesh.attributes["NormalRegion"].data
    result = {}
    for tag, side in [(25, -1), (42, 1)]:
        masks = {
            p.index: list(p.vertices)
            for p in mesh.polygons
            if regions[p.index].value % 1000 == tag
        }
        ids = sorted({i for face in masks.values() for i in face})
        if len(ids) != 109 or len(masks) != 214:
            raise ValueError("Unexpected liner topology")
        rings = [[mesh.vertices[j] for j in ids[i : i + 6]] for i in range(0, 108, 6)]
        if rings[0][1].co.x * side <= 0 or any(
            a[1].co.z <= b[1].co.z for a, b in pairwise(rings)
        ):
            raise ValueError("Unexpected liner station order")
        fit_liner_return(rings, side)
        areas = []
        for index, face in masks.items():
            lane = regions[index].value // 1000
            if lane in (2, 3, 5, 6):
                a, b, c = [mesh.vertices[j].co for j in face]
                areas.append((b - a).cross(c - a).y * (1 if lane > 4 else -1))
        if min(areas) <= 0:
            raise ValueError("Folded liner sheet")
        result[str(side)] = min(areas)
    mesh.update()
    return result


def fit_liner_return(rings, side):
    import math

    # End the transition at the first lower-rim station past the upper join.
    # This shape is for the current wing attachment, not a generic eye preset.
    end = 7
    depth = rings[0][0].co.y - rings[0][1].co.y
    if not 0.00013 < depth < 0.00015:
        raise ValueError("Unexpected liner root thickness")
    start, stop = rings[0][1].co.x, rings[end][1].co.x
    for i, ring in enumerate(rings[1:], 1):
        inside, ridge, outside = ring[1:4]
        if i < end:
            # The wing tangent starts nearly parallel to the rim. Make room
            # for the fold before turning back in towards the lower lash.
            t = i / end
            bow = math.sin(math.pi * t)
            inside.co.x = start + (stop - start) * t * (1.4 * t - 0.4)
            inside.co.z += 0.00072 * bow**2
            outside.co.x += side * 0.00093 * bow
            ridge.co = inside.co.lerp(outside.co, 0.47)
            ridge.co.z += 0.00045 * t * bow**2
            ridge.co.y -= 0.00085 - 0.00044 * t

        # Rotating the local extrusion with the skin normal can place the
        # back in front of the ink. Use one extrusion direction throughout.
        # Identical XZ also gives identical closure at the two ends of a rib.
        for back, front in ((0, 1), (5, 2), (4, 3)):
            ring[back].co = ring[front].co.copy()
            ring[back].co.y += depth
