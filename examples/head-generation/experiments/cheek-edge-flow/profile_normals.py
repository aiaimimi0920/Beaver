"""Fair exported corner normals on the lower skin, chart by chart."""


def fold_normals(points, faces, tags, corners):
    """Reduce overshoot on two designed folds, keeping each side independent."""
    import numpy as np

    panels = {}
    x, y, z = points.T
    front = (abs(x) < 18) & (y < -66) & (z < 1534)
    center = (abs(x) < 1e-4) & (y > -69) & (z < 1536)
    rows, cols = np.where((front | center)[faces])
    for r, c in zip(rows, cols):
        i = faces[r, c]
        key = (int(tags[r]), 1 if x[faces[r]].sum() > 0 else -1)
        panels.setdefault(i, {}).setdefault(key, []).append((r, c))

    changes = []
    for i, groups in panels.items():
        if len(groups) != 2:
            continue
        if center[i]:
            if set(groups) != {(2, 1), (2, -1)}:
                continue
        elif {tag for tag, _ in groups} != {1, 2}:
            continue
        islands = [tuple(zip(*g)) for g in groups.values()]
        vectors = [corners[idx] for idx in islands]
        if any(not (ns == ns[0]).all() for ns in vectors):
            raise ValueError("Unexpected third chart on lower jaw")
        normals = np.stack([ns[0] for ns in vectors])
        axis = normals.sum(0)
        magnitude = np.linalg.norm(axis)
        if magnitude < 1:
            raise ValueError("Opposed skin normals on lower jaw")
        axis /= magnitude
        half = np.arctan2(np.linalg.norm(normals[0] - normals[1]), magnitude)
        if half < 1e-5:
            continue
        # A partial geodesic step preserves the signed crease, including
        # the sharp underside midline. Never weld vertices or UV charts.
        step = min(half * (0.55 if center[i] else 0.64), np.deg2rad(6))
        target = (np.sin(half - step) * normals + np.sin(step) * axis) / np.sin(half)
        target /= np.linalg.norm(target, axis=1, keepdims=True)
        for idx, n in zip(islands, target):
            corners[idx] = n
        changes.append(
            [int(i), float(np.degrees(2 * half)), float(np.degrees(2 * (half - step)))]
        )
    return changes


def profile_gradient(
    points, faces, tags, corners, protected, solve, lateral, reference=None
):
    import numpy as np

    # Split the stencil at the authored cheek/underside seam and the chin
    # fold. Even if normals currently agree there, do not weld the charts.
    blocked = set(protected)
    owner = {}
    source = {}
    charts = {}
    for f, tag, ns in zip(faces, tags, corners, strict=True):
        if tag not in (1, 2):
            blocked.update(f)
            continue
        key = (tag, 1 if points[f, 0].sum() > 0 else -1)
        chart = charts.setdefault(key, [])
        chart.append(f)
        field = source.setdefault(key, {})
        for i, n in zip(f, ns, strict=True):
            previous = field.setdefault(i, n)
            if owner.setdefault(i, key) != key or not np.array_equal(previous, n):
                blocked.add(i)

    adjusted = {}
    angles = []
    side_count = 0

    def smooth(chart, field, active, scale):
        if not active:
            return
        solved = solve(points, chart, field, set(active), scale=scale)
        base = np.array([field[i] for i in active])
        aim = np.array([solved[i] for i in active])
        # Advance on the unit sphere, never by more than six degrees. Keep
        # low-frequency form and the existing designed facial light breaks.
        cos = (base * aim).sum(1, keepdims=True)
        tangent = aim - cos * base
        arc = np.arctan2(np.linalg.norm(tangent, axis=1, keepdims=True), cos)
        if not np.isfinite(arc).all() or arc.max() > np.deg2rad(16):
            raise ValueError("Unexpected facial normal gradient")
        cap = np.minimum(arc, np.deg2rad(6))
        final = np.cos(cap) * base + tangent * np.sin(cap) / np.maximum(
            np.sin(arc), 1e-10
        )
        final /= np.linalg.norm(final, axis=1, keepdims=True)
        adjusted.update(zip(active, final, strict=True))
        field.update(zip(active, final, strict=True))
        angles.extend(np.rad2deg(cap).ravel().tolist())

    # Select the chart once on the incoming cage. A tangential slide across
    # a nominal cheek coordinate must not add or remove a lighting unknown.
    membership = points if reference is None else reference
    for key, chart in charts.items():
        field = source[key]
        available = field.keys() - blocked
        active = []
        for i in sorted(available - lateral):
            x, y, z = membership[i]
            if (
                3 < abs(x) < 78
                and z < 1604
                and y < -17
                and (abs(x) > 19 or z < 1549 or y > -80)
            ):
                active.append(i)
        smooth(chart, field, active, 2.5 if key[0] == 1 else 1.65)
        if key[0] == 1:
            # One continuous solve from the orbit through the temple to the
            # lobe, with the lower cheek as a fixed, already fitted boundary.
            side = sorted(available & lateral)
            smooth(chart, field, side, 2.2)
            side_count += len(side)
    if not adjusted or blocked.intersection(adjusted):
        raise ValueError("Invalid skin normal stencil")
    return adjusted, {
        "stations": len(adjusted),
        "side_stations": side_count,
        "max_degrees": max(angles),
        "mean_degrees": float(np.mean(angles)),
    }


