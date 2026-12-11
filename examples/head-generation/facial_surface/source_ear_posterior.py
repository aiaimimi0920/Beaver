"""Round the lower ear junction by routing its opening behind the pinna."""

import inspect
from source_ear_insertion import soften_ear_insertion
from source_profile_edge import lower_outline_offset, fair_lower_outline
from source_pinna_fold import lower_pinna_weight, fair_lower_pinna
from source_lobe_fullness import lower_lobe_fullness, shape_lower_lobes
from source_lobe_fairing import solve_rim_fairing, smooth_lobe_turn
from source_pinna_retopology import ear_triangle_quality, retopo_lower_pinna
from source_pinna_fans import simplify_pinna_fans
from source_pinna_silhouette import round_pinna_silhouette
from source_pinna_crown_rail import rebuild_crown_rail
from source_lobe_sections import shape_lobe_sections
from source_ear_side_panel import rebuild_ear_side_panel


def _smooth_fade(value):
    t = max(0.0, min(1.0, value))
    return t * t * (3 - 2 * t)


def lower_return_weight(lateral, depth, height):
    """Keep the shared facial attachment behind the pinna."""
    fade = _smooth_fade
    return (
        fade((lateral + .028) / .025)
        * fade((.034 - lateral) / .028)
        * fade((depth + .027) / .026)
        * fade((.047 - depth) / .038)
        * fade((height + .030) / .022)
        * fade((.020 - height) / .017)
    )


def ear_transition_offset(lateral, depth, height):
    """Round the lobe turn and distribute the return into the upper jaw."""
    fade = _smooth_fade
    lobe = (
        fade((lateral + .001) / .018)
        * fade((.067 - lateral) / .030)
        * fade((depth + .011) / .028)
        * fade((.057 - depth) / .027)
        * fade((height + .031) / .027)
        * fade((.027 - height) / .040)
    )
    cheek = (
        fade((lateral + .025) / .020)
        * fade((.017 - lateral) / .021)
        * fade((depth + .019) / .021)
        * fade((.032 - depth) / .018)
        * fade((height + .026) / .020)
        * fade((-.004 - height) / .008)
    )
    return (-.007 * lobe,
            .0108 * lower_return_weight(lateral, depth, height) - .004 * lobe + .004 * cheek,
            .003 * lobe)


