"""Pinna geometry and pose checks. The neutral guide is never a generation input."""

from collections import defaultdict
from itertools import pairwise

import numpy as np
from disk_audit import boundary

from pinna_cage import pinna_root
from surface_bands import surface_network


def ear_mask(tags, side):
    tag = 47 if side < 0 else 48
    return np.isin(tags, (tag, tag + 100, tag + 110))


def ear_attachment(faces, tags, side):
    """Recover the two banks from actual, opposite skin and ear half-edges."""
    mask = ear_mask(tags, side)
    tag = 47 if side < 0 else 48
    shared = np.intersect1d(faces[mask], faces[~mask])
    if len(shared) == 18:
        return pinna_root(faces, tags, tag)[0], np.array([], int)
    skin = boundary(faces[tags == 1])
    weld = {e for e in boundary(faces[mask]) if e[::-1] in skin}
    if len(weld) != 21 or len(shared) != 22:
        raise ValueError("Incomplete cheek and heel weld")
    follow = dict(e[::-side] for e in weld)
    starts = set(shared) - set(follow.values())
    if len(starts) != 1 or len(follow) != len(weld):
        raise ValueError("Fork at ear attachment")
    chain = [starts.pop()]
    while chain[-1] in follow:
        chain.append(follow.pop(chain[-1]))
    if follow or set(chain) != set(shared):
        raise ValueError("Disconnected posterior attachment")
    heel = chain[4::-1]
    lip, rear = (faces[tags == tag + offset] for offset in (100, 110))
    for edges, patch in ((heel[:2], lip), (heel[1:], rear)):
        if not len(patch) or not set(pairwise(edges[::side])) <= boundary(patch):
            raise ValueError("Posterior weld missed the return sheet")
    return np.array(chain[4:]), np.array(heel)


def helix_courses(points, moves, cells, rim, samples):
    """Follow just the four through-courses; the two outer rows contain poles."""
    rows = rim[1:-1]
    if rows.shape != (4, 22) or np.unique(rows).size != rows.size:
        raise ValueError("Incomplete helix courses")
    # These are known, oriented cells. The neutral reference's triangle
    # matching solver is neither needed nor available inside Blender.
    border = {vertex for edge in boundary(cells) for vertex in edge}
    paths, _ = surface_network(cells)
    through = set(paths)
    for row in rows:
        if not {row[0], row[-1]} <= border:
            raise ValueError("Interior helix endpoint")
        for i, j, k in zip(row, row[1:], row[2:]):
            if (min(i, k), j, max(i, k)) not in through:
                raise ValueError("Broken helix continuation")
    # Sample the actual exported endpoints too: the two lowest welded
    # vertices still inherit the tiny mouth motion from the parent cheek.
    tracks = points[rows] + np.tensordot(samples, moves[:, rows], axes=1)
    steps = np.diff(tracks, axis=2)
    lengths = np.linalg.norm(steps, axis=-1)
    if not (lengths > 0).all():
        raise ValueError("Collapsed helix course")
    unit = steps / lengths[..., None]
    dot = (unit[:, :, 1:] * unit[:, :, :-1]).sum(-1)
    turns = np.degrees(np.arccos(np.clip(dot, -1, 1)))
    ratio = np.exp(np.abs(np.diff(np.log(lengths), axis=2)))
    return {
        "samples": len(samples),
        "neutral_peak_deg": float(turns[0].max()),
        "peak_by_course_deg": turns.max(axis=(0, 2)).tolist(),
        "adjacent_step_ratio": float(ratio.max()),
        "min_step_mm": float(lengths.min()),
    }


def guide_sectors(v, tri, side):
    # The guide is a split GLB. Select two complete, disconnected swatches
    # by position, not vertex IDs or pairing by proximity with our surface.
    graph = defaultdict(set)
    for row in tri.tolist():
        for i, j in pairwise([*row, row[0]]):
            graph[i].add(j)
            graph[j].add(i)
    groups = []
    pending = set(graph)
    while pending:
        stack = [pending.pop()]
        ids = []
        while stack:
            i = stack.pop()
            ids.append(i)
            for j in graph[i]:
                if j in pending:
                    pending.remove(j)
                    stack.append(j)
        if len(ids) > 3 and (v[ids, 0] * side > 60).all() and (v[ids, 1] > -10).all():
            groups.append(ids)
    if len(groups) != 2:
        raise ValueError("Expected the two neutral split ear sectors")
    mask = np.isin(tri[:, 0], np.concatenate(groups))
    if mask.sum() != 80:
        raise ValueError("Unexpected local guide ear topology")
    return mask


