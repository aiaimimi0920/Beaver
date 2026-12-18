"""Opt-in transverse chin/cheek lattice, before compaction and subdivision."""


def _section_boundary(faces):
    from collections import Counter

    uses = Counter((i, j) for f in faces for i, j in zip(f, f[1:] + f[:1]))
    if any(n != 1 or i == j for (i, j), n in uses.items()):
        raise ValueError("Invalid directed incidence in section lattice")
    return {(i, j) for i, j in uses if (j, i) not in uses}


def build_section_lattice(
    vertices, front, underside, cheek, rows, outer, *, anterior, field=False
):
    from itertools import pairwise

    from mathutils import Vector

    if len(outer) != 5 or [len(r) for r in rows] != [5] * 5:
        raise ValueError("Expected sparse five-station chin")
    _, shoulder, turn, high, root = outer
    inner, edge = rows[2][-2:]
    heel = rows[3][-1]

    # Walk the *authored* flank, not the triangles of a preview. The sparse
    # lower rows and full lip row do not have the same column stride.
    def preceding(i, j):
        hits = [
            f[f.index(i) - 1]
            for f in front
            if i in f and j in f and f[(f.index(i) + 1) % len(f)] == j
        ]
        if len(hits) != 1:
            raise ValueError(f"Expected single front span {i} -> {j}")
        return hits[0]

    low = preceding(shoulder, turn)
    lip = preceding(turn, high)
    mid = preceding(turn, lip)
    # The short transition triangle returns to the last inner cheek column.
    cap = preceding(lip, high)
    old_front = [(low, shoulder, turn, mid), (turn, high, lip), (lip, high, root, cap)]
    links = [f for f in front if len(f) == 4 and {mid, turn, lip} <= set(f)]
    if len(links) != 1:
        raise ValueError("Missing connection to the sparse lower cheek")
    (bridge,) = set(links[0]) - {mid, turn, lip}
    old_front.append((mid, turn, lip, bridge))
    old_side = [(inner, edge, turn, shoulder), (edge, heel, high, turn)]
    old = front + underside + cheek
    remove = {frozenset(f) for f in old_front + old_side}

    def retained(fs):
        return [f for f in fs if frozenset(f) not in remove]

    if len(old) - len(retained(old)) != len(remove):
        raise ValueError("Unexpected lower cheek connectivity")
    if field:
        # Unroll the whole fan into a rectangle. Its low and high sides
        # have the same station count, but previously met at a valence-6 pole.
        inner_low = preceding(low, mid)
        inner_mid = preceding(inner_low, low)
        inner_high = preceding(inner_mid, mid)
        crest = preceding(inner_high, inner_mid)
        wave = preceding(crest, mid)
        if preceding(wave, mid) != bridge:
            raise ValueError("Unexpected transition at the upper cheek")
        domain = [f for f in front if mid in f]
        if sorted(map(len, domain)) != [3, 3, 4, 4, 4, 4]:
            raise ValueError("Expected a complete six-face fan")
        p = [Vector(v) for v in vertices]
        support = len(p)
        p.append((p[shoulder] + p[lip] + p[wave]) / 3)
        grid = [
            [inner_low, inner_mid, inner_high],
            [low, mid, crest],
            [shoulder, support, wave],
            [turn, lip, bridge],
        ]
        cells = [
            (a[k], b[k], b[k + 1], a[k + 1])
            for a, b in pairwise(grid)
            for k in range(2)
        ]
        if _section_boundary(domain) != _section_boundary(cells):
            raise ValueError("Field must preserve the oriented cage boundary")
        result = _section_receipt(p, cells, grid, "field")
        vertices.append(tuple(p[-1]))
        return [f for f in front if mid not in f] + cells, underside, cheek, result
    if anterior:
        return _front_section(
            vertices, front, underside, cheek, low, shoulder, mid, turn, bridge, lip
        )
    p = [Vector(v) for v in vertices]

    def append(v):
        p.append(v)
        return len(p) - 1

    # Interpolate a section with unit tangents at each end. Scale handles
    # by the local span, not by the width of the entire head.
    def section(i, j, prev, after, t):
        chord = p[j] - p[i]
        start = (chord.normalized() + (p[i] - p[prev]).normalized()).normalized()
        end = (chord.normalized() + (p[after] - p[j]).normalized()).normalized()
        return p[i].lerp(p[j], t * t * (3 - 2 * t)) + ((1 - t) * start - t * end) * (
            chord.length * t * (1 - t)
        )

    far = append(section(lip, high, bridge, root, 0.5))
    # The rail bows outwards before it joins the underside. A tangent
    # derived from the open lower boundary would turn back into this cell.
    near = append(p[shoulder].lerp(p[heel], 0.5).lerp(p[edge].lerp(p[turn], 0.65), 0.5))
    # Fit the middle rail to both neighboring sections. Do not copy their
    # depth parameter: the shoulder and ear have different backward travel.
    p[turn] = p[turn].lerp(p[near].lerp(p[far], 0.5), 0.5)
    t = ((p[shoulder].y + p[lip].y) * 0.5 - p[mid].y) / (p[turn].y - p[mid].y)
    if not 0.2 < t < 0.8:
        raise ValueError("No room for an interior cheek section")
    (incoming,) = [
        f[(f.index(mid) + 1) % len(f)]
        for f in front
        if mid in f and f[f.index(mid) - 1] == low
    ]
    support = append(section(mid, turn, incoming, high, t))
    grid = [[low, mid, bridge], [shoulder, support, lip], [near, turn, far]]
    band = [
        (a[k], b[k], b[k + 1], a[k + 1]) for a, b in pairwise(grid) for k in range(2)
    ]
    top = [(lip, far, cap), (far, high, root, cap)]
    side = [
        (inner, edge, shoulder),
        (shoulder, edge, heel, near),
        (near, heel, turn),
        (turn, heel, high, far),
    ]
    new_front = retained(front) + band + top
    new_bottom = retained(underside)
    new_side = retained(cheek) + side
    if _section_boundary(old) != _section_boundary(new_front + new_bottom + new_side):
        raise ValueError("Section lattice changed the external collar")
    receipt = _section_receipt(p, band + top + side, grid, "extended")
    vertices[turn] = tuple(p[turn])
    vertices.extend(tuple(v) for v in p[len(vertices) :])
    return new_front, new_bottom, new_side, receipt