def fit_posterior_ear_return(data, reports, prior_normals):
    """Fair the existing welded transition without adding an edge."""
    from mathutils import Vector
    from mathutils.kdtree import KDTree

    regions = data.attributes["NormalRegion"]
    allowed = {1, 2, 47, 48, 147, 148, 157, 158}
    skin_or_ear, fixed = set(), set()
    for poly in data.polygons:
        bucket = skin_or_ear if regions.data[poly.index].value in allowed else fixed
        bucket.update(poly.vertices)

    before = [v.co.copy() for v in data.vertices]
    tree = KDTree(len(before))
    for i, p in enumerate(before):
        tree.insert(p, i)
    tree.balance()

    def locate(p):
        point = Vector((p[0], p[1], p[2] - .021))
        _, i, d = tree.find(point)
        if d > 2e-6:
            raise ValueError("Missing measurable welded ear-root vertex")
        return i

    roots = [[locate(p) for p in entry["root_positions"]] for entry in reports]
    bridge = [locate(entry["lower_bridge_root_position"]) for entry in reports]
    anchors = [before[indices[0]] for indices in roots]
    offsets = {}
    for i in sorted(skin_or_ear - fixed):
        point = before[i]
        anchor = anchors[0 if point.x < 0 else 1]
        lateral, depth, height = ear_transition_offset(
            abs(point.x) - abs(anchor.x), point.y - anchor.y, point.z - anchor.z
        )
        if lateral or depth or height:
            sign = -1 if point.x < 0 else 1
            offsets[i] = Vector((lateral * sign, depth, height))

    data.update()
    local = [(p, p.normal.copy()) for p in data.polygons
             if any(i in offsets for i in p.vertices)]
    for scale in (1.0, .875, .75, .625, .5):
        for i, d in offsets.items():
            data.vertices[i].co = before[i] + scale * d
        data.update()
        if all(p.area > 1e-12 and p.normal.dot(n) > .20 for p, n in local):
            break
    else:
        raise ValueError("Posterior ear return would invert a face")

    outline = fair_lower_outline(data, skin_or_ear - fixed)
    pinna = fair_lower_pinna(data, roots, bridge)
    lobe = shape_lower_lobes(data, roots, bridge)
    retopology = retopo_lower_pinna(data, roots, bridge)

    def runtime_anchor(i):
        p = data.vertices[i].co
        return [p.x, p.y, p.z + .021]

    for entry, ids, i in zip(reports, roots, bridge):
        entry["root_positions"] = [runtime_anchor(j) for j in ids]
        entry["lower_bridge_root_position"] = runtime_anchor(i)
        if "lower_bridge_vertex_ids" in entry:
            entry["lower_bridge_triangle_positions"] = [
                list(data.vertices[j].co) for j in entry["lower_bridge_vertex_ids"]
            ]
    bridge_triangles = [i for entry in reports for i in entry.get("lower_bridge_vertex_ids", ())]
    fans, remap = simplify_pinna_fans(data, roots, [*bridge, *bridge_triangles])
    def remap_id(i):
        return remap[i] if remap else i

    cheek, cheek_remap = simplify_pinna_fans(
        data, [[remap_id(i) for i in ids] for ids in roots],
        [remap_id(i) for i in [*bridge, *bridge_triangles]], cheek_patch=True,
    )
    def remap_final(i):
        mapped = remap_id(i)
        return cheek_remap[mapped] if cheek_remap else mapped

    fair_lobe = smooth_lobe_turn(
        data, [[remap_final(i) for i in ids] for ids in roots],
        [remap_final(i) for i in [*bridge, *bridge_triangles]],
    )
    bowl = smooth_lobe_turn(
        data, [[remap_final(i) for i in ids] for ids in roots],
        [remap_final(i) for i in [*bridge, *bridge_triangles]], upper_bowl=True,
    )
    crown, crown_remap = simplify_pinna_fans(
        data, [[remap_final(i) for i in ids] for ids in roots],
        [remap_final(i) for i in [*bridge, *bridge_triangles]], crown_patch=True,
    )
    def remap_crown(i):
        mapped = remap_final(i)
        return crown_remap[mapped] if crown_remap else mapped

    panel, panel_remap = rebuild_ear_side_panel(
        data, [[remap_crown(i) for i in ids] for ids in roots],
        [remap_crown(i) for i in [*bridge, *bridge_triangles]],
    )
    def remap_panel(i):
        mapped = remap_crown(i)
        return panel_remap[mapped] if panel_remap else mapped

    finish, finish_remap = simplify_pinna_fans(
        data, [[remap_panel(i) for i in ids] for ids in roots],
        [remap_panel(i) for i in [*bridge, *bridge_triangles]],
        finish_patch=True, prior_normals=prior_normals,
    )
    for entry in reports:
        if "lower_bridge_vertex_ids" in entry:
            ids = [remap_panel(i) for i in entry["lower_bridge_vertex_ids"]]
            entry["lower_bridge_vertex_ids"] = [finish_remap[i] for i in ids] if finish_remap else ids
    def remap_finish(i):
        mapped = remap_panel(i)
        return finish_remap[mapped] if finish_remap else mapped

    rounded = round_pinna_silhouette(
        data, [[remap_finish(i) for i in ids] for ids in roots],
        [remap_finish(i) for i in [*bridge, *bridge_triangles]], prior_normals,
    )
    crown_rail, rail_remap = rebuild_crown_rail(
        data, [[remap_finish(i) for i in ids] for ids in roots],
        [remap_finish(i) for i in [*bridge, *bridge_triangles]], prior_normals,
    )
    if rail_remap:
        for entry in reports:
            if "lower_bridge_vertex_ids" in entry:
                entry["lower_bridge_vertex_ids"] = [
                    rail_remap[i] for i in entry["lower_bridge_vertex_ids"]
                ]
    def remap_rail(i):
        j = remap_finish(i)
        return rail_remap[j] if rail_remap else j

    cup = shape_lobe_sections(
        data, [[remap_rail(i) for i in ids] for ids in roots],
        [remap_rail(i) for i in [*bridge, *bridge_triangles]], prior_normals,
    )
    lower_bridge, bridge_remap = rebuild_crown_rail(
        data, [[remap_rail(i) for i in ids] for ids in roots],
        [remap_rail(i) for i in [*bridge, *bridge_triangles]], prior_normals, lower_bridge=True,
    )
    if bridge_remap:
        for entry in reports:
            if "lower_bridge_vertex_ids" in entry:
                entry["lower_bridge_vertex_ids"] = [
                    bridge_remap[i] for i in entry["lower_bridge_vertex_ids"]
                ]
    def remap_bridge(i):
        j = remap_rail(i)
        return bridge_remap[j] if bridge_remap else j

    front_arc = round_pinna_silhouette(
        data, [[remap_bridge(i) for i in ids] for ids in roots],
        [remap_bridge(i) for i in [*bridge, *bridge_triangles]], prior_normals, front_arc=True,
    )
    insertion = soften_ear_insertion(
        data, [[remap_bridge(i) for i in ids] for ids in roots],
        [remap_bridge(i) for i in [*bridge, *bridge_triangles]], prior_normals,
    )
    counts = [sum(before[i].x * sign > 0 for i in offsets) for sign in (-1, 1)]
    if not all(counts) or not all(i in offsets for i in bridge):
        raise ValueError("Expected both lower ear returns")
    return {"moved_per_ear": counts, "scale": scale,
            "posterior_max_m": max(d.y * scale for d in offsets.values()),
            "lower_root_depth_offsets_m": [offsets[i].y * scale for i in bridge],
            "maximum_lobe_lift_m": max(d.z * scale for d in offsets.values()),
            "maximum_lobe_tuck_m": max(abs(d.x) * scale for d in offsets.values()),
            "topology_unchanged": not (retopology["flipped_diagonals"] or fans["triangles_removed"] or cheek["triangles_removed"] or crown["triangles_removed"] or panel["triangles_removed"] or finish["triangles_removed"] or crown_rail["triangles_removed"] or bridge_remap), "lower_outline": outline, "lower_pinna": pinna, "lower_lobe_fullness": lobe,
            "lower_pinna_retopology": retopology, "pinna_fan_simplification": fans, "ear_side_simplification": cheek, "lower_lobe_fairing": fair_lobe, "upper_ear_bowl": bowl, "upper_crown_topology": crown, "side_panel_topology": panel, "pinna_finish_topology": finish, "pinna_silhouette": rounded, "crown_rail": crown_rail, "lobe_cross_sections": cup, "lobe_bridge_topology": lower_bridge, "pinna_front_arc": front_arc, "ear_insertion": insertion}