def extent(v, tri, side, levels, angles):
    # At each height, clip all triangle edges. A coarse guide and a dense
    # authored patch must be sampled at the *same* heights, not at vertices.
    points = v[tri]
    step = np.roll(points, -1, 1) - points
    t = (levels[:, None, None] - points[:, :, 2]) / np.where(
        step[:, :, 2] != 0, step[:, :, 2], np.nan
    )
    xy = points[:, :, :2] + t[:, :, :, None] * step[:, :, :2]
    angle = np.radians(angles)
    axis = np.stack([side * np.cos(angle), np.sin(angle)])
    value = np.where(((t >= 0) & (t <= 1))[..., None], xy @ axis, -np.inf).max((1, 2))
    if not np.isfinite(value).all():
        raise ValueError("Missing height in ear silhouette")
    return value


def ear_projection(points, side, yaw, pitch):
    """Orthographic review camera, with both ears running towards positive u."""
    x, y, z = np.moveaxis(points, -1, 0)
    a, b = np.radians([yaw, pitch])
    # At exact profile, cos(pi/2) would push the reverse just past the
    # first slice, hiding the true silhouette at the shared endpoint.
    across = 0.0 if yaw == 90 else np.cos(a)
    u = side * x * across + np.sin(a) * (y * np.cos(b) - z * np.sin(b))
    return u, z * np.cos(b) + y * np.sin(b)


