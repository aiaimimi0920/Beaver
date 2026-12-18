"""Bind a procedural fitting guide to the experimental shell and runtime stages."""

from pathlib import Path
from textwrap import indent

from finished_sections import face_sections


def claim_helpers(scope, name, text):
    """Concatenated modules share one namespace, unlike their standalone tests."""
    import ast

    for node in ast.parse(text, filename=name).body:
        if isinstance(node, ast.FunctionDef):
            if node.name in scope:
                raise ValueError(
                    f"{name} redefines {node.name} from {scope[node.name]}"
                )
            scope[node.name] = name


def wire_sections(
    source,
    *,
    field=False,
    oral=False,
    speech=False,
    crown=False,
    panel=False,
    walls=False,
    profile=False,
    liner=False,
    roll=False,
    span=False,
    fork=False,
    bands=False,
    sparse=False,
    lid=False,
    lower=False,
    entry=False,
    temple=False,
    step=False,
    bridge=False,
    sweep=False,
    course=False,
    spacing=False,
    finish=False,
    orbit=False,
    temporal=False,
    sole=False,
    fan=False,
    finished=None,
):
    finish_modules, finish_calls = face_sections(finished, fan)

    def after(marker, body):
        nonlocal source
        if source.count(marker) != 1:
            raise ValueError(f"Expected one guided section anchor {marker!r}")
        source = source.replace(marker, marker + "\n" + body)

    shell_scope, runtime_scope = {}, {}

    def helper(name):
        text = Path(__file__).with_name(name).read_text(encoding="utf-8").rstrip()
        if not bands:
            return text
        shell = name in ("section_editable.py", "chin_fork.py", "surface_cage.py")
        claim_helpers(shell_scope if shell else runtime_scope, name, text)
        # Leave explanatory comments in the editable sources, not in the
        # size-limited native request. Preserve line numbers and string data.
        from io import StringIO
        from tokenize import COMMENT, generate_tokens

        lines = text.split("\n")
        for token in generate_tokens(StringIO(text).readline):
            if token.type == COMMENT and not token.line[: token.start[1]].strip():
                lines[token.start[0] - 1] = ""
        return "\n".join(lines)

    after(
        'report["head_assembly_y_offset_m"] = -0.021',
        helper("section_editable.py")
        + "\ninstall_section(shell, report)"
        + (
            "\n"
            + helper("chin_fork.py")
            + '\nreport["chin_fork"] = install_chin_fork(shell)'
            if fork
            else ""
        ),
    )
    after(
        "    members = groups[role]",
        indent(
            helper("section_pose.py")
            + "\n\n"
            + (helper("section_field.py") + "\n\n" if field else "")
            + (helper("oral_collar.py") + "\n\n" if oral else "")
            + (helper("speech_support.py") + "\n\n" if speech else "")
            + (helper("crown_fit.py") + "\n\n" if crown else "")
            + (helper("ear_panel.py") + "\n\n" if panel else "")
            + (helper("ear_panel_normals.py") + "\n\n" if panel else "")
            + (helper("eye_wall_uv.py") + "\n\n" if walls else "")
            + (helper("lip_profile.py") + "\n\n" if profile else "")
            + (helper("liner_return.py") + "\n\n" if liner else "")
            + (helper("return_span.py") + "\n\n" if span else "")
            + (helper("chin_fork_transfer.py") + "\n\n" if fork else "")
            + helper("section_transfer.py"),
            "    ",
        )
        + "\n    section_chart = begin_section(members, report)",
    )
    after(
        '        report["face_cheek_reflow"] = reflow_face_cheek(data, C)',
        '        report["section_transfer"] = fit_section(data, section_chart, section_margin'
        + (", fit_field)" if field else ")"),
    )
    if oral:
        after(
            '        report["section_transfer"] = fit_section(data, section_chart, section_margin, fit_field)',
            '        report["oral_collar"] = join_oral_collar(data, section_margin)',
        )
    if field:
        after(
            "        corner_normals = [Vector((0, 0, 0)) for _ in data.loops]",
            '        shared_field = {i for row in report["section_transfer"] for i in row["field"]["joins"]}',
        )
        after(
            '                        normals[index].lerp(normal, C["jaw_normal_boundary_strength"]).normalized()\n                    )',
            "                    if index in shared_field:\n                        normal = normals[index].copy()",
        )
    if speech:
        after(
            '        report["oral_collar"] = join_oral_collar(data, section_margin)',
            '        report["speech_support"] = support_speech(data, _field_system, section_margin)',
        )
        # A common position doesn't imply a common shading normal. The bag
        # must not contribute to the exterior skin's area-weighted average.
        after(
            "                    if index in shared_field:\n                        normal = normals[index].copy()",
            "                    elif region == 1 and (index, 10, side) in region_normals:\n"
            "                        normal = region_normals[(index, region, side)].copy()",
        )
    if crown:
        # Keep the original cage in the ear/perimeter solve. Even an upper
        # control ring changed the recovered chin through that global solve.
        after(
            '        report["section_transfer"] = fit_section(data, section_chart, section_margin, fit_field)',
            '        report["crown_fit"] = fit_crown(data)',
        )
    if panel:
        after(
            '        report["section_transfer"] = fit_section(data, section_chart, section_margin, fit_field)',
            '        report["ear_panel"] = weave_ear_panel(data, _field_system, section_margin)',
        )
        if not bands:
            after(
                "                corner_normals[loop_index] = normal if poly.use_smooth else poly.normal.copy()",
                '        report["ear_panel_normals"] = shade_ear_panel(data, regions, corner_normals, report["ear_panel"], ear_root_ids)',
            )
    if walls:
        after(
            '        report["ear_shared_seams"] = verify_ear_seams(data, report["ear_root_fit"])',
            '        report["eye_wall_uv"] = unfold_eye_walls(data, semantic_part_ordinals)',
        )
    if profile:
        after(
            '        report["speech_support"] = support_speech(data, _field_system, section_margin)',
            '        report["lip_profile"] = fit_lip_profile(data, _field_system, _section_area)',
        )
    if roll:
        after(
            '        report["lip_profile"] = fit_lip_profile(data, _field_system, _section_area)',
            '        report["lip_roll"] = support_speech(data, _field_system, section_margin, roll=True)',
        )
    if liner:
        after(
            '        report["section_transfer"] = fit_section(data, section_chart, section_margin, fit_field)',
            '        report["liner_return"] = assemble_liner_return(data)',
        )
    if span:
        after(
            '        report["section_transfer"] = fit_section(data, section_chart, section_margin, fit_field)',
            '        report["return_span"] = bridge_return_span(data)',
        )
    if fork:
        after(
            '        guide = obj["section_guide"]\n        chart = obj.data',
            '        mark_chin_fork(obj, report["chin_fork"])',
        )
        after(
            "            for v in list(chart.vertices)[:s]",
            '            if v.index != report["chin_fork"]["pivot"]',
        )
        after(
            '        report["section_transfer"] = fit_section(data, section_chart, section_margin, fit_field)',
            '        report["chin_fork_transfer"] = transfer_chin_fork(data, _field_system)',
        )
        after(
            "        corner_normals = [Vector((0, 0, 0)) for _ in data.loops]",
            '        shade_chin_fork(data, report["chin_fork_transfer"], normals, '
            'report.get("surface_bands", {}).get("sleeves", ()))',
        )
    if bands:
        metric = ", reference=finish_reference" if finish else ""
        shade = f'        report["profile_normals"] = shade_profile(data, regions, corner_normals, report, ear_root_ids, panel_gradient{metric})'
        after(
            "                corner_normals[loop_index] = normal if poly.use_smooth else poly.normal.copy()",
            shade,
        )
        if finish == "full":
            # Share the exact generated lighting pass between the two cages.
            start = "        normals = [Vector((0, 0, 0)) for _ in data.vertices]"
            if source.count(start) != 1 or source.count(shade) != 1:
                raise ValueError("Ambiguous profile shading pass")
            a, b = source.index(start), source.index(shade) + len(shade)
            lighting = (
                "        def finish_lighting(data, report):\n"
                + indent(source[a:b], "    ")
                + "\n            return corner_normals"
            )
            shade = (
                "        corner_normals = shade_local_arc(data, report, finish_reference, "
                "finish_lighting, finish_falloff)"
            )
            source = source[:a] + lighting + "\n" + shade + source[b:]
        call = "build_blink_shapes(members[0], semantic_part_ordinals, C, "
        if source.count(call) != 1:
            raise ValueError("Missing blink shape builder")
        offsets = (
            'malar_offsets(report["surface_bands"], surface_network, members[0].data, C, '
            "couple_malar, buffer_malar, lambda *args: relax_malar(*args, balance_malar), "
            "_surface_links, _surface_descent"
            + (", upper_lid_offsets, canthus_step)" if lid else ")")
        )
        if sparse:
            # Freeze every blink weight on the dense guide. Encode the custom
            # normals once, in the final mesh's own split-normal spaces.
            after(
                shade,
                f"        dense_offsets = {offsets}\n"
                '        corner_normals, final_offsets, report["surface_crown"] = compact_crown('
                'data, report["surface_bands"], corner_normals, dense_offsets, faceuv, surface_network, '
                "(unclaimed_skin, crown_domain, fit_crown_grid, write_skin_disk, "
                "(crown_grid, crown_project, crown_seed, mouth_diagonals, fit_panel, "
                "crown_pressure, _surface_links, _surface_descent), crown_decode, crown_quantize)"
                + (
                    ", lambda *args: bridge_join(*args, bridge_chart, bridge_split)"
                    if bridge
                    else ""
                )
                + (
                    ", (join_chin_sole, chin_sole_chart, sole_sectors, sole_controls, sole_material)"
                    if sole
                    else ""
                )
                + (
                    ", lambda *args: join_chin_fan(*args, chin_fan_chart, chin_fan_controls)"
                    if fan
                    else ""
                )
                + ")\n"
                + (
                    '        corner_normals = weave_temple_return(data, report["surface_crown"], '
                    "corner_normals, final_offsets, faceuv, surface_network, "
                    "(unclaimed_skin, write_skin_disk, crown_decode, crown_quantize))\n"
                    if temple
                    else ""
                )
                + (
                    '        corner_normals = weave_malar_step(data, report["surface_bands"], '
                    'report["surface_crown"], corner_normals, final_offsets, C, faceuv, surface_network, '
                    "(transfer_lateral_disks, write_skin_disk, crown_decode, crown_quantize))\n"
                    if step
                    else ""
                )
                + (
                    '        report["surface_crown"]["lid_sweep"] = sweep_lower_lid(data, '
                    'report["surface_bands"], report["surface_crown"], final_offsets, C, surface_network, '
                    "(sweep_stations, sweep_blink_fit, _surface_links, canthus_step, _surface_descent))\n"
                    if sweep
                    else ""
                )
                + (
                    '        corner_normals = finish_orbits(data, report["surface_bands"], '
                    'report["surface_crown"], corner_normals, final_offsets, C, faceuv, surface_network, '
                    "(relief_routes, orbital_chart, lambda *a: balance_eye_banks(*a, (finish_stencil, "
                    "_surface_links, course_measure, orbital_terms, arc_windows, course_descent, "
                    "_surface_descent, course_directions)), orbital_controls, orbital_material, "
                    "mouth_project, crown_decode, crown_quantize, orbital_rim))\n"
                    if orbit
                    else ""
                )
                + (
                    '        corner_normals = finish_orbits(data, report["surface_bands"], '
                    'report["surface_crown"], corner_normals, final_offsets, C, faceuv, surface_network, '
                    "(relief_routes, temporal_chart, lambda *a: fit_temporal_arc(*a, (finish_stencil, "
                    "_surface_links, course_measure, temporal_terms, arc_windows, course_descent, "
                    "_surface_descent, course_directions)), orbital_controls, orbital_material, "
                    "mouth_project, crown_decode, crown_quantize, orbital_rim), upper=True)\n"
                    if temporal
                    else ""
                )
                + finish_calls
                + '        report["ear_shared_seams"] = verify_ear_seams(data, report["ear_root_fit"])\n'
                + "        if _requested_blink_share is not None:\n"
                + "            C['blink_lower_share'] = _requested_blink_share\n"
                + "            final_offsets = {}",
            )
            offsets = "final_offsets"
        else:
            after(
                shade,
                "        if _requested_blink_share is not None:\n"
                "            C['blink_lower_share'] = _requested_blink_share",
            )
            offsets = f"({{}} if _requested_blink_share is not None else {offsets})"
        source = source.replace(call, call + f"skin_offsets={offsets}, ")
        after(
            'report["chin_fork"] = install_chin_fork(shell)',
            helper("surface_cage.py")
            + '\nreport["surface_cage"] = build_surface_cage(shell)',
        )
        after(
            '            if v.index != report["chin_fork"]["pivot"]',
            '            and not any(v.index in fan["wings"] for fan in report["surface_cage"])',
        )
        after(
            "    section_chart = begin_section(members, report)",
            indent(
                "\n\n".join(
                    helper(n)
                    for n in (
                        "surface_bands.py",
                        "surface_transfer.py",
                        "jaw_flank.py",
                        "surface_insets.py",
                        "orbital_turn.py",
                        "canthus_field.py",
                        *(("upper_lid.py",) if lid else ()),
                        "malar_coupling.py",
                        "malar_buffer.py",
                        "malar_halo.py",
                        "malar_balance.py",
                        "profile_fit.py",
                        "profile_outline.py",
                        "profile_envelope.py",
                        "profile_cheek.py",
                        "profile_ribbon.py",
                        "profile_normals.py",
                        "surface_profile.py",
                        "commissure_fan.py",
                        "mouth_ribbon.py",
                        "mouth_pressure.py",
                        "mouth_transfer.py",
                        "lip_transition.py",
                        "lip_transfer.py",
                        "chin_sleeve.py",
                        "chin_arc.py",
                        "chin_finish.py",
                        *(("lower_relief.py",) if lower else ()),
                        *(("chin_entry.py",) if entry else ()),
                        *(
                            ("cheek_course.py", "course_fit.py", "course_transfer.py")
                            if course
                            else ()
                        ),
                        *(("jaw_spacing.py",) if spacing else ()),
                        *(("surface_finish.py", "wing_fit.py") if finish else ()),
                        *(
                            ("arc_windows.py", "arc_pressure.py", "lower_arc.py")
                            if finish == "full"
                            else ()
                        ),
                        "sleeve_transfer.py",
                        "sleeve_fit.py",
                        "sleeve_pressure.py",
                        "lower_panel.py",
                        "panel_balance.py",
                        "sleeve_guides.py",
                        "temple_panel.py",
                        "temple_transfer.py",
                        "preauricular.py",
                        "preauricular_transfer.py",
                        *(("temple_return.py",) if temple else ()),
                        *(("malar_step.py",) if step else ()),
                        *(("jaw_bridge.py",) if bridge else ()),
                        *(("chin_sole.py", "sole_material.py") if sole else ()),
                        *(("chin_fan.py", "fan_controls.py") if fan else ()),
                        *finish_modules,
                        *(("lower_lid.py",) if sweep else ()),
                        *(
                            (
                                "orbital_pressure.py",
                                "orbital_balance.py",
                                "orbital_finish.py",
                            )
                            if orbit
                            else ()
                        ),
                        *(
                            ("temporal_pressure.py", "temporal_arc.py")
                            if temporal
                            else ()
                        ),
                        *(
                            (
                                "crown_chart.py",
                                "crown_pressure.py",
                                "crown_normals.py",
                                "crown_transfer.py",
                            )
                            if sparse
                            else ()
                        ),
                    )
                ),
                "    ",
            )
            + "\n    band_chart = []",
        )
        for marker, insertion in [
            (
                "        bmesh.ops.triangulate(bm, faces=list(bm.faces),",
                "        band_source = mark_surface_cells(bm)",
            ),
            (
                '                bmesh.ops.triangulate(bm, faces=radial, quad_method="FIXED")',
                (
                    "                bm.verts.index_update()\n"
                    "                band_chart.extend([v.index for v in q.verts] for q in radial + created)"
                ),
            ),
        ]:
            if source.count(marker) != 1:
                raise ValueError(f"Missing surface source marker {marker}")
            source = source.replace(marker, insertion + "\n" + marker)
        after(
            '        report["lip_roll"] = support_speech(data, _field_system, section_margin, roll=True)',
            "        _requested_blink_share = C.pop('blink_lower_share', None)\n"
            "        transfer_surface_cage(data, report, pinna_prior_normals, band_chart)\n"
            '        report["surface_bands"] = rebuild_surface(data, band_source, band_chart, report["chin_fork_transfer"], C, surface_network, fit_surface_bands, polish_surface, _section_area, detail_domain)\n'
            + ("        finish_reference = " if finish else "        ")
            + 'weave_flanks(data, report["surface_bands"], surface_network, fit_surface_bands, polish_surface, _section_area, inset_layouts, fair_inset, C, orbital_fit, _surface_links, _surface_descent, '
            'report["chin_fork_transfer"], fit_surface_profile, release_commissures, '
            "(fair_profile, outline_stencil, refine_ribbon, fair_inner_cheek, balance_ribbon), "
            "weave_chin, (fork_rails, sleeve_chart, sleeve_layout, sleeve_weights, write_skin_disk, "
            "sleeve_mates, fit_panel, visible_triples, contour_penalty, sleeve_guides, "
            "sleeve_nodes, sleeve_pressure, surround_nodes, surround_pressure, profile_envelope, "
            "weave_mouth, (mouth_chart, mouth_grid, mouth_seed, mouth_project, mouth_diagonals, mouth_pressure), "
            "shoulder_domain, cheek_entry_pressure, balance_nodes, balance_pressure, weave_transition, "
            "(transition_frame, transition_grid, oral_samples, mouth_project, mouth_diagonals, "
            "transition_seed, transition_descent, transition_pressure, skin_quality), "
            "finish_chin, chin_arc_pressure, skin_quality), "
            "weave_temples, (temple_domain, temple_grid, temple_project, temple_pressure, "
            "sleeve_weights, fit_panel, mouth_diagonals, write_skin_disk), "
            'report["ear_panel"], weave_preauricular, (unclaimed_skin, preauricular_domain, '
            "preauricular_grid, preauricular_slots, preauricular_pressure, sleeve_weights, "
            "temple_project, fit_panel, mouth_diagonals, write_skin_disk), fair_canthus, finish_return"
            + (", finish_lower_relief" if lower else "")
            + (
                ", lambda *args: ease_chin_entry(*args, sleeve_weights, relief_routes, relief_shape)"
                if entry
                else ""
            )
            + (
                ", lambda *args: weave_course(*args, surface_network, _surface_links, _surface_descent, "
                "(relief_routes, course_chart, course_topology, course_stencil, "
                "lambda *a: course_fit(*a, lambda *b: course_descent(*b, course_directions), course_measure), "
                "course_guard, course_uv, mouth_project, write_skin_disk, course_coordinates, course_write))"
                if course
                else ""
            )
            + (
                ", lambda *args: space_jaw(*args, (relief_routes, relief_flank, "
                "spacing_chart, spacing_controls, spacing_flip, bridge_split, course_guard, "
                "spacing_tangent, course_uv, lambda *a: spacing_surface(*a, temple_project), "
                "write_skin_disk, course_coordinates, course_write))"
                if spacing
                else ""
            )
            + (
                ", lambda *args: finish_surface(*args, (relief_routes, finish_stencil, "
                "_surface_links, _surface_descent, course_measure, course_descent, course_directions, "
                "course_guard, course_uv, mouth_project, course_coordinates, course_write), "
                "(('upper_wing', wing_chart, wing_fit, (0, 0.5, 1)),"
                + (
                    "('lower_arc', arc_chart, lambda *a: arc_fit(*a, arc_windows, arc_terms), "
                    "(0, .09, .30, .345, .5, .67, .734, .813, 1)),"
                    if finish == "full"
                    else ""
                )
                + "))"
                if finish
                else ""
            )
            + ")",
        )
    return source
