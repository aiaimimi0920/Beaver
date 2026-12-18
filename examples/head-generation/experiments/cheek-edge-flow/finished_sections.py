"""Generate complete, ordered finishes and their replayable intermediate recipes."""

FACE_PASSES = (
    "envelope",
    "cuts",
    "polish",
    "arch",
    "junction",
    "glide",
    "shoulder",
    "brow",
    "medial",
    "wing",
    "relay",
    "weave",
    "roll",
    "crossing",
    "lateral",
    "nasal",
    "ribbons",
    "mentum",
    "pinna",
    "volume",
    "vault",
    "lobe",
    "caps",
    "taper",
    "contour",
    "full",
)


def face_sections(stage, fan):
    if stage is None:
        return (), ""
    if not fan or stage not in FACE_PASSES:
        raise ValueError("Unknown face finish or missing chin fan")
    # Keep module selection and its call adjacent. No partials are injected
    # after build_blink_shapes: both keys must see precisely the same base.
    # These are alternative ear charts, never two successive ear installs.
    level = FACE_PASSES.index(stage)
    vaulted = level >= FACE_PASSES.index("vault")
    rolled = level >= FACE_PASSES.index("lobe")
    capped = level >= FACE_PASSES.index("caps")
    ear = (
        ", volume=(pinna_seat, pinna_shell, pinna_depth, pinna_attachment)"
        ', attachments=report["ear_root_fit"]'
        if level >= FACE_PASSES.index("volume")
        else ""
    )
    if vaulted:
        ear += ", vault=pinna_vault"
    fit = "pinna_lobe_fit(pinna_fair)" if rolled else "pinna_fair"
    if capped:
        ear += ", caps=pinna_caps"
    if stage == "taper":
        ear += ", taper=pinna_taper"
    if stage in ("contour", "full"):
        ear += ", contour=(pinna_contour, pinna_sweep, pinna_bridge, pinna_bridge_uv)"
    calls = [
        (
            "jaw_envelope.py",
            (
                'report["surface_crown"]["jaw_envelope"] = finish_jaw_envelope('
                'data, report["surface_bands"], report["surface_crown"], final_offsets, '
                "C, faceuv, surface_network, (relief_routes, relief_axis, relief_shape, "
                "envelope_chart, envelope_controls, envelope_notch))"
            ),
        ),
        (
            "jaw_diagonal.py",
            (
                'corner_normals = finish_jaw_diagonal(data, report["surface_crown"], '
                "corner_normals, write_skin_disk, jaw_split)"
            ),
        ),
        (
            "jaw_polish.py",
            (
                'report["surface_crown"]["jaw_polish"] = finish_jaw_envelope('
                'data, report["surface_bands"], report["surface_crown"], final_offsets, '
                "C, faceuv, surface_network, (relief_routes, relief_axis, relief_shape, "
                "envelope_chart, polish_controls, envelope_notch), "
                "polish=(polish_chart, oblique_chart))"
            ),
        ),
        (
            "temple_arch.py",
            (
                'report["surface_crown"]["temple_arch"] = finish_temple_arch('
                'data, report["surface_bands"], report["surface_crown"], final_offsets, '
                "C, faceuv, surface_network, (relief_routes, relief_shape, temporal_chart, "
                "arch_stations, arch_controls, preserve_blink, install_projected_skin))"
            ),
        ),
        (
            "lid_junction.py",
            (
                'corner_normals = finish_orbits(data, report["surface_bands"], '
                'report["surface_crown"], corner_normals, final_offsets, C, faceuv, surface_network, '
                "(relief_routes, orbital_chart, fit_lid_junction, orbital_controls, orbital_material, "
                "mouth_project, crown_decode, crown_quantize, orbital_rim), junction=True)"
            ),
        ),
        (
            "upper_glide.py",
            (
                'report["surface_crown"]["upper_glide"] = finish_upper_glide('
                'data, report["surface_crown"], final_offsets, C, faceuv, '
                "(glide_stations, glide_handles, orbital_controls, install_projected_skin))"
            ),
        ),
        (
            "chin_shoulder.py",
            (
                'report["surface_crown"]["chin_shoulder"] = finish_chin_shoulder('
                'data, report["surface_crown"], final_offsets, C, faceuv, surface_network, '
                "(relief_routes, relief_shape, shoulder_stations, shoulder_handles, "
                "install_projected_skin))"
            ),
        ),
        (
            "brow_flow.py",
            (
                'corner_normals = finish_brow_flow(data, report["surface_crown"], '
                "corner_normals, final_offsets, C, faceuv, surface_network, "
                "(brow_chart, brow_handles, crown_project, crown_decode, "
                "crown_quantize, write_skin_disk))"
            ),
        ),
        (
            "medial_fan.py",
            (
                'corner_normals = finish_orbits(data, report["surface_bands"], '
                'report["surface_crown"], corner_normals, final_offsets, C, faceuv, surface_network, '
                "(relief_routes, medial_stations, medial_handles, orbital_controls, orbital_material, "
                "mouth_project, crown_decode, crown_quantize, orbital_rim), medial=True)"
            ),
        ),
        (
            "wing_turn.py",
            (
                'corner_normals = finish_wing_turn(data, report["surface_bands"], '
                'report["surface_crown"], corner_normals, final_offsets, C, faceuv, surface_network, '
                "(relief_routes, relief_shape, wing_stations, wing_handles, orbital_material, "
                "mouth_project, crown_decode, crown_quantize, orbital_rim))"
            ),
        ),
        (
            "upper_relay.py",
            (
                'corner_normals = finish_orbits(data, report["surface_bands"], '
                'report["surface_crown"], corner_normals, final_offsets, C, faceuv, surface_network, '
                "(relief_routes, relay_stations, relay_handles, orbital_controls, orbital_material, "
                "mouth_project, crown_decode, crown_quantize, orbital_rim), relay=True)"
            ),
        ),
        (
            "malar_weave.py",
            (
                'corner_normals = finish_malar_weave(data, report["surface_crown"], '
                "corner_normals, final_offsets, C, faceuv, surface_network, "
                "(relief_routes, relief_shape, malar_chart, malar_handles, malar_endpoints, "
                "jaw_split, orbital_material, mouth_project, crown_decode, crown_quantize, "
                "orbital_rim, write_skin_disk))"
            ),
        ),
        (
            "chin_roll.py",
            (
                'report["surface_crown"]["chin_roll"] = finish_chin_roll('
                'data, report["surface_crown"], final_offsets, C, faceuv, surface_network, '
                "(relief_routes, relief_shape, roll_stations, roll_handles, "
                "envelope_notch, install_projected_skin))"
            ),
        ),
        (
            "malar_crossing.py",
            (
                'corner_normals = finish_malar_crossing(data, report["surface_crown"], '
                "corner_normals, final_offsets, C, faceuv, surface_network, "
                "(unclaimed_skin, relief_routes, crossing_cell, crossing_stations, "
                "crossing_handles, orbital_material, temple_project, crown_decode, "
                "crown_quantize, orbital_rim))"
            ),
        ),
        (
            "lateral_blink.py",
            (
                'corner_normals = finish_lower_blink(data, report["surface_crown"], '
                "corner_normals, final_offsets, C, faceuv, surface_network, "
                "(relief_routes, lateral_stations, lateral_handles, orbital_controls, "
                "orbital_material, mouth_project, crown_decode, crown_quantize, orbital_rim))"
            ),
        ),
        (
            "nasal_blink.py",
            (
                'corner_normals = finish_lower_blink(data, report["surface_crown"], '
                "corner_normals, final_offsets, C, faceuv, surface_network, "
                "(relief_routes, medial_stations, nasal_handles, orbital_controls, "
                "orbital_material, mouth_project, crown_decode, crown_quantize, orbital_rim), "
                "nasal=True)"
            ),
        ),
        (
            "ribbon_finish.py",
            (
                'corner_normals = finish_ribbons(data, report["surface_crown"], '
                "corner_normals, final_offsets, C, faceuv, "
                "(ribbon_charts, ribbon_grid, ribbon_surface, (superciliary_field, "
                "ribbon_seed, ribbon_sample, crown_project, temple_project, ribbon_fair, "
                "surface_network, _surface_descent), ribbon_cuts, ribbon_keys, "
                "ribbon_maps, ribbon_atlas, ribbon_light, install_ribbons, "
                "crown_decode, crown_quantize))"
            ),
        ),
        (
            "mental_finish.py",
            (
                'corner_normals = finish_mentum(data, report["surface_crown"], '
                "corner_normals, final_offsets, C, faceuv, "
                "(ribbon_charts, mental_chart, mental_grid, mental_surface, "
                "(surface_network, ribbon_sample, _surface_ops, _surface_descent, mental_pressure), "
                "ribbon_cuts, ribbon_keys, ribbon_maps, ribbon_atlas, mental_light, "
                "install_ribbons, crown_decode, crown_quantize))"
            ),
        ),
        (
            "pinna_finish.py",
            (
                'corner_normals = finish_pinna(data, report["surface_crown"], '
                "corner_normals, final_offsets, faceuv, "
                f"(pinna_root, pinna_form, pinna_weave, {fit}, (surface_network, "
                "pinna_split, fit_panel, _surface_links, _surface_descent, pinna_pressure), "
                "pinna_detail, pinna_maps, pinna_light, install_ribbons, crown_decode, crown_quantize)"
                f"{ear})"
            ),
        ),
    ]
    portion = calls[: FACE_PASSES.index("pinna" if ear else stage) + 1]
    modules = tuple(name for name, _ in portion)
    if "brow_flow.py" in modules:
        modules += ("brow_chart.py",)
    if "malar_weave.py" in modules:
        modules += ("malar_chart.py",)
    if "ribbon_finish.py" in modules:
        modules += (
            "ribbon_charts.py",
            "ribbon_grid.py",
            "ribbon_profile.py",
            "ribbon_fair.py",
            "ribbon_surface.py",
            "ribbon_cuts.py",
            "ribbon_channels.py",
        )
    if "mental_finish.py" in modules:
        modules += (
            "mental_grid.py",
            "mental_pressure.py",
            "mental_surface.py",
            "mental_light.py",
        )
    if "pinna_finish.py" in modules:
        modules += (
            "pinna_form.py",
            "pinna_cage.py",
            "pinna_fair.py",
            "pinna_channels.py",
        )
    if ear:
        modules += ("pinna_seat.py", "pinna_depth.py")
    if vaulted:
        modules += ("pinna_vault.py",)
    if rolled:
        modules += ("pinna_lobe.py",)
    if capped:
        modules += ("pinna_caps.py",)
    if stage == "taper":
        modules += ("pinna_taper.py",)
    if stage in ("contour", "full"):
        modules += ("pinna_contour.py", "pinna_sweep.py", "pinna_bridge.py")
    if stage == "full":
        modules += ("oral_aperture.py",)
        portion.append(
            (
                "oral_aperture.py",
                (
                    'corner_normals = finish_aperture(data, report["surface_crown"], '
                    "corner_normals, final_offsets, faceuv, "
                    "(oral_rails, oral_ellipse, oral_courses, oral_fair, "
                    "oral_tongue, oral_mapping, _section_area))"
                ),
            )
        )
    return modules, "".join(f"        {call}\n" for _, call in portion)