def guide_fold_axes(points, faces, tags, corners, adjusted, folds, solve):
    """Move the front fold's bisector without changing its signed opening."""
    import numpy as np

    x = points[:, 0]
    turns = []
    for side in (-1, 1):
        # Two rings on this half of the chin suffice for the derivatives.
        # Neither the center seam nor any off-crease normal is an unknown.
        budget = {
            i: 6 - (start - end) / 2 for i, start, end in folds if side * x[i] > 0.001
        }
        ids = list(budget)
        if not ids:
            raise ValueError("Missing front fold")
        skin = np.isin(tags, (1, 2)) & (side * x[faces].sum(1) > 0)
        ring = np.unique(faces[skin & np.isin(faces, ids).any(1)])
        mask = skin & np.isin(faces, ring).any(1)
        local = faces[mask]
        # One equal vote per chart, including the fixed four-way meeting
        # on the midline. Taking the last incident face there introduces
        # a left/right bias when the two halves have different face order.
        charts = {}
        for tri, tag, ns in zip(local, tags[mask], corners[mask], strict=True):
            for i, n in zip(tri, ns, strict=True):
                charts.setdefault(i, {}).setdefault(tag, []).append(adjusted.get(i, n))
        source = {}
        for i, parts in charts.items():
            axis = sum(np.mean(v, axis=0) for v in parts.values())
            source[i] = axis / np.linalg.norm(axis)
        aim = solve(points, local, source, set(ids), scale=0.65)
        for i in ids:
            old, new = source[i], aim[i]
            angle = np.arccos(np.clip(old @ new, -1, 1))
            if not np.isfinite(angle) or angle > np.deg2rad(16):
                raise ValueError("Unstable chin lighting gradient")
            turn = min(angle, np.deg2rad(min(4, budget[i])))
            # Apply the same proper rotation to both charts. Limit the total
            # excursion, including the opening adjustment, to six degrees.
            axis = np.cross(old, new) / max(np.sin(angle), 1e-10)
            ns = corners[faces == i]
            tangent = np.cross(axis, ns)
            corners[faces == i] = (
                ns
                + np.sin(turn) * tangent
                + (1 - np.cos(turn)) * np.cross(axis, tangent)
            )
            turns.append([i, float(np.rad2deg(turn))])
    return turns


def shade_profile(mesh, regions, corners, report, anchors, solve, reference=None):
    import numpy as np
    from mathutils import Vector

    ears = set(anchors)
    bands = report["surface_bands"]
    for panel in report["ear_panel"]:
        ears.update(panel["free"] + panel["rim"])
    lateral = {
        i
        for p in bands["temples"] + bands["preauricular"]
        for i in p["inside"] + p["rim"]
    }
    lateral.update(i for p in bands["insets"] if "orbit" in p for i in p["nodes"])
    if not (ears - set(anchors)) <= lateral:
        raise ValueError("Ear-panel samples outside lateral solve")
    protected = set(bands["hard"]) | set(anchors)
    points = np.array([tuple(v.co) for v in mesh.vertices]) * 1000
    faces = np.array([tuple(f.vertices) for f in mesh.polygons])
    tags = np.array([a.value for a in regions.data])
    normal = np.array([tuple(n) for n in corners]).reshape(-1, 3, 3)
    folds = fold_normals(points, faces, tags, normal)

    def gradient(*args, **kwargs):
        return solve(*args, reference=reference, **kwargs)

    adjusted, summary = profile_gradient(
        points, faces, tags, normal, protected, gradient, lateral, reference
    )
    split = {row[0] for row in folds}
    if not split or split.intersection(ears) or split.intersection(adjusted):
        raise ValueError("Unexpected jaw fold support")
    summary["folds"] = folds
    summary["axis_turns"] = guide_fold_axes(
        points, faces, tags, normal, adjusted, folds, gradient
    )
    flattened = normal.reshape(-1, 3)
    for loop in mesh.loops:
        if loop.vertex_index in adjusted:
            corners[loop.index] = Vector(adjusted[loop.vertex_index])
        elif loop.vertex_index in split:
            corners[loop.index] = Vector(flattened[loop.index])
    return summary


def finish_falloff(faces, count, active, radius=8):
    """One geometric ring, then a smooth transition to the preceding light field."""
    import numpy as np

    depth = np.full(count, radius)
    depth[active] = 0
    for ring in range(1, radius):
        band = faces[(depth[faces] == ring - 1).any(axis=1)]
        depth[band] = np.minimum(depth[band], ring)
    t = np.minimum(1.0, (radius - depth) / (radius - 1))
    return t * t * (3 - 2 * t)


def shade_local_arc(data, report, reference, shade, falloff):
    """Confine the incremental derivative solve before split-normal quantization."""
    import bpy
    import numpy as np

    bands = report["surface_bands"]
    active = [i for row in bands["lower_arc"] for i in row["active"]]
    if any(set(active).intersection(row["active"]) for row in bands["upper_wing"]):
        raise ValueError("Lower arc would overwrite an upper-wing station")
    # The two solves have disjoint supports. Undo just the second one on a
    # disposable mesh; use the exact same area, seam and derivative rules.
    prior = data.copy()
    try:
        for i in active:
            prior.vertices[i].co = reference[i] / 1000
        prior.update()
        before = shade(prior, report.copy())
    finally:
        bpy.data.meshes.remove(prior)
    after = shade(data, report)
    faces = np.array([tuple(f.vertices) for f in data.polygons])
    weights = falloff(faces, len(data.vertices), active)
    for loop in data.loops:
        j = loop.index
        t = weights[loop.vertex_index]
        if not t:
            after[j] = before[j]
        elif t < 1 and tuple(before[j]) != tuple(after[j]):
            after[j] = before[j].lerp(after[j], t).normalized()
    report["profile_normals"]["arc_support"] = int(np.count_nonzero(weights))
    return after
