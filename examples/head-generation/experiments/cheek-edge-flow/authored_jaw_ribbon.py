"""Build two indexed quad strips on the *unsubdivided* chin template."""

import itertools


def build_jaw_ribbon(vertices, front, underside, cheek, rows, outer, following):
    from collections import Counter

    from mathutils import Vector

    if len(outer) != 5 or [len(r) for r in rows] != [5] * 5:
        raise ValueError("This experimental return needs the 5-by-5 lower template")
    # Do not pass an edge loop through the eye. Terminate the two new rows
    # against successive segments of the existing front lattice instead.
    a, b, c = rows[0], rows[2], rows[4]
    mid = rows[3][-1]
    if a[-1] != outer[0] or len(vertices) != c[-1] + 1:
        raise ValueError("Unexpected chin assembly order")
    added = len(vertices)
    grid = [a + outer[1:3], b + [mid, outer[3]], c + [added, outer[4]]]
    original = [Vector(v) for v in vertices]
    p = original.copy()
    # Insert a true exterior station opposite the last support span. Use
    # incoming/outgoing unit tangents, not a collinear edge subdivision.
    u, v, w, end = (p[k] for k in (c[-2], c[-1], outer[4], following))
    if not any({outer[4], following} <= set(cell) for cell in front):
        raise ValueError("Missing continuation into the ear collar")
    chord = w - v
    left = ((v - u).normalized() + chord.normalized()).normalized()
    right = (chord.normalized() + (end - w).normalized()).normalized()
    p.append(v.lerp(w, 0.5) + (left - right) * (chord.length / 8))

    # Front rows 2 and 3 formerly stretched straight through the side
    # patch. Give the support line depth of its own between front and rim.
    for index, share in ((outer[2], 0.58), (outer[3], 0.31)):
        q = p[index].copy()
        q.y += share * (p[outer[1]].y - q.y)
        p[index] = q
    q = p[b[-1]].copy()
    q.x = (p[b[-2]].x + p[outer[1]].x) / 2
    q.y = p[b[-2]].y + 0.14 * (p[outer[3]].y - p[b[-2]].y)
    q.z = (p[b[-1]].z + p[outer[1]].z) / 2
    p[b[-1]] = q
    p[mid] = (q.lerp(p[outer[3]], 0.41) + p[outer[1]].lerp(p[added], 0.42)) / 2

    def edges(fs):
        uses = Counter((i, j) for f in fs for i, j in zip(f, f[1:] + f[:1]))
        if any(n != 1 for n in uses.values()):
            raise ValueError("Duplicate directed edge")
        return {(i, j) for i, j in uses if (j, i) not in uses}

    strips = [
        (near[j + 1], near[j], far[j], far[j + 1])
        for near, far in itertools.pairwise(grid)
        for j in range(len(near) - 1)
    ]
    boundary = edges(underside + cheek)
    boundary.remove((c[-1], outer[4]))
    boundary.update(((c[-1], added), (added, outer[4])))
    if edges(strips) != boundary:
        raise ValueError("Ribbon changes the directed collar or chin fold")
    edges(front + strips)
    unchanged, changed = [], []
    old = set(underside + cheek)
    for cell in strips:
        (unchanged if cell in old else changed).append(cell)
    worst = 1.0
    for cell in changed:
        corners = [p[i] for i in cell]
        sides = [j - i for i, j in zip(corners, corners[1:] + corners[:1])]
        normals = [u.cross(v) for u, v in zip(sides, sides[1:] + sides[:1])]
        axis = sum(normals, Vector()).normalized()
        worst = min(worst, *(n.normalized().dot(axis) for n in normals))
        if worst < 0.1 or min(s.length for s in sides) < 0.003:
            raise ValueError(f"Folded or compressed return: {cell}, {worst:.5f}")
    # The adjacent front strip remains forward-facing under both diagonals.
    for cell in front:
        if not set(cell).intersection(outer[2:4]):
            continue
        for j in range(len(cell)):
            ids = cell[j:] + cell[:j]
            i, k, l = ids[:3]
            n = (p[k] - p[i]).cross(p[l] - p[i])
            ref = (original[k] - original[i]).cross(original[l] - original[i])
            if n.dot(ref) <= 0:
                raise ValueError(f"Front triangle reversed at {ids}")
    vertices[:] = [
        tuple(v) if i >= len(original) or v != original[i] else vertices[i]
        for i, v in enumerate(p)
    ]
    return (
        unchanged,
        changed,
        {
            "layout": "two_lane_return",
            "grid": grid,
            "new_quads": len(changed),
            "min_corner_cosine": worst,
            "gap_mm": 1000 * chord.length,
            "split_mm": [1000 * (p[added] - s).length for s in (v, w)],
        },
    )
