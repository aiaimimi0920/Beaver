"""Original analytic jaw curve and minimum spacing on the exterior skin rim."""

import inspect
from source_mouth_templates import replace_once
from source_front_chin import front_chin_lift, shape_front_chin
from source_chin_loft import (CHIN_SECTION_FIELDS, chin_section_weight, constrain_chin_loft,
                              limit_chin_mouth_pose, mouth_pose_margin, reconstruct_jaw_sections)

from source_side_profile import shape_sagittal_profile, side_profile_offset



def contour_targets(points):
    """Keep actual end points; use a gently accelerating rise and depth."""
    start, end = points[0], points[-1]
    result = [start]
    for i, p in enumerate(points[1:-1], 1):
        t = p.x / end.x
        # A small length regularization reduces bunching without moving an
        # entire row to an unrelated part of the face.
        u = 0.88 * t + 0.12 * (i / (len(points) - 1))
        rise = u * (0.25 + 0.75 * u)
        depth = u * (0.72 + 0.28 * u)
        target = p.copy()
        target.x = end.x * u
        target.y = start.y + (end.y - start.y) * depth
        target.z = start.z + (end.z - start.z) * rise
        v = min(1.0, max(0.0, (1.0 - t) / 0.16))
        fade = v * v * (3 - 2 * v)
        result.append(p.lerp(target, fade))
    return result + [end]