def adapt_posterior_ear(pipeline, ear_source):
    from source_face_perimeter import fair_face_perimeter
    from source_face_reflow import reflow_face_cheek
    marker = '        report["ear_shared_seams"] = verify_ear_seams(data, report["ear_root_fit"])'
    if pipeline.count(marker) != 1 or 'report["ear_posterior_return"]' in pipeline:
        raise ValueError("Posterior ear pipeline contract changed")
    pipeline = pipeline.replace(
        marker,
        '        from ear_silhouette import fit_posterior_ear_return\n'
        '        pinna_prior_normals = {}\n'
        '        report["ear_posterior_return"] = fit_posterior_ear_return(data, report["ear_root_fit"], pinna_prior_normals)\n'
        '        from ear_silhouette import fair_face_perimeter, reflow_face_cheek\n'
        '        report["face_perimeter"] = fair_face_perimeter(data, C)\n'
        '        report["face_cheek_reflow"] = reflow_face_cheek(data, C)\n'
        '        for loop in data.loops:\n'
        '            v = data.vertices[loop.vertex_index].co\n'
        '            data.uv_layers["UV2"].data[loop.index].uv = faceuv(v.x, v.z + 0.021)\n'
        + marker,
    )
    old = '        report["main_lash_crease_normal_blend_profile"] = STYLE["accent_main_normal_blend_profile"]'
    normals = """        for (i, region), normal in pinna_prior_normals.items():
            if region is None:
                normals[i] = normal
            else:
                region_normals[(i, region, 0)] = normal
        panel_normals = tuple(data.attributes.get(name) for name in (
            "EarSidePriorAll", "EarSidePriorSkin", "EarSidePriorSeam",
        ))
        if panel_normals[0] is not None:
            for i, (all_n, skin_n) in enumerate(zip(panel_normals[0].data, panel_normals[1].data)):
                if all_n.vector.length > 1e-8:
                    normals[i] = all_n.vector.copy()
                if skin_n.vector.length > 1e-8:
                    region_normals[(i, 1, 0)] = skin_n.vector.copy()
"""
    seam = '        assert set(ear_skin_normals)==ear_root_ids, "Missing geometric skin seam normal"'
    seam_normals = """        if panel_normals[0] is not None:
            for i in ear_root_ids:
                old_n = panel_normals[2].data[i].vector
                if old_n.length > 1e-8:
                    ear_skin_normals[i] = old_n.copy()
            for name in ("EarSidePriorAll", "EarSidePriorSkin", "EarSidePriorSeam"):
                data.attributes.remove(data.attributes[name])
"""
    if pipeline.count(old) != 1 or pipeline.count(seam) != 1:
        raise ValueError("Ear side lighting contract changed")
    pipeline = pipeline.replace(old, normals + old).replace(seam, seam_normals + seam)
    ear_source += "\n\n" + "\n".join(inspect.getsource(helper) for helper in (
        _smooth_fade, lower_return_weight, ear_transition_offset, lower_outline_offset,
        fair_lower_outline, lower_pinna_weight, fair_lower_pinna,
        lower_lobe_fullness, shape_lower_lobes, solve_rim_fairing, smooth_lobe_turn,
        ear_triangle_quality, retopo_lower_pinna, simplify_pinna_fans, rebuild_ear_side_panel, round_pinna_silhouette, rebuild_crown_rail, shape_lobe_sections, soften_ear_insertion, fit_posterior_ear_return, fair_face_perimeter, reflow_face_cheek,
    ))
    compile(pipeline, "<posterior ear pipeline>", "exec")
    compile(ear_source, "<posterior ear source>", "exec")
    return pipeline, ear_source



def apply_scoped_ear_return(pipeline, snapshot, swept_chin, ear_design, controls):
    """Only the validated lateral-pinna profile uses this local adjustment."""
    controls = controls or {}
    if (not swept_chin or ear_design is not None
            or controls.get("ear_point_strength") != 1
            or controls.get("ear_tip_length_scale") != 1.7):
        return pipeline
    ear = snapshot / "ear_silhouette.py"
    pipeline, ear_source = adapt_posterior_ear(pipeline, ear.read_text())
    ear.write_text(ear_source)
    return pipeline
