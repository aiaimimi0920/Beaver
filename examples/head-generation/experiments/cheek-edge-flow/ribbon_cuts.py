"""Triangulate the generated ribbons, preserving the folded main atlas beneath the jaw."""


def ribbon_cuts(points, plans, count, *, opened=None, subdivisions=()):
    from collections import defaultdict
    from itertools import pairwise

    import numpy as np

    def edges(row):
        return [frozenset(pair) for pair in pairwise([*row, row[0]])]

    def boundary(rows):
        directed = [(i, j) for row in rows.tolist() for i, j in pairwise(row + row[:1])]
        used = set(directed)
        if len(used) != len(directed):
            raise ValueError("Overlapping ribbon sectors")
        return used - {(b, a) for a, b in used}

    def perimeter(original):
        used = boundary(original)
        for line in subdivisions:
            for path in (line, line[::-1]):
                edge = path[0], path[-1]
                if edge in used:
                    used.remove(edge)
                    used.update(pairwise(path))
        return used

    spare = []
    for plan in plans:
        if plan.name != "mentum":
            plan.fold = []
        if plan.name == "mandible":
            a, b, c, d, e, g = plan.rows
            # The UV fold can run along an export diagonal. It must not
            # force a new pole in the continuous physical four-sided cage.
            plan.fold = [a[0], b[1], c[1], *d[1:5], *e[5:8], g[8]]
        fence = set(map(frozenset, pairwise(plan.fold)))

        def score(positions, cells):
            xyz = positions[cells[:, [[0, 1, 2], [2, 3, 0]]]]
            e = np.roll(xyz, 1, axis=2) - xyz
            area = np.linalg.norm(np.cross(e[:, :, 0], e[:, :, 1]), axis=2)
            return (area / (e * e).sum((2, 3))).min(1)

        def quality(cells, fence=fence):
            result = score(points, cells)
            if opened is not None:
                result = np.minimum(result, score(opened, cells))
            for k, row in enumerate(cells):
                if frozenset((row[0], row[2])) in fence:
                    result[k] += 1
            return result

        # Walk the wall from temple to jaw. Blender uses its first incident
        # loop to orient a closed normal fan; starting from the narrow lower
        # edge puts the cheek light vector inside the encoder's axial dead zone.
        # Only the export slots change, not the diagonal or the source grid.
        rows = (plan.cells[::-1] if plan.name == "flank" else plan.cells).copy()
        alternate = np.roll(rows, 1, 1)
        swap = quality(alternate) > quality(rows)
        rows[swap] = alternate[swap]
        tris = rows[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        plan.tri = np.vstack((tris, plan.tips))
        if boundary(plan.tri) != perimeter(plan.original):
            raise ValueError("Changed oriented ribbon boundary")
        plan.tags = np.ones(len(plan.tri), int)
        if fence:
            links = defaultdict(set)
            for i, tri in enumerate(plan.tri):
                for edge in edges(tri):
                    links[edge].add(i)
            plan.tags.fill(2)
            todo = list(links[frozenset(plan.top[:2])])
            while todo:
                k = todo.pop()
                if plan.tags[k] == 1:
                    continue
                plan.tags[k] = 1
                for edge in edges(plan.tri[k]):
                    if edge not in fence:
                        todo.extend(links[edge])
            if any({plan.tags[i] for i in links[e]} != {1, 2} for e in fence):
                raise ValueError("The underside fold did not separate the two banks")
        spare.extend(plan.slots[len(plan.tri) :])
    # No face outside these disks is moved to a different export slot.
    extra = sum(len(plan.tri) - len(plan.slots) for plan in plans)
    slots = iter([*spare, *range(count, count + extra)])
    for plan in plans:
        ids = plan.slots[: len(plan.tri)].tolist()
        ids.extend(next(slots) for _ in range(len(plan.tri) - len(ids)))
        plan.target = np.array(ids)
        if plan.name == "mentum":
            # Start the sole fans at the rear, on the longitudinal edge.
            # As on the flank, this avoids the custom-normal codec's axial
            # dead zone without changing any face or logical course.
            depth, width = len(plan.sole) - 1, 2 * (len(plan.sole[0]) - 1)
            tail = plan.target[-depth * width :].reshape(depth, width)
            tail[:] = tail[::-1].copy()
    return count + extra


def ribbon_atlas(old, points, source, uv, plans, channels):
    """Match the old UV seam by arclength, not by recycled vertex number."""
    import numpy as np

    def arc(row):
        t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(row, axis=0), axis=1))]
        return t / t[-1]

    for plan in plans:
        charts = source[plan.original, 0]
        area = np.linalg.det(charts[:, 1:] - charts[:, :1])
        sign = np.sign(area[0])
        if plan.fold:
            # Below the fold the closest physical sample can already be
            # on the opposite UV bank. Retain the old parameterization as
            # an anchor along the sole and its two unchanged outer rings.
            hem = plan.hem
            uv[hem, 0] += 0.7 * (source[hem, 0] - uv[hem, 0])
            sign *= 1 if channels[plan.slots[0]] == 1 else -1
            s = arc(old[plan.seam])
            t = arc(points[plan.fold])
            uv[plan.fold, 0] = np.column_stack(
                [np.interp(t, s, c) for c in source[plan.seam, 0].T]
            )
        if (sign * area * np.where(channels[plan.slots] == 1, 1, -1) <= 1e-10).any():
            raise ValueError("Folded source ribbon texture")
        signs = sign * np.where(plan.tags == 1, 1, -1)
        # A re-sampled terminal point can fall across its neighbouring UV
        # edge. Project only deficient signed areas; rim and seam stay exact.
        movable = np.isin(plan.tri, np.setdiff1d(plan.ids, plan.fold))
        for _ in range(32):
            corners = uv[plan.tri, 0]
            area = signs * np.linalg.det(corners[:, 1:] - corners[:, :1])
            k = area.argmin()
            if area[k] > 1e-6:
                break
            a = corners[k]
            d = np.roll(a, -1, 0) - np.roll(a, 1, 0)
            grad = signs[k] * d[:, ::-1] * [1, -1] * movable[k, :, None]
            denom = np.sum(grad**2)
            if denom < 1e-12:
                raise ValueError("No UV clearance at retained ribbon edge")
            uv[plan.tri[k], 0] += (4e-6 - area[k]) * grad / denom
        else:
            raise ValueError("Unable to unfold ribbon atlas")
