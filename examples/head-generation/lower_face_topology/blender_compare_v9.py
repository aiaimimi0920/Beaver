"""Headless Blender 4.3.2 v8/v9 comparison, MCTC equalization audit, and paired renders."""

import argparse
import json
import sys
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from blender_compare_v2 import _aux_diagnostics, _poly_breakdown, _render_all_modes
from blender_compare_v5 import (
    _eval_obj_mesh_world,
    _evaluate_version,
    _is_isolated_wrong_adj_fail,
    _run_blender_non_identity_transform_check,
    _to_crease_entries,
)
from blender_compare_v6 import _evaluate_v6, _local_density_and_edge_stats
from blender_compare_v7 import _cheek_seam_turn_angles_deg, _evaluate_v7
from blender_compare_v8 import _build_v8_in_blender, _eval_side_chin_metrics, _evaluate_v8
from blender_verify import _load_checkpoint_modules
from fixtures import build_baseline_cage, load_fixture
from lip_crease_audit import (
    compare_lip_boundaries,
    extract_crease_weights,
    measure_authoring_rim_drift_mm,
    measure_lip_boundary,
    run_crease_ablation,
    strip_lip_pts,
)
from metrics import compare_metrics, evaluate_mesh
from topology import build_rebuilt_face_cage as build_default_cage
from topology_v2 import build_rebuilt_face_cage as build_v2_cage
from topology_v3 import build_rebuilt_face_cage as build_v3_cage
from topology_v5 import build_rebuilt_face_cage as build_v5_cage
from topology_v7 import build_rebuilt_face_cage as build_v7_cage
from topology_v8 import build_rebuilt_face_cage as build_v8_cage
from topology_v9 import build_rebuilt_face_blender as build_v9_blender
from topology_v9 import build_rebuilt_face_cage as build_v9_cage
from world_crease_audit import (
    audit_world_creases,
    audit_world_creases_retopology,
    build_world_crease_snapshot,
    make_wrong_adjacent_face_cases,
    permute_mesh_and_creases,
)

FIXTURES = ("retained_baseline", "faye_straight_tapered")
REF_VERSIONS = ("baseline", "previous", "v2", "v3", "candidate")


def _build_v9_in_blender(style: dict) -> dict:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    face, _, mouth, ears, crease_rules = _load_checkpoint_modules(style)
    c, h, y0 = face.C, face.H, face.Y0
    build_report = build_v9_blender(style)
    face.build_eyes()
    shell_obj = next(o for o in face.PARTS if o.name == "Face shell editable half")
    front_count = shell_obj.get("front_surface_face_count", len(shell_obj.data.polygons))
    crease_edges, crease_counts = crease_rules.assign_creases(
        shell_obj, front_count, h, y0, face.width, c
    )
    _, cage_mirrored_faces = _eval_obj_mesh_world(shell_obj)
    half_verts_local = [tuple(v.co) for v in shell_obj.data.vertices]
    matrix_world = [[float(v) for v in row] for row in shell_obj.matrix_world]
    half_verts_world = [tuple(shell_obj.matrix_world @ v.co) for v in shell_obj.data.vertices]
    half_faces = [tuple(p.vertices) for p in shell_obj.data.polygons]
    crease_weights = extract_crease_weights(shell_obj)

    sub = shell_obj.modifiers.new("Semantic quad surface refinement", "SUBSURF")
    sub.subdivision_type = "CATMULL_CLARK"
    sub.levels = style["surface_subdivision_levels"]
    sub.render_levels = sub.levels
    return {
        "shell_obj": shell_obj,
        "sub": sub,
        "mouth_y": y0 + h * c["mouth_height"],
        "build_report": build_report,
        "matrix_world": matrix_world,
        "half_verts_local": half_verts_local,
        "half_verts_world": half_verts_world,
        "half_faces": half_faces,
        "front_count": front_count,
        "cage_mirrored_faces": cage_mirrored_faces,
        "crease_counts": crease_counts,
        "crease_effect": crease_rules.measure_crease_effect(shell_obj, crease_edges),
        "crease_weights": crease_weights,
        "ear_reports": ears.fit_ear_roots(shell_obj),
        "oral_report": mouth.validate_oral_clearance(shell_obj),
    }


