"""Headless Blender 4.3.2 v6/v7 comparison, cheek turn/density audit, and paired renders."""

import argparse
import json
import math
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
from blender_compare_v6 import _build_v6_in_blender, _evaluate_v6, _local_density_and_edge_stats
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
from topology_v6 import build_rebuilt_face_cage as build_v6_cage
from topology_v7 import build_rebuilt_face_blender as build_v7_blender
from topology_v7 import build_rebuilt_face_cage as build_v7_cage
from world_crease_audit import (
    audit_world_creases,
    audit_world_creases_retopology,
    build_world_crease_snapshot,
    make_wrong_adjacent_face_cases,
    permute_mesh_and_creases,
)

FIXTURES = ("retained_baseline", "faye_straight_tapered")
REF_VERSIONS = ("baseline", "previous", "v2", "v3", "candidate")


def _cheek_seam_turn_angles_deg(verts: list, faces: list, top_ids: list) -> dict:
    """Measure front-view (x, z) turn angles across top_ids[5..10] between upper and lower edges."""
    adj = {}
    for f in faces:
        for a, b in zip(f, f[1:] + f[:1]):
            adj.setdefault(a, set()).add(b)
            adj.setdefault(b, set()).add(a)
    per_col = {}
    for col_idx in range(5, 11):
        vi = top_ids[col_idx]
        vt = verts[vi]
        above = [n for n in adj.get(vi, ()) if verts[n][2] > vt[2] + 1e-4]
        below = [n for n in adj.get(vi, ()) if verts[n][2] < vt[2] - 1e-4]
        if above and below:
            va = min(above, key=lambda n: abs(verts[n][0] - vt[0]))
            vb = min(below, key=lambda n: abs(verts[n][0] - vt[0]))
            ux, uz = vt[0] - verts[va][0], vt[2] - verts[va][2]
            wx, wz = verts[vb][0] - vt[0], verts[vb][2] - vt[2]
            lu, lw = math.hypot(ux, uz), math.hypot(wx, wz)
            if lu > 1e-9 and lw > 1e-9:
                dot = max(-1.0, min(1.0, (ux * wx + uz * wz) / (lu * lw)))
                per_col[f"top_{col_idx}"] = round(math.degrees(math.acos(dot)), 2)
    return {
        "by_column_deg": per_col,
        "max_turn_deg": max(per_col.values(), default=0.0),
    }


def _build_v7_in_blender(style: dict) -> dict:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    face, _, mouth, ears, crease_rules = _load_checkpoint_modules(style)
    c, h, y0 = face.C, face.H, face.Y0
    build_report = build_v7_blender(style)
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


def _evaluate_v7(style: dict):
    ctx = _build_v7_in_blender(style)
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
        "lip_boundary": strip_lip_pts(lip),
        "evaluated_metrics": evaluate_mesh(verts, faces, style),
    }
    return record, ctx, lip