def end_profile(points, triangles, track, side, sign, yaw, pitch):
    """Measure a real rim course and the potentially different visible envelope."""
    u, v = ear_projection(points - points[track[0]], side, yaw, pitch)
    out = sign * v
    run = np.diff(u[track])
    if not (run > 0).all():
        raise ValueError("Reversing ear station in the review camera")
    slopes = np.arctan2(np.diff(out[track]), run)
    turn = -np.degrees(np.diff(slopes))
    # A visible edge can switch onto a diagonal or onto the back sheet.
    # Slice the actual triangles, not just the five points of the course.
    plane = np.column_stack((out, np.zeros_like(u), u))
    steps = np.linspace(0, u[track[-1]], 65)
    height = extent(plane, triangles, 1, steps, [0])[:, 0]
    i, j = np.triu_indices(len(height), 2)
    mid = (i + j) % 2 == 0
    dip = (height[i] + height[j]) / 2 - height[(i + j) // 2]
    return float(turn.min()), float(dip[mid].max(initial=0))


def end_curves(points, moves, triangles, rim, side, samples):
    """Check both ends under the oblique, detail and profile review cameras."""
    ids = np.unique(triangles)
    faces = np.searchsorted(ids, triangles)
    poses = points[ids] + np.tensordot(samples, moves[:, ids], axes=1)
    result = {}
    for name, sign, rail, detail in (
        ("lobe", -1, rim[3, :5], (48, -9)),
        ("crest", 1, rim[3, -1:-6:-1], (54, 6)),
    ):
        track = np.searchsorted(ids, rail)
        views = ((39, 3), detail, (90, 0))
        readings = np.array(
            [
                [end_profile(p, faces, track, side, sign, *view) for view in views]
                for p in poses
            ]
        )
        # At 90 degrees the course is foreshortened behind the rim: judge
        # the visible silhouette there, not a hidden turn in projection.
        result[name] = {
            "views_deg": views,
            "min_oblique_turn_deg": float(readings[:, :2, 0].min()),
            "peak_dip_by_view_mm": readings[:, :, 1].max(0).tolist(),
        }
    return result


def hinge_pairs(faces, mask):
    """Include the outside neighbor of each selected triangle, but not open edges."""
    pairs = defaultdict(list)
    for k, row in enumerate(faces.tolist()):
        for i, j in pairwise([*row, row[0]]):
            pairs[tuple(sorted((i, j)))].append(k)
    # Welding split reference corners by position can create unrelated
    # multi-face edges (e.g. at the mouth). Test incidence on this patch.
    shared = [v for v in pairs.values() if len(v) > 1 and mask[v].any()]
    if not shared or any(len(v) != 2 for v in shared):
        raise ValueError("Expected pairs of incident triangles")
    return np.asarray(shared, dtype=int)


def hinge_angles(points, triangles):
    """One or more poses of pairs of triangles, preserving their winding."""
    a, b, c = np.moveaxis(points[..., triangles, :], -2, 0)
    n = np.cross(b - a, c - a)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    dot = (n[..., 0, :] * n[..., 1, :]).sum(-1)
    return np.degrees(np.arccos(np.clip(dot, -1, 1)))


def hinge_peaks(points, faces, mask):
    pairs = hinge_pairs(faces, mask)
    root = mask[pairs[:, 0]] != mask[pairs[:, 1]]
    angle = hinge_angles(points, faces[pairs])
    return {"root": float(angle[root].max()), "shell": float(angle[~root].max())}


def weld_floor(root, side, height, yaw, guide):
    """Lower bound on absolute silhouette error at a fixed height and camera."""
    z = root[:, 2]
    if not (np.diff(z) > 0).all():
        raise ValueError("Non-monotone ear weld")
    if not z[0] <= height <= z[-1]:
        return None
    angle = np.radians(yaw)
    u = root[:, :2] @ [side * np.cos(angle), np.sin(angle)]
    # The envelope maximises u over every triangle at this height. It
    # cannot retreat past the fixed piecewise-linear cheek attachment.
    return max(0.0, float(np.interp(height, z, u) - guide))


def aligned_guide(points, vertices):
    height = np.ptp(points[:, 2])
    v = vertices * (height / np.ptp(vertices[:, 2]))
    v[:, 1:] += points[:, 1:].min(0) - v[:, 1:].min(0)
    return v


def evaluate_guide(a, b, vertices, tri):
    # All three cameras have one scale, sagittal centre, vertical mid-point
    # and nose plane. Do not recenter on the moving back of the ear.
    height = np.ptp(a.points[:, 2])
    v = aligned_guide(a.points, vertices)
    xyz, inv = np.unique(v, axis=0, return_inverse=True)
    welded = inv.ravel()[tri]
    front = list(range(0, 91, 15))
    # Keep the backside separate. Beyond profile the supporting edge can
    # switch to the return panel or the immovable root, not the helix.
    rear = [105, 115, 123, 135, 150]
    angles = front + rear
    result = {
        "face_height_mm": float(height),
        "yaw_deg": front,
        "rear_yaw_deg": rear,
        "sides": [],
    }
    for side in (-1, 1):
        mask = guide_sectors(v, tri, side)
        ear = tri[mask]
        low, high = np.min(v[ear, 2]), np.max(v[ear, 2])
        levels = low + np.linspace(0.05, 0.95, 37) * (high - low)
        target = extent(v, ear, side, levels, angles)
        stats = {
            "side": side,
            "levels_mm": [float(levels[0]), float(levels[-1]), len(levels)],
            "guide_hinges_deg": hinge_peaks(xyz, welded, mask),
            "guide_bounds_mm": [
                float(low),
                float(high),
                float((v[ear, 0] * side).max()),
            ],
        }
        for name, obj in (("old", a), ("new", b)):
            sample = obj.faces[ear_mask(obj.tags, side)]
            weld, _ = ear_attachment(obj.faces, obj.tags, side)
            pts = obj.points[sample]
            error = np.abs(extent(obj.points, sample, side, levels, angles) - target)
            delta, back = np.split(error, [len(front)], axis=1)
            level, angle = np.unravel_index(back.argmax(), back.shape)
            floor = weld_floor(
                obj.points[weld],
                side,
                levels[level],
                rear[angle],
                target[level, len(front) + angle],
            )
            assert floor is None or floor <= back.max() + 1e-8
            stats[name] = {
                "mean_by_yaw_mm": delta.mean(0).tolist(),
                "mean_mm": float(delta.mean()),
                "maximum_mm": float(delta.max()),
                "lobe_mean_mm": float(delta[:6].mean()),
                "crest_mean_mm": float(delta[-6:].mean()),
                "rear_mean_by_yaw_mm": back.mean(0).tolist(),
                "rear_mean_mm": float(back.mean()),
                "rear_maximum_mm": float(back.max()),
                "rear_peak_yaw_deg": rear[angle],
                "rear_peak_height_mm": float(levels[level]),
                "rear_peak_weld_floor_mm": floor,
                "bounds_mm": [
                    float(pts[:, :, 2].min()),
                    float(pts[:, :, 2].max()),
                    float((pts[:, :, 0] * side).max()),
                ],
            }
        result["sides"].append(stats)
    return result