def _evaluate_v9(style: dict):
    ctx = _build_v9_in_blender(style)
    verts, faces = _eval_obj_mesh_world(ctx["shell_obj"])
    lip = measure_lip_boundary(verts, faces, ctx["mouth_y"])
    record = {
        "build_report": ctx["build_report"],
        "authoring_polygon_breakdown": {
            "half": _poly_breakdown(ctx["half_faces"]),
            "mirrored": _poly_breakdown(ctx["cage_mirrored_faces"]),
        },
        "evaluated_polygon_breakdown": _poly_breakdown(faces),
        "crease_counts": ctx["crease_counts"],
        "crease_effect": ctx["crease_effect"],
        "ear_roots_matched": [len(r["root_positions"]) for r in ctx["ear_reports"]],
        "oral_clearance": ctx["oral_report"],
        "aux_diagnostics": _aux_diagnostics(verts, faces, style),
        "side_chin_metrics": _eval_side_chin_metrics(verts),
        "lip_boundary": strip_lip_pts(lip),
        "evaluated_metrics": evaluate_mesh(verts, faces, style),
    }
    return record, ctx, lip


def _evaluate_v9_gates(
    runs, comparisons, lip_diffs, world_audits, local_stats, turns, side_chin, aux_flags
):
    v9, base, prev, v2, v5, v6, v7, v8 = (
        runs["v9"], runs["baseline"], runs["previous"], runs["v2"],
        runs["v5"], runs["v6"], runs["v7"], runs["v8"],
    )
    c_topo, c_cr = v9["evaluated_metrics"]["topology"], v9["evaluated_metrics"]["cross_region"]
    b_cr, p_cr, v2_cr, v5_cr, v6_cr, v7_cr, v8_cr = (
        base["evaluated_metrics"]["cross_region"],
        prev["evaluated_metrics"]["cross_region"],
        v2["evaluated_metrics"]["cross_region"],
        v5["evaluated_metrics"]["cross_region"],
        v6["evaluated_metrics"]["cross_region"],
        v7["evaluated_metrics"]["cross_region"],
        v8["evaluated_metrics"]["cross_region"],
    )
    c_cmp, p_cmp, v7_cmp = (
        comparisons["v9_vs_baseline"],
        comparisons["previous_vs_baseline"],
        comparisons["v7_vs_baseline"],
    )
    lb, lv2 = lip_diffs["v9_vs_baseline"], lip_diffs["v9_vs_v2"]
    nit = world_audits["v9_non_identity_transform_self_check"]
    ls5, ls8, ls9 = local_stats["v5"], local_stats["v8"], local_stats["v9"]
    scb, sc7, sc8, sc9 = side_chin["baseline"], side_chin["v7"], side_chin["v8"], side_chin["v9"]

    thresholds = {
        "mctc_area_cv_max_vs_v8": v8_cr["mouth_corner_to_chin_area_cv"],
        "mctc_area_cv_max_vs_v6": v6_cr["mouth_corner_to_chin_area_cv"],
        "mctc_area_cv_max_vs_v2": v2_cr["mouth_corner_to_chin_area_cv"],
        "mctc_area_max_over_min_ratio_vs_v8": 0.92,
        "chin_center_density_lt_v8": v8_cr["chin_center_density_faces_per_cm2"],
        "chin_underside_ar_max_ceiling": round(b_cr["chin_underside_ar_max"] * 0.3, 4),
        "front_silhouette_rms_max_vs_v1_mm": p_cmp["front_silhouette_rms_vs_baseline_mm"],
        "midline_profile_rms_max_vs_v1_mm": p_cmp["midline_profile_rms_vs_baseline_mm"],
        "cheek_first_ring_max_turn_deg": 25.0,
        "side_chin_tip_angle_min_gain_vs_v7_deg": 5.0,
        "side_chin_protrusion_min_drop_vs_v7_mm": 2.0,
        "upper_seam_top12_max_delta_mm": 0.1,
        "authoring_mouth_rim_max_drift_vs_v2_mm": 0.01,
        "lip_corner_abs_dx_vs_base_max_mm": 0.75,
        "lip_corner_3d_dist_vs_base_max_mm": 0.80,
        "lip_corner_3d_dist_vs_v2_max_mm": 0.10,
        "lip_rim_rms_3d_vs_base_max_mm": 0.25,
        "lip_rim_max_3d_vs_base_max_mm": 0.45,
        "lip_mid_gap_abs_delta_vs_base_max_mm": 0.06,
        "retopo_transition_poles_min_x_mm": 35.0,
        "world_crease_endpoint_tol_mm": 4.0,
        "world_aperture_endpoint_tol_mm": 0.05,
        "world_crease_weight_tol": 0.05,
        "world_adj_centroid_tol_mm": 4.5,
        "world_aperture_adj_centroid_tol_mm": 2.0,
        "world_adj_normal_tol_deg": 40.0,
        "world_adj_area_ratio_max": 2.0,
    }
    gates = {
        "default_topology_resolves_to_v3": aux_flags["default_resolves_to_v3"],
        "preserves_v6_v7_v8_reduced_face_count": (
            aux_flags["v9_face_count"] == aux_flags["v8_face_count"] == aux_flags["v7_face_count"] < aux_flags["v5_face_count"]
        ),
        "cheek_first_ring_zigzag_stays_smooth": turns["v9"]["max_turn_deg"] < 25.0,
        "side_chin_tip_rounder_than_v7": (
            sc9["tip_angle_deg"] >= sc7["tip_angle_deg"] + 5.0
            and sc9["tip_protrusion_mm"] <= sc7["tip_protrusion_mm"] - 2.0
            and sc9["tip_angle_deg"] >= scb["tip_angle_deg"]
            and sc9["tip_angle_deg"] >= sc8["tip_angle_deg"]
            and sc9["tip_protrusion_mm"] <= sc8["tip_protrusion_mm"]
        ),
        "midline_improved_vs_v7": (
            c_cmp["midline_profile_rms_vs_baseline_mm"] < v7_cmp["midline_profile_rms_vs_baseline_mm"] - 0.08
        ),
        "retopo_transition_poles_in_outer_cheek": (
            len(ls9["retopo_transition_poles"]) == 4
            and ls9["retopo_transition_poles_min_x_mm"] >= 35.0
            and ls9["chin_interior_non4_count"] <= ls5["chin_interior_non4_count"]
        ),
        "valid_manifold_and_normals": c_cmp["valid_manifold_and_normals"],
        "no_invalid_faces": (
            c_topo["non_manifold_edges"] == 0
            and c_topo["loose_vertices"] == 0
            and c_topo["zero_area_faces"] == 0
            and c_topo["non_finite_vertices"] == 0
            and c_topo["ngon_count"] == 0
            and c_topo["high_valence_poles_ge6"] == 0
            and v9["authoring_polygon_breakdown"]["half"].get("triangles", 0) == 1
        ),
        "boundary_loop_count_preserved": v9["aux_diagnostics"]["boundary_loop_count"] == 4,
        "ear_roots_matched": v9["ear_roots_matched"] == [16, 16],
        "oral_clearance_valid": v9["oral_clearance"]["maximum_signed_distance_m"] < 0.0,
        "front_silhouette_rms_no_worse_than_previous": (
            c_cmp["front_silhouette_rms_vs_baseline_mm"] <= p_cmp["front_silhouette_rms_vs_baseline_mm"]
        ),
        "midline_profile_rms_no_worse_than_previous": (
            c_cmp["midline_profile_rms_vs_baseline_mm"] <= p_cmp["midline_profile_rms_vs_baseline_mm"]
        ),
        "mctc_area_cv_beats_v8_v7_v6_v5_v2": (
            c_cr["mouth_corner_to_chin_area_cv"] < v8_cr["mouth_corner_to_chin_area_cv"]
            and c_cr["mouth_corner_to_chin_area_cv"] < v7_cr["mouth_corner_to_chin_area_cv"]
            and c_cr["mouth_corner_to_chin_area_cv"] < v6_cr["mouth_corner_to_chin_area_cv"]
            and c_cr["mouth_corner_to_chin_area_cv"] < v5_cr["mouth_corner_to_chin_area_cv"]
            and c_cr["mouth_corner_to_chin_area_cv"] <= v2_cr["mouth_corner_to_chin_area_cv"]
            and c_cr["mouth_corner_to_chin_area_cv"] <= b_cr["mouth_corner_to_chin_area_cv"]
            and c_cr["mouth_corner_to_chin_area_cv"] < p_cr["mouth_corner_to_chin_area_cv"]
        ),
        "mctc_max_over_min_beats_v8_and_v2": (
            c_cr["mouth_corner_to_chin_area_max_over_min"] < v8_cr["mouth_corner_to_chin_area_max_over_min"] * 0.92
            and c_cr["mouth_corner_to_chin_area_max_over_min"] <= v2_cr["mouth_corner_to_chin_area_max_over_min"]
        ),
        "chin_center_density_beats_v8_v7_v6_v5_v2": (
            c_cr["chin_center_density_faces_per_cm2"] < v8_cr["chin_center_density_faces_per_cm2"]
            and c_cr["chin_center_density_faces_per_cm2"] < v7_cr["chin_center_density_faces_per_cm2"]
            and c_cr["chin_center_density_faces_per_cm2"] < v6_cr["chin_center_density_faces_per_cm2"]
            and c_cr["chin_center_density_faces_per_cm2"] < v5_cr["chin_center_density_faces_per_cm2"]
            and c_cr["chin_center_density_faces_per_cm2"] <= v2_cr["chin_center_density_faces_per_cm2"]
            and c_cr["chin_center_density_faces_per_cm2"] < b_cr["chin_center_density_faces_per_cm2"] * 0.6
        ),
        "authoring_mctc_ar_max_beats_v8": (
            ls9["mouth_corner_to_chin_front"]["ar_max"] < ls8["mouth_corner_to_chin_front"]["ar_max"]
        ),
        "chin_underside_ar_max_preserved": c_cr["chin_underside_ar_max"] < b_cr["chin_underside_ar_max"] * 0.3,
        "upper_seam_top12_within_threshold": aux_flags["upper_seam_top12_max_delta_mm"] <= 0.1,
        "authoring_mouth_rim_preserved_vs_v2": lip_diffs["authoring_rim_v9_vs_v2"]["max_3d_mm"] <= 0.01,
        "lip_corner_vs_baseline_within_threshold": (
            abs(lb["corner_delta_xyz_mm"][0]) <= 0.75 and lb["corner_3d_dist_mm"] <= 0.80
        ),
        "lip_corner_vs_v2_within_threshold": lv2["corner_3d_dist_mm"] <= 0.10,
        "lip_rim_curve_vs_baseline_within_threshold": lb["rms_3d_mm"] <= 0.25 and lb["max_3d_mm"] <= 0.45,
        "lip_mid_gap_vs_baseline_within_threshold": abs(lb["mid_gap_delta_mm"]) <= 0.06,
        "world_crease_retopology_audit_vs_v2": world_audits["v9_vs_v2_retopology"]["passed"],
        "world_crease_retopology_audit_vs_v8": world_audits["v9_vs_v8_retopology"]["passed"],
        "world_retopo_center_deleted_negative_fails": (
            not world_audits["v9_retopo_center_deleted_negative"]["passed"]
            and not world_audits["v9_retopo_center_deleted_negative"]["retopo_center_chain"]["passed"]
        ),
        "world_audit_permutation_invariance": world_audits["v9_permutation_self_check"]["passed"],
        "world_audit_non_identity_transform_with_matrix_passes": (
            nit["with_matrix_positive"]["passed"]
            and nit["evaluated_world_max_vertex_delta_mm"] <= 0.01
            and nit["evaluated_local_max_vertex_delta_mm"] >= 100.0
            and nit["evaluated_world_lip_delta"]["corner_3d_dist_mm"] <= 0.02
            and abs(nit["evaluated_world_lip_delta"]["mid_gap_delta_mm"]) <= 0.02
        ),
        "world_audit_non_identity_transform_ignored_matrix_fails": not nit["ignored_matrix_local_negative"]["passed"],
        "world_audit_non_identity_transform_shifted_world_fails": not nit["shifted_world_negative"]["passed"],
        "world_audit_deleted_crease_negative_fails": not world_audits["v9_deleted_crease_negative"]["passed"],
        "world_audit_overlapping_face_negative_fails": not world_audits["v9_overlapping_face_negative"]["passed"],
        "world_audit_wrong_adj_flipped_negative_fails": _is_isolated_wrong_adj_fail(
            world_audits["v9_wrong_adj_flipped_negative"]
        ),
        "world_audit_wrong_adj_rewired_negative_fails": _is_isolated_wrong_adj_fail(
            world_audits["v9_wrong_adj_rewired_negative"]
        ),
    }
    return thresholds, gates


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("output/lower-face-topology-v9"))
    args = parser.parse_args(argv)
    out_root = args.out.resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    results, all_passed = {}, True
    for fixture_name in FIXTURES:
        style = load_fixture(fixture_name)
        runs, ctxs, lips, side_chin = {}, {}, {}, {}
        for ver in REF_VERSIONS:
            rec, ctx, lip = _evaluate_version(style, ver)
            key = "v5" if ver == "candidate" else ver
            runs[key], ctxs[key], lips[key] = rec, ctx, lip
            if key == "baseline":
                side_chin["baseline"] = _eval_side_chin_metrics(_eval_obj_mesh_world(ctx["shell_obj"])[0])
        for ver, fn_ev in (("v6", _evaluate_v6), ("v7", _evaluate_v7), ("v8", _evaluate_v8), ("v9", _evaluate_v9)):
            runs[ver], ctxs[ver], lips[ver] = fn_ev(style)
            if ver == "v7":
                side_chin["v7"] = _eval_side_chin_metrics(_eval_obj_mesh_world(ctxs[ver]["shell_obj"])[0])
        side_chin["v8"] = runs["v8"]["side_chin_metrics"]
        side_chin["v9"] = runs["v9"]["side_chin_metrics"]

        base_m = runs["baseline"]["evaluated_metrics"]
        comparisons = {
            f"{ver}_vs_baseline": compare_metrics(base_m, runs[ver]["evaluated_metrics"])
            for ver in ("previous", "v2", "v5", "v6", "v7", "v8", "v9")
        }
        comparisons["v9_vs_v8"] = compare_metrics(runs["v8"]["evaluated_metrics"], runs["v9"]["evaluated_metrics"])
        base_cage, v2_cage, v3_cage, default_cage, v5_cage, v7_cage, v8_cage, v9_cage = (
            build_baseline_cage(style), build_v2_cage(style), build_v3_cage(style),
            build_default_cage(style), build_v5_cage(style), build_v7_cage(style),
            build_v8_cage(style), build_v9_cage(style),
        )
        seam_top12_mm = round(
            max(abs(a - b) for a, b in zip(v9_cage["verts"][v9_cage["top_ids"][12]], base_cage["verts"][6 * 13 + 12]))
            * 1e3,
            6,
        )
        lip_diffs = {f"{v}_vs_baseline": compare_lip_boundaries(lips["baseline"], lips[v]) for v in ("previous", "v2", "v5", "v7", "v8", "v9")}
        lip_diffs["v9_vs_v2"] = compare_lip_boundaries(lips["v2"], lips["v9"])
        lip_diffs["v9_vs_v8"] = compare_lip_boundaries(lips["v8"], lips["v9"])
        lip_diffs["authoring_rim_v9_vs_v2"] = measure_authoring_rim_drift_mm(
            ctxs["v2"]["half_verts_world"], v2_cage["mouth_rim_ids"], ctxs["v9"]["half_verts_world"], v9_cage["mouth_rim_ids"]
        )

        v2_e, v8_e, v9_e = (
            _to_crease_entries(ctxs["v2"]["crease_weights"]),
            _to_crease_entries(ctxs["v8"]["crease_weights"]),
            _to_crease_entries(ctxs["v9"]["crease_weights"]),
        )
        v2_snap = build_world_crease_snapshot(ctxs["v2"]["half_verts_local"], ctxs["v2"]["half_faces"], v2_e, matrix_world=ctxs["v2"]["matrix_world"])
        v8_snap = build_world_crease_snapshot(ctxs["v8"]["half_verts_local"], ctxs["v8"]["half_faces"], v8_e, matrix_world=ctxs["v8"]["matrix_world"])
        v9_snap = build_world_crease_snapshot(ctxs["v9"]["half_verts_local"], ctxs["v9"]["half_faces"], v9_e, matrix_world=ctxs["v9"]["matrix_world"])
        drop_idx = next(i for i, (a, b, _, cat) in enumerate(v9_e) if cat == "center" and 1551.0 <= min(ctxs["v9"]["half_verts_world"][a][2], ctxs["v9"]["half_verts_world"][b][2]) * 1e3 <= 1564.5)
        del_center_snap = build_world_crease_snapshot(ctxs["v9"]["half_verts_local"], ctxs["v9"]["half_faces"], v9_e[:drop_idx] + v9_e[drop_idx + 1 :], matrix_world=ctxs["v9"]["matrix_world"])
        pv, pf, pc = permute_mesh_and_creases(ctxs["v9"]["half_verts_world"], ctxs["v9"]["half_faces"], v9_e)
        perm_snap = build_world_crease_snapshot(pv, pf, pc)
        del_snap = build_world_crease_snapshot(ctxs["v9"]["half_verts_world"], ctxs["v9"]["half_faces"], v9_e[1:])
        n0 = len(ctxs["v9"]["half_verts_world"])
        ovl_verts = list(ctxs["v9"]["half_verts_world"]) + [ctxs["v9"]["half_verts_world"][i] for i in ctxs["v9"]["half_faces"][0]]
        ovl_snap = build_world_crease_snapshot(ovl_verts, list(ctxs["v9"]["half_faces"]) + [(n0, n0 + 1, n0 + 2, n0 + 3)], v9_e)
        wrong_cases = make_wrong_adjacent_face_cases(ctxs["v9"]["half_verts_world"], ctxs["v9"]["half_faces"], v9_e)
        world_audits = {
            "v9_vs_v2_retopology": audit_world_creases_retopology(v2_snap, v9_snap),
            "v9_vs_v8_retopology": audit_world_creases_retopology(v8_snap, v9_snap),
            "v9_retopo_center_deleted_negative": audit_world_creases_retopology(v8_snap, del_center_snap),
            "v9_permutation_self_check": audit_world_creases(
                v9_snap, perm_snap, endpoint_tol_mm=0.01, aperture_endpoint_tol_mm=0.01, weight_tol=0.0,
                adj_centroid_tol_mm=0.01, aperture_adj_centroid_tol_mm=0.01, adj_normal_tol_deg=0.05, adj_area_ratio_max=1.001,
            ),
            "v9_non_identity_transform_self_check": _run_blender_non_identity_transform_check(
                ctxs["v9"]["shell_obj"], ctxs["v9"], v9_snap, lips["v9"]
            ),
            "v9_deleted_crease_negative": audit_world_creases(v9_snap, del_snap),
            "v9_overlapping_face_negative": audit_world_creases(v9_snap, ovl_snap),
            "v9_wrong_adj_flipped_negative": audit_world_creases(v9_snap, build_world_crease_snapshot(*wrong_cases["flipped_normal"])),
            "v9_wrong_adj_rewired_negative": audit_world_creases(v9_snap, build_world_crease_snapshot(*wrong_cases["rewired_opposite_verts"])),
        }
        crease_ablation = run_crease_ablation(
            ctxs["v9"]["shell_obj"], style, ctxs["v9"]["mouth_y"], base_m, lips["baseline"],
            ctxs["v2"]["crease_weights"], _eval_obj_mesh_world, evaluate_mesh, compare_metrics,
        )
        local_stats = {
            "v5": _local_density_and_edge_stats(ctxs["v5"]["half_verts_world"], ctxs["v5"]["half_faces"], v5_cage["front_count"]),
            "v7": _local_density_and_edge_stats(ctxs["v7"]["half_verts_world"], ctxs["v7"]["half_faces"], v7_cage["front_count"]),
            "v8": _local_density_and_edge_stats(ctxs["v8"]["half_verts_world"], ctxs["v8"]["half_faces"], v8_cage["front_count"]),
            "v9": _local_density_and_edge_stats(ctxs["v9"]["half_verts_world"], ctxs["v9"]["half_faces"], v9_cage["front_count"]),
        }
        turns = {
            "v8": _cheek_seam_turn_angles_deg(ctxs["v8"]["half_verts_world"], ctxs["v8"]["half_faces"][: v8_cage["front_count"]], v8_cage["top_ids"]),
            "v9": _cheek_seam_turn_angles_deg(ctxs["v9"]["half_verts_world"], ctxs["v9"]["half_faces"][: v9_cage["front_count"]], v9_cage["top_ids"]),
        }
        aux_flags = {
            "default_resolves_to_v3": default_cage == v3_cage and default_cage["verts"] != v9_cage["verts"],
            "v5_face_count": len(ctxs["v5"]["half_faces"]),
            "v7_face_count": len(ctxs["v7"]["half_faces"]),
            "v8_face_count": len(ctxs["v8"]["half_faces"]),
            "v9_face_count": len(ctxs["v9"]["half_faces"]),
            "upper_seam_top12_max_delta_mm": seam_top12_mm,
        }
        thresholds, gates = _evaluate_v9_gates(
            runs, comparisons, lip_diffs, world_audits, local_stats, turns, side_chin, aux_flags
        )
        fixture_passed = all(gates.values())
        all_passed = all_passed and fixture_passed
        results[fixture_name] = {
            **runs, "comparisons": comparisons, "lip_diffs": lip_diffs, "world_crease_audits": world_audits,
            "local_density_and_edge_stats": local_stats, "cheek_seam_turn_angles_deg": turns,
            "side_chin_comparison": side_chin, "crease_ablation": crease_ablation,
            "upper_seam_top12_max_delta_mm": seam_top12_mm, "thresholds": thresholds,
            "gate_checks": gates, "fixture_passed": fixture_passed, "renders": {},
        }

    if all_passed:
        for fixture_name in FIXTURES:
            style = load_fixture(fixture_name)
            ctx_v8 = _build_v8_in_blender(style)
            r_v8 = _render_all_modes(ctx_v8["shell_obj"], ctx_v8["sub"], out_root / fixture_name, "v8")
            ctx_v9 = _build_v9_in_blender(style)
            r_v9 = _render_all_modes(ctx_v9["shell_obj"], ctx_v9["sub"], out_root / fixture_name, "v9")
            results[fixture_name]["renders"] = {"v8": r_v8, "v9": r_v9}

    payload = {
        "all_passed": all_passed,
        "default_topology_module": "topology.py (v3)",
        "reference_candidate_module": "topology_v8.py (v8)",
        "candidate_topology_module": "topology_v9.py (v9)",
        "coordinate_space": "world (matrix_world applied)",
        "fixtures": results,
    }
    report_path = out_root / "comparison_report_v9.json"
    report_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    summary = {
        fn: {
            "fixture_passed": results[fn]["fixture_passed"],
            "failed_gates": [k for k, v in results[fn]["gate_checks"].items() if not v],
            "side_chin_comparison": results[fn]["side_chin_comparison"],
            "cheek_seam_turn_angles_deg": results[fn]["cheek_seam_turn_angles_deg"],
        }
        for fn in FIXTURES
    }
    print("COMPARISON_V9_SUMMARY:", json.dumps(summary, indent=2))
    print("ALL_PASSED:", all_passed, "REPORT_PATH:", str(report_path))
    if not all_passed:
        sys.exit(2)


if __name__ == "__main__":
    main()