def _section_receipt(p, cells, grid, extent):
    from mathutils import Vector

    shortest = float("inf")
    worst = 1.0
    for f in cells:
        sides = [p[j] - p[i] for i, j in zip(f, f[1:] + f[:1])]
        normals = [a.cross(b) for a, b in zip(sides, sides[1:] + sides[:1])]
        axis = sum(normals, Vector()).normalized()
        shortest = min(shortest, *(s.length for s in sides))
        worst = min(worst, *(n.normalized().dot(axis) for n in normals))
        if shortest < 0.003 or worst <= 0.1:
            raise ValueError(
                f"Invalid cheek cell {f}: {shortest}, {worst}, {[tuple(p[i]) for i in f]}"
            )
    return {
        "layout": "section_lattice",
        "extent": extent,
        "grid": grid,
        "min_edge_mm": shortest * 1000,
        "min_corner_cosine": worst,
        "new_quads": sum(len(f) == 4 for f in cells),
    }


def _front_section(
    vertices, front, underside, cheek, low, shoulder, mid, turn, bridge, lip
):
    from mathutils import Vector

    p = [Vector(v) for v in vertices]
    # Interpolate through the two near rails, retaining the two old
    # sides into the posterior triangle and the complete underside.
    t = ((p[shoulder].y + p[lip].y) * 0.5 - p[mid].y) / (p[turn].y - p[mid].y)
    if not 0.2 < t < 0.8:
        raise ValueError("No room for an interior cheek section")
    cross = p[shoulder].lerp(p[lip], 0.5)
    start = p[low].lerp(p[bridge], 0.5)
    # Preserve the forward bow of the original front row, taper it to
    # zero at the rear junction. Lift the support off the closing chord.
    q = cross + (p[mid] - start) * (1 - t)
    q.y = cross.y - (cross.y - p[mid].y) * t
    s = len(p)
    p.append(q)
    grid = [[low, mid, bridge], [shoulder, s, lip], [turn]]
    cells = [(low, shoulder, s, mid), (mid, s, lip, bridge), (shoulder, turn, lip, s)]
    remove = [{low, shoulder, turn, mid}, {mid, turn, lip, bridge}]
    rebuilt = [f for f in front if set(f) not in remove] + cells
    if _section_boundary(front) != _section_boundary(rebuilt):
        raise ValueError("Changed anterior patch boundary")
    receipt = _section_receipt(p, cells, grid, "anterior")
    vertices.append(tuple(q))
    return rebuilt, underside, cheek, receipt