def fair_jaw_rim(mesh, calibration, ear_reports, sections_enabled=True):
    from collections import Counter, defaultdict
    from mathutils import Vector
    from mathutils.kdtree import KDTree

    original = [v.co.copy() for v in mesh.vertices]
    coords = list(original)
    regions = mesh.attributes["NormalRegion"]
    skin = [tuple(f.vertices) for f in mesh.polygons if regions.data[f.index].value in (1, 2)]
    use = Counter(tuple(sorted((a, b))) for f in skin for a, b in zip(f, f[1:] + f[:1]))
    rim = defaultdict(set)
    links = defaultdict(set)
    for (a, b), count in use.items():
        links[a].add(b)
        links[b].add(a)
        if count == 1:
            rim[a].add(b)
            rim[b].add(a)

    height = calibration["height_m"]
    origin = calibration["origin_y_m"] - 0.021
    # The posterior midpoint is behind the lip and front chin seam.
    seed = max((i for i in rim if abs(coords[i].x) < 1e-7
                and coords[i].z < origin + 0.12 * height), key=lambda i: coords[i].y)
    outline = [seed]
    at = next(i for i in rim[seed] if coords[i].x > 0)
    while at != seed:
        if at in outline or len(rim[at]) != 2:
            raise ValueError("Exterior rim must be a single path")
        previous = outline[-1]
        outline.append(at)
        at = next(iter(rim[at] - {previous}))
    rim_ids = set(outline)
    anchor_tree = KDTree(len(coords))
    for i, p in enumerate(coords):
        anchor_tree.insert(p, i)
    anchor_tree.balance()
    anchors = []
    for r in ear_reports:
        pts = r["root_positions"] + [r["lower_bridge_root_position"]]
        mapped = [anchor_tree.find(Vector((x, y, z - 0.021))) for x, y, z in pts]
        assert all(delta < 0.000002 for _, _, delta in mapped)
        anchors.append([i for _, i, _ in mapped])

    def segment(order):
        end = next(i for i in range(1, len(order)) if coords[order[i]].z >= origin + 0.42 * height)
        return order[:end + 1]

    both = [segment(outline), segment([seed] + list(reversed(outline[1:])))]
    target = {}
    for ids in both:
        for i, q in zip(ids, contour_targets([coords[k] for k in ids])):
            target[i] = q - original[i]

    # Extend a continuous displacement from each jaw curve into the adjoining
    # surface. Nearby vertices must travel together, including on the ear seam.
    spans = [(a, b) for ids in both for a, b in zip(ids, ids[1:])]
    radius = height * 0.073
    weight = {i: (1.0, delta) for i, delta in target.items()}
    for i, p in enumerate(original):
        if i in target or p.z > origin + 0.51 * height or p.y < original[seed].y - radius:
            continue
        best = radius * radius
        for a, b in spans:
            edge = original[b] - original[a]
            u = min(1.0, max(0.0, (p - original[a]).dot(edge) / edge.length_squared))
            read = (p - original[a] - edge * u).length_squared
            if read < best:
                best = read
                r = 1.0 - (read ** 0.5) / radius
                weight[i] = (r * r * (3 - 2 * r), target[a].lerp(target[b], u))

    faces = [tuple(f.vertices) for f in mesh.polygons]
    incident = defaultdict(list)
    normals = []
    for n, (a, b, c) in enumerate(faces):
        normals.append((original[b] - original[a]).cross(original[c] - original[a]))
        for i in (a, b, c):
            incident[i].append(n)

    def valid(triangles):
        for j in triangles:
            a, b, c = faces[j]
            n = (coords[b] - coords[a]).cross(coords[c] - coords[a])
            if n.dot(normals[j]) < 0.10 * normals[j].length_squared:
                return False
        return True

    touched = {f for i in weight for f in incident[i]}
    for scale in (1.0, 0.8, 0.65, 0.5, 0.35, 0.2, 0.1, 0.0):
        for i, (w, delta) in weight.items():
            coords[i] = original[i] + delta * (scale * w)
        if valid(touched):
            break

    # Front-only chin crown. Apply before spacing and normals; never move
    # the disjoint posterior rim in this pass.
    chin = shape_front_chin(coords, set(links), rim_ids, height)
    chin_base = {i: coords[i] for i in chin}
    chin_tris = {j for i in chin for j in incident[i]}
    for chin_scale in (1.0, 0.8, 0.6, 0.4, 0.2, 0.0):
        for i, p in chin.items():
            coords[i] = chin_base[i].lerp(p, chin_scale)
        if valid(chin_tris):
            break
    if not chin or chin_scale == 0:
        raise ValueError("No topology-safe front chin correction")
    chin_move = max((coords[i] - p).length for i, p in chin_base.items())

    loft, loft_scale = {}, 0.0
    if sections_enabled:
        loft = reconstruct_jaw_sections(coords, skin, faces, rim_ids, height)
        mouth = mesh.attributes.get("MouthOpenDelta")
        if mouth is None:
            raise ValueError("Missing mouth displacement for chin reconstruction")
        loft = limit_chin_mouth_pose(coords, loft, faces, [p.vector for p in mouth.data])
        loft_base = {i: coords[i] for i in loft}
        loft_faces = {j for i in loft for j in incident[i]}
        for loft_scale in (1.0, .9, .8, .65, .5, .25, 0.0):
            for i, p in loft.items():
                coords[i] = loft_base[i].lerp(p, loft_scale)
            if valid(loft_faces):
                break
        if not loft or loft_scale == 0:
            raise ValueError("No topology-safe jaw section reconstruction")

    sagittal, sagittal_scale = {}, 0.0
    if sections_enabled:
        sagittal = shape_sagittal_profile(coords, skin, faces, rim_ids, height)
        sagittal = constrain_chin_loft(coords, faces, sagittal, .30, 1)
        sagittal = limit_chin_mouth_pose(coords, sagittal, faces, [p.vector for p in mouth.data])
        sagittal_base = {i: coords[i] for i in sagittal}
        sagittal_faces = {j for i in sagittal for j in incident[i]}
        for sagittal_scale in (1.0, .8, .6, .4, .2, 0.0):
            for i, p in sagittal.items():
                coords[i] = sagittal_base[i].lerp(p, sagittal_scale)
            if valid(sagittal_faces):
                break
        if not sagittal or sagittal_scale == 0:
            raise ValueError("No topology-safe side profile correction")

    floor = height * 0.004
    spacing = floor * 1.04

    def close_pairs():
        tree = KDTree(len(links))
        for i in links:
            tree.insert(coords[i], i)
        tree.balance()
        return sorted({tuple(sorted((i, j))) for i in rim_ids
                       for _, j, d in tree.find_range(coords[i], floor) if j != i and d < floor})

    before_spacing = len(close_pairs())
    for _ in range(6):
        for a, b in close_pairs():
            # Prefer moving interior points; spreading both is a fallback for
            # high-valence neighborhoods or a pair on the contour itself.
            if b in rim_ids and a not in rim_ids:
                a, b = b, a
            if b == seed:
                a, b = b, a
            gap = coords[b] - coords[a]
            if not 1e-9 < gap.length < floor:
                continue
            old_a, old_b = coords[a], coords[b]
            push = gap.normalized() * (spacing - gap.length)
            trials = [(0.0, 1.0), (0.25, 0.75), (0.5, 0.5), (0.75, 0.25), (1.0, 0.0)]
            triangles = set(incident[a]) | set(incident[b])
            for f in (1.0, 0.75, 0.50, 0.25):
                for wa, wb in trials:
                    if a == seed and wa:
                        continue
                    coords[a] = old_a - push * (wa * f)
                    coords[b] = old_b + push * (wb * f)
                    if valid(triangles):
                        break
                else:
                    continue
                break
            else:
                coords[a], coords[b] = old_a, old_b


    remaining = len(close_pairs())
    if remaining:
        raise ValueError(f"{remaining} exterior rim vertex pairs breach the minimum spacing")
    if scale == 0:
        raise ValueError("No jaw-rim fairing step preserved triangle orientation")
    for vertex, p in zip(mesh.vertices, coords):
        vertex.co = p
    mesh.update()
    for r, ids in zip(ear_reports, anchors):
        real = [(coords[i].x, coords[i].y, coords[i].z + 0.021) for i in ids]
        r["root_positions"] = real[:-1]
        r["lower_bridge_root_position"] = real[-1]
    return {
        "half_chain_counts": [len(ids) for ids in both],
        "rim_vertices": len(outline), "applied_curve_scale": scale,
        "max_displacement_m": max((a - b).length for a, b in zip(coords, original)),
        "spacing_floor_m": floor, "near_pairs_before_spacing": before_spacing,
        "near_pairs_remaining": remaining,
        "front_chin_vertices": len(chin), "front_chin_scale": chin_scale,
        "front_chin_max_lift_m": chin_move, "front_chin_moves_posterior_rim": False,
        "jaw_section_vertices": len(loft), "jaw_section_scale": loft_scale,
        "side_profile_vertices": len(sagittal), "side_profile_scale": sagittal_scale,
    }


def adapt_jaw_contour(source, sections_enabled=True):
    anchor = '        report["ear_shared_seams"] = verify_ear_seams(data, report["ear_root_fit"])'
    helpers = (front_chin_lift, shape_front_chin, chin_section_weight,
               constrain_chin_loft, reconstruct_jaw_sections, mouth_pose_margin, limit_chin_mouth_pose,
               side_profile_offset, shape_sagittal_profile, contour_targets, fair_jaw_rim)
    helpers = f"CHIN_SECTION_FIELDS = {CHIN_SECTION_FIELDS!r}\n\n" + "\n\n".join(inspect.getsource(f) for f in helpers)
    source = replace_once(source, "from main_curve import is_collinear_refinement", helpers + "\n\nfrom main_curve import is_collinear_refinement")
    return replace_once(
        source, anchor,
        f'        report["jaw_rim_curve"] = fair_jaw_rim(data, C, report["ear_root_fit"], {sections_enabled!r})\n'
        '        # SDF requires the same planar UV2 projection used before joining.\n'
        '        for loop in data.loops:\n'
        '            v = data.vertices[loop.vertex_index].co\n'
        '            data.uv_layers["UV2"].data[loop.index].uv = faceuv(v.x, v.z + 0.021)\n' + anchor,
    )