def _evaluate_v7_gates(runs, comparisons, lip_diffs, world_audits, local_stats, turns, aux_flags):
    v7, base, prev, v2, v5, v6 = runs["v7"], runs["baseline"], runs["previous"], runs["v2"], runs["v5"], runs["v6"]
    c_topo, c_cr = v7["evaluated_metrics"]["topology"], v7["evaluated_metrics"]["cross_region"]
    b_cr, p_cr, v2_cr, v5_cr, v6_cr = (
        base["evaluated_metrics"]["cross_region"],
        prev["evaluated_metrics"]["cross_region"],
        v2["evaluated_metrics"]["cross_region"],
        v5["evaluated_metrics"]["cross_region"],
        v6["evaluated_metrics"]["cross_region"],
    )
    c_cmp, p_cmp, v6_cmp = (
        comparisons["v7_vs_baseline"],
        comparisons["previous_vs_baseline"],
        comparisons["v6_vs_baseline"],
    )
    lb, lv2 = lip_diffs["v7_vs_baseline"], lip_diffs["v7_vs_v2"]
    nit = world_audits["v7_non_identity_transform_self_check"]
    ls5, ls6, ls7 = local_stats["v5"], local_stats["v6"], local_stats["v7"]

    thresholds = {
        "mctc_area_cv_max_vs_v2": v2_cr["mouth_corner_to_chin_area_cv"],
        "mctc_area_cv_lt_v5": v5_cr["mouth_corner_to_chin_area_cv"],
        "mctc_area_max_over_min_max_vs_v2": v2_cr["mouth_corner_to_chin_area_max_over_min"],
        "chin_center_density_max_vs_v2": v2_cr["chin_center_density_faces_per_cm2"],
        "chin_center_density_lt_v5": v5_cr["chin_center_density_faces_per_cm2"],
        "chin_underside_ar_max_ceiling": round(b_cr["chin_underside_ar_max"] * 0.3, 4),
        "front_silhouette_rms_max_vs_v1_mm": p_cmp["front_silhouette_rms_vs_baseline_mm"],
        "midline_profile_rms_max_vs_v1_mm": p_cmp["midline_profile_rms_vs_baseline_mm"],
        "cheek_first_ring_max_turn_deg": 25.0,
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
        "preserves_v6_reduced_face_count": (
            aux_flags["v7_face_count"] == aux_flags["v6_face_count"] < aux_flags["v5_face_count"]
        ),
        "cheek_first_ring_zigzag_reduced_vs_v6": (
            turns["v7"]["max_turn_deg"] < 25.0
            and turns["v7"]["max_turn_deg"] < turns["v6"]["max_turn_deg"] - 20.0
        ),
        "contour_and_midline_improved_vs_v6": (
            c_cmp["front_silhouette_rms_vs_baseline_mm"] <= v6_cmp["front_silhouette_rms_vs_baseline_mm"]
            and c_cmp["midline_profile_rms_vs_baseline_mm"] <= v6_cmp["midline_profile_rms_vs_baseline_mm"]
        ),
        "under_lip_midline_ar_improved_vs_v6": (
            ls7["under_lip_midline"]["ar_max"] < ls6["under_lip_midline"]["ar_max"] < ls5["under_lip_midline"]["ar_max"]
        ),
        "retopo_transition_poles_in_outer_cheek": (
            len(ls7["retopo_transition_poles"]) == 4
            and ls7["retopo_transition_poles_min_x_mm"] >= 35.0
            and ls7["chin_interior_non4_count"] <= ls5["chin_interior_non4_count"]
        ),
        "valid_manifold_and_normals": c_cmp["valid_manifold_and_normals"],
        "no_invalid_faces": (
            c_topo["non_manifold_edges"] == 0
            and c_topo["loose_vertices"] == 0
            and c_topo["zero_area_faces"] == 0
            and c_topo["non_finite_vertices"] == 0
            and c_topo["ngon_count"] == 0
            and c_topo["high_valence_poles_ge6"] == 0
            and v7["authoring_polygon_breakdown"]["half"].get("triangles", 0) == 1
        ),
        "boundary_loop_count_preserved": v7["aux_diagnostics"]["boundary_loop_count"] == 4,
        "ear_roots_matched": v7["ear_roots_matched"] == [16, 16],
        "oral_clearance_valid": v7["oral_clearance"]["maximum_signed_distance_m"] < 0.0,
        "front_silhouette_rms_no_worse_than_previous": (
            c_cmp["front_silhouette_rms_vs_baseline_mm"] <= p_cmp["front_silhouette_rms_vs_baseline_mm"]
        ),
        "midline_profile_rms_no_worse_than_previous": (
            c_cmp["midline_profile_rms_vs_baseline_mm"] <= p_cmp["midline_profile_rms_vs_baseline_mm"]
        ),
        "mctc_area_cv_beats_v5_and_v2": (
            c_cr["mouth_corner_to_chin_area_cv"] < v5_cr["mouth_corner_to_chin_area_cv"]
            and c_cr["mouth_corner_to_chin_area_cv"] <= v2_cr["mouth_corner_to_chin_area_cv"]
            and c_cr["mouth_corner_to_chin_area_cv"] <= b_cr["mouth_corner_to_chin_area_cv"]
            and c_cr["mouth_corner_to_chin_area_cv"] < p_cr["mouth_corner_to_chin_area_cv"]
        ),
        "mctc_max_over_min_improved_vs_v6_and_v2": (
            c_cr["mouth_corner_to_chin_area_max_over_min"] < v6_cr["mouth_corner_to_chin_area_max_over_min"]
            and c_cr["mouth_corner_to_chin_area_max_over_min"] <= v2_cr["mouth_corner_to_chin_area_max_over_min"]
        ),
        "chin_center_density_beats_v5_and_v2": (
            c_cr["chin_center_density_faces_per_cm2"] < v5_cr["chin_center_density_faces_per_cm2"]
            and c_cr["chin_center_density_faces_per_cm2"] <= v2_cr["chin_center_density_faces_per_cm2"]
            and c_cr["chin_center_density_faces_per_cm2"] < b_cr["chin_center_density_faces_per_cm2"] * 0.6
        ),
        "chin_underside_ar_max_preserved": c_cr["chin_underside_ar_max"] < b_cr["chin_underside_ar_max"] * 0.3,
        "upper_seam_top12_within_threshold": aux_flags["upper_seam_top12_max_delta_mm"] <= 0.1,
        "authoring_mouth_rim_preserved_vs_v2": lip_diffs["authoring_rim_v7_vs_v2"]["max_3d_mm"] <= 0.01,
        "lip_corner_vs_baseline_within_threshold": (
            abs(lb["corner_delta_xyz_mm"][0]) <= 0.75 and lb["corner_3d_dist_mm"] <= 0.80
        ),
        "lip_corner_vs_v2_within_threshold": lv2["corner_3d_dist_mm"] <= 0.10,
        "lip_rim_curve_vs_baseline_within_threshold": lb["rms_3d_mm"] <= 0.25 and lb["max_3d_mm"] <= 0.45,
        "lip_mid_gap_vs_baseline_within_threshold": abs(lb["mid_gap_delta_mm"]) <= 0.06,
        "world_crease_retopology_audit_vs_v2": world_audits["v7_vs_v2_retopology"]["passed"],
        "world_crease_retopology_audit_vs_v6": world_audits["v7_vs_v6_retopology"]["passed"],
        "world_retopo_center_deleted_negative_fails": (
            not world_audits["v7_retopo_center_deleted_negative"]["passed"]
            and not world_audits["v7_retopo_center_deleted_negative"]["retopo_center_chain"]["passed"]
        ),
        "world_audit_permutation_invariance": world_audits["v7_permutation_self_check"]["passed"],
        "world_audit_non_identity_transform_with_matrix_passes": (
            nit["with_matrix_positive"]["passed"]
            and nit["evaluated_world_max_vertex_delta_mm"] <= 0.01
            and nit["evaluated_local_max_vertex_delta_mm"] >= 100.0
            and nit["evaluated_world_lip_delta"]["corner_3d_dist_mm"] <= 0.02
            and abs(nit["evaluated_world_lip_delta"]["mid_gap_delta_mm"]) <= 0.02
        ),
        "world_audit_non_identity_transform_ignored_matrix_fails": not nit["ignored_matrix_local_negative"]["passed"],
        "world_audit_non_identity_transform_shifted_world_fails": not nit["shifted_world_negative"]["passed"],
        "world_audit_deleted_crease_negative_fails": not world_audits["v7_deleted_crease_negative"]["passed"],
        "world_audit_overlapping_face_negative_fails": not world_audits["v7_overlapping_face_negative"]["passed"],
        "world_audit_wrong_adj_flipped_negative_fails": _is_isolated_wrong_adj_fail(
            world_audits["v7_wrong_adj_flipped_negative"]
        ),
        "world_audit_wrong_adj_rewired_negative_fails": _is_isolated_wrong_adj_fail(
            world_audits["v7_wrong_adj_rewired_negative"]
        ),
    }
    return thresholds, gates


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("output/lower-face-topology-v7"))
    args = parser.parse_args(argv)
    out_root = args.out.resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    results, all_passed = {}, True
    for fixture_name in FIXTURES:
        style = load_fixture(fixture_name)
        runs, ctxs, lips = {}, {}, {}
        for ver in REF_VERSIONS:
            rec, ctx, lip = _evaluate_version(style, ver)
            key = "v5" if ver == "candidate" else ver
            runs[key], ctxs[key], lips[key] = rec, ctx, lip
        runs["v6"], ctxs["v6"], lips["v6"] = _evaluate_v6(style)
        runs["v7"], ctxs["v7"], lips["v7"] = _evaluate_v7(style)

        base_m = runs["baseline"]["evaluated_metrics"]
        comparisons = {
            "previous_vs_baseline": compare_metrics(base_m, runs["previous"]["evaluated_metrics"]),
            "v2_vs_baseline": compare_metrics(base_m, runs["v2"]["evaluated_metrics"]),
            "v5_vs_baseline": compare_metrics(base_m, runs["v5"]["evaluated_metrics"]),
            "v6_vs_baseline": compare_metrics(base_m, runs["v6"]["evaluated_metrics"]),
            "v7_vs_baseline": compare_metrics(base_m, runs["v7"]["evaluated_metrics"]),
            "v7_vs_v6": compare_metrics(runs["v6"]["evaluated_metrics"], runs["v7"]["evaluated_metrics"]),
        }
        base_cage, v2_cage, v3_cage, default_cage, v5_cage, v6_cage, v7_cage = (
            build_baseline_cage(style), build_v2_cage(style), build_v3_cage(style),
            build_default_cage(style), build_v5_cage(style), build_v6_cage(style), build_v7_cage(style),
        )
        seam_top12_mm = round(
            max(abs(a - b) for a, b in zip(v7_cage["verts"][v7_cage["top_ids"][12]], base_cage["verts"][6 * 13 + 12]))
            * 1e3,
            6,
        )
        lip_diffs = {f"{v}_vs_baseline": compare_lip_boundaries(lips["baseline"], lips[v]) for v in ("previous", "v2", "v5", "v6", "v7")}
        lip_diffs["v7_vs_v2"] = compare_lip_boundaries(lips["v2"], lips["v7"])
        lip_diffs["v7_vs_v6"] = compare_lip_boundaries(lips["v6"], lips["v7"])
        lip_diffs["authoring_rim_v7_vs_v2"] = measure_authoring_rim_drift_mm(
            ctxs["v2"]["half_verts_world"], v2_cage["mouth_rim_ids"], ctxs["v7"]["half_verts_world"], v7_cage["mouth_rim_ids"]
        )

        v2_e, v6_e, v7_e = _to_crease_entries(ctxs["v2"]["crease_weights"]), _to_crease_entries(ctxs["v6"]["crease_weights"]), _to_crease_entries(ctxs["v7"]["crease_weights"])
        v2_snap = build_world_crease_snapshot(ctxs["v2"]["half_verts_local"], ctxs["v2"]["half_faces"], v2_e, matrix_world=ctxs["v2"]["matrix_world"])
        v6_snap = build_world_crease_snapshot(ctxs["v6"]["half_verts_local"], ctxs["v6"]["half_faces"], v6_e, matrix_world=ctxs["v6"]["matrix_world"])
        v7_snap = build_world_crease_snapshot(ctxs["v7"]["half_verts_local"], ctxs["v7"]["half_faces"], v7_e, matrix_world=ctxs["v7"]["matrix_world"])

        drop_idx = next(i for i, (a, b, _, cat) in enumerate(v7_e) if cat == "center" and 1551.0 <= min(ctxs["v7"]["half_verts_world"][a][2], ctxs["v7"]["half_verts_world"][b][2]) * 1e3 <= 1564.5)
        del_center_snap = build_world_crease_snapshot(ctxs["v7"]["half_verts_local"], ctxs["v7"]["half_faces"], v7_e[:drop_idx] + v7_e[drop_idx + 1 :], matrix_world=ctxs["v7"]["matrix_world"])
        pv, pf, pc = permute_mesh_and_creases(ctxs["v7"]["half_verts_world"], ctxs["v7"]["half_faces"], v7_e)
        perm_snap = build_world_crease_snapshot(pv, pf, pc)
        del_snap = build_world_crease_snapshot(ctxs["v7"]["half_verts_world"], ctxs["v7"]["half_faces"], v7_e[1:])
        n0 = len(ctxs["v7"]["half_verts_world"])
        ovl_verts = list(ctxs["v7"]["half_verts_world"]) + [ctxs["v7"]["half_verts_world"][i] for i in ctxs["v7"]["half_faces"][0]]
        ovl_snap = build_world_crease_snapshot(ovl_verts, list(ctxs["v7"]["half_faces"]) + [(n0, n0 + 1, n0 + 2, n0 + 3)], v7_e)
        wrong_cases = make_wrong_adjacent_face_cases(ctxs["v7"]["half_verts_world"], ctxs["v7"]["half_faces"], v7_e)
        world_audits = {
            "v7_vs_v2_retopology": audit_world_creases_retopology(v2_snap, v7_snap),
            "v7_vs_v6_retopology": audit_world_creases_retopology(v6_snap, v7_snap),
            "v7_retopo_center_deleted_negative": audit_world_creases_retopology(v6_snap, del_center_snap),
            "v7_permutation_self_check": audit_world_creases(
                v7_snap, perm_snap, endpoint_tol_mm=0.01, aperture_endpoint_tol_mm=0.01, weight_tol=0.0,
                adj_centroid_tol_mm=0.01, aperture_adj_centroid_tol_mm=0.01, adj_normal_tol_deg=0.05, adj_area_ratio_max=1.001,
            ),
            "v7_non_identity_transform_self_check": _run_blender_non_identity_transform_check(
                ctxs["v7"]["shell_obj"], ctxs["v7"], v7_snap, lips["v7"]
            ),
            "v7_deleted_crease_negative": audit_world_creases(v7_snap, del_snap),
            "v7_overlapping_face_negative": audit_world_creases(v7_snap, ovl_snap),
            "v7_wrong_adj_flipped_negative": audit_world_creases(v7_snap, build_world_crease_snapshot(*wrong_cases["flipped_normal"])),
            "v7_wrong_adj_rewired_negative": audit_world_creases(v7_snap, build_world_crease_snapshot(*wrong_cases["rewired_opposite_verts"])),
        }
        crease_ablation = run_crease_ablation(
            ctxs["v7"]["shell_obj"], style, ctxs["v7"]["mouth_y"], base_m, lips["baseline"],
            ctxs["v2"]["crease_weights"], _eval_obj_mesh_world, evaluate_mesh, compare_metrics,
        )
        local_stats = {
            "v5": _local_density_and_edge_stats(ctxs["v5"]["half_verts_world"], ctxs["v5"]["half_faces"], v5_cage["front_count"]),
            "v6": _local_density_and_edge_stats(ctxs["v6"]["half_verts_world"], ctxs["v6"]["half_faces"], v6_cage["front_count"]),
            "v7": _local_density_and_edge_stats(ctxs["v7"]["half_verts_world"], ctxs["v7"]["half_faces"], v7_cage["front_count"]),
        }
        turns = {
            "v6": _cheek_seam_turn_angles_deg(ctxs["v6"]["half_verts_world"], ctxs["v6"]["half_faces"][: v6_cage["front_count"]], v6_cage["top_ids"]),
            "v7": _cheek_seam_turn_angles_deg(ctxs["v7"]["half_verts_world"], ctxs["v7"]["half_faces"][: v7_cage["front_count"]], v7_cage["top_ids"]),
        }
        aux_flags = {
            "default_resolves_to_v3": default_cage == v3_cage and default_cage["verts"] != v7_cage["verts"],
            "v5_face_count": len(ctxs["v5"]["half_faces"]),
            "v6_face_count": len(ctxs["v6"]["half_faces"]),
            "v7_face_count": len(ctxs["v7"]["half_faces"]),
            "upper_seam_top12_max_delta_mm": seam_top12_mm,
        }
        thresholds, gates = _evaluate_v7_gates(runs, comparisons, lip_diffs, world_audits, local_stats, turns, aux_flags)
        fixture_passed = all(gates.values())
        all_passed = all_passed and fixture_passed
        results[fixture_name] = {
            **runs, "comparisons": comparisons, "lip_diffs": lip_diffs, "world_crease_audits": world_audits,
            "local_density_and_edge_stats": local_stats, "cheek_seam_turn_angles_deg": turns,
            "crease_ablation": crease_ablation, "upper_seam_top12_max_delta_mm": seam_top12_mm,
            "thresholds": thresholds, "gate_checks": gates, "fixture_passed": fixture_passed, "renders": {},
        }

    if all_passed:
        for fixture_name in FIXTURES:
            style = load_fixture(fixture_name)
            ctx_v6 = _build_v6_in_blender(style)
            r_v6 = _render_all_modes(ctx_v6["shell_obj"], ctx_v6["sub"], out_root / fixture_name, "v6")
            ctx_v7 = _build_v7_in_blender(style)
            r_v7 = _render_all_modes(ctx_v7["shell_obj"], ctx_v7["sub"], out_root / fixture_name, "v7")
            results[fixture_name]["renders"] = {"v6": r_v6, "v7": r_v7}

    payload = {
        "all_passed": all_passed,
        "default_topology_module": "topology.py (v3)",
        "reference_candidate_module": "topology_v6.py (v6)",
        "candidate_topology_module": "topology_v7.py (v7)",
        "coordinate_space": "world (matrix_world applied)",
        "fixtures": results,
    }
    report_path = out_root / "comparison_report_v7.json"
    report_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    summary = {
        fn: {
            "fixture_passed": results[fn]["fixture_passed"],
            "failed_gates": [k for k, v in results[fn]["gate_checks"].items() if not v],
            "cheek_seam_turn_angles_deg": results[fn]["cheek_seam_turn_angles_deg"],
            "local_density_v6_vs_v7": {k: results[fn]["local_density_and_edge_stats"][k] for k in ("v6", "v7")},
        }
        for fn in FIXTURES
    }
    print("COMPARISON_V7_SUMMARY:", json.dumps(summary, indent=2))
    print("ALL_PASSED:", all_passed, "REPORT_PATH:", str(report_path))
    if not all_passed:
        sys.exit(2)


if __name__ == "__main__":
    main()
