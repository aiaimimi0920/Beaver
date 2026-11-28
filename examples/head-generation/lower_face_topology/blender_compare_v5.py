"""Headless Blender 4.3.2 5-way comparison, world-coord crease/lip audit, and render."""

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Euler, Vector

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from blender_compare_v2 import _aux_diagnostics, _poly_breakdown, _render_all_modes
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
from topology_v1 import build_rebuilt_face_blender as build_v1_blender
from topology_v2 import build_rebuilt_face_blender as build_v2_blender
from topology_v2 import build_rebuilt_face_cage as build_v2_cage
from topology_v3 import build_rebuilt_face_blender as build_v3_blender
from topology_v3 import build_rebuilt_face_cage as build_v3_cage
from topology_v5 import build_rebuilt_face_blender as build_v5_blender
from topology_v5 import build_rebuilt_face_cage as build_v5_cage
from world_crease_audit import (
    audit_world_creases,
    build_world_crease_snapshot,
    make_wrong_adjacent_face_cases,
    permute_mesh_and_creases,
)

FIXTURES = ("retained_baseline", "faye_straight_tapered")
VERSIONS = ("baseline", "previous", "v2", "v3", "candidate")


def _to_crease_entries(crease_weights: dict) -> list:
    return [(a, b, info["weight"], info["category"]) for (a, b), info in crease_weights.items()]


def _eval_obj_mesh_world(obj):
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ev_obj = obj.evaluated_get(dg)
    ev_mesh = ev_obj.to_mesh()
    mw = ev_obj.matrix_world.copy()
    try:
        verts = [tuple(mw @ v.co) for v in ev_mesh.vertices]
        faces = [tuple(p.vertices) for p in ev_mesh.polygons]
    finally:
        ev_obj.to_mesh_clear()
    return verts, faces


def _build_shell_in_blender(style: dict, version: str):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    face, shell, mouth, ears, crease_rules = _load_checkpoint_modules(style)
    c, h, y0 = face.C, face.H, face.Y0
    builders = {
        "baseline": shell.build_face,
        "previous": lambda: build_v1_blender(style),
        "v2": lambda: build_v2_blender(style),
        "v3": lambda: build_v3_blender(style),
        "candidate": lambda: build_v5_blender(style),
    }
    build_report = builders[version]()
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
    crease_effect = crease_rules.measure_crease_effect(shell_obj, crease_edges)
    ear_reports = ears.fit_ear_roots(shell_obj)
    oral_report = mouth.validate_oral_clearance(shell_obj)
    return {
        "shell_obj": shell_obj,
        "sub": sub,
        "mouth_y": y0 + h * c["mouth_height"],
        "build_report": build_report,
        "matrix_world": matrix_world,
        "half_verts_local": half_verts_local,
        "half_verts_world": half_verts_world,
        "half_faces": half_faces,
        "cage_mirrored_faces": cage_mirrored_faces,
        "crease_counts": crease_counts,
        "crease_effect": crease_effect,
        "crease_weights": crease_weights,
        "ear_reports": ear_reports,
        "oral_report": oral_report,
    }


def _evaluate_version(style: dict, version: str):
    ctx = _build_shell_in_blender(style, version)
    verts, faces = _eval_obj_mesh_world(ctx["shell_obj"])
    metrics = evaluate_mesh(verts, faces, style)
    aux = _aux_diagnostics(verts, faces, style)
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
        "aux_diagnostics": aux,
        "lip_boundary": strip_lip_pts(lip),
        "evaluated_metrics": metrics,
    }
    return record, ctx, lip


def _run_blender_non_identity_transform_check(shell_obj, ctx: dict, ref_snap: dict, ref_lip: dict) -> dict:
    """Verify Object-vs-World separation in Blender using a non-identity matrix_world."""
    loc = Vector((0.12, -0.08, 0.25))
    rot = Euler((math.radians(17.0), math.radians(-23.0), math.radians(31.0)), "XYZ")
    dup_auth = shell_obj.copy()
    dup_auth.data = shell_obj.data.copy()
    dup_auth.name = "NonIdentityAuthTemp"
    dup_eval = None
    eval_mesh = None
    try:
        bpy.context.collection.objects.link(dup_auth)
        dup_auth.location = loc
        dup_auth.rotation_euler = rot
        bpy.context.view_layer.update()
        mw = dup_auth.matrix_world.copy()
        mw_list = [[float(v) for v in row] for row in mw]
        mw_inv = mw.inverted()

        entries = _to_crease_entries(ctx["crease_weights"])
        orig_local = [tuple(v.co) for v in dup_auth.data.vertices]
        shifted_snap = build_world_crease_snapshot(
            orig_local, ctx["half_faces"], entries, matrix_world=mw_list
        )
        shifted_neg = audit_world_creases(ref_snap, shifted_snap)

        for v in dup_auth.data.vertices:
            v.co = mw_inv @ v.co
        dup_auth.data.update()
        bpy.context.view_layer.update()
        comp_local = [tuple(v.co) for v in dup_auth.data.vertices]
        with_mat_snap = build_world_crease_snapshot(
            comp_local, ctx["half_faces"], entries, matrix_world=mw_list
        )
        ignored_mat_snap = build_world_crease_snapshot(
            comp_local, ctx["half_faces"], entries, matrix_world=None
        )
        with_mat_pos = audit_world_creases(
            ref_snap,
            with_mat_snap,
            endpoint_tol_mm=0.02,
            aperture_endpoint_tol_mm=0.02,
            weight_tol=0.0,
            adj_centroid_tol_mm=0.02,
            aperture_adj_centroid_tol_mm=0.02,
            adj_normal_tol_deg=0.1,
            adj_area_ratio_max=1.01,
        )
        ignored_mat_neg = audit_world_creases(ref_snap, ignored_mat_snap)

        ev_world_v, ev_world_f = _eval_obj_mesh_world(shell_obj)
        eval_mesh = bpy.data.meshes.new("NonIdentityEvalTempMesh")
        eval_mesh.from_pydata([tuple(mw_inv @ Vector(c)) for c in ev_world_v], [], ev_world_f)
        dup_eval = bpy.data.objects.new("NonIdentityEvalTemp", eval_mesh)
        bpy.context.collection.objects.link(dup_eval)
        dup_eval.location = loc
        dup_eval.rotation_euler = rot
        ev_tf_v, ev_tf_f = _eval_obj_mesh_world(dup_eval)
        ev_local_v = [tuple(v.co) for v in dup_eval.data.vertices]
        ev_world_max_mm = round(
            max(math.sqrt(sum((ev_tf_v[i][d] - ev_world_v[i][d]) ** 2 for d in range(3))) for i in range(len(ev_world_v))) * 1e3,
            6,
        )
        ev_local_max_mm = round(
            max(math.sqrt(sum((ev_local_v[i][d] - ev_world_v[i][d]) ** 2 for d in range(3))) for i in range(len(ev_world_v))) * 1e3,
            4,
        )
        eval_world_lip = compare_lip_boundaries(
            ref_lip, measure_lip_boundary(ev_tf_v, ev_tf_f, ctx["mouth_y"])
        )
        return {
            "matrix_world": mw_list,
            "with_matrix_positive": with_mat_pos,
            "ignored_matrix_local_negative": ignored_mat_neg,
            "shifted_world_negative": shifted_neg,
            "evaluated_world_max_vertex_delta_mm": ev_world_max_mm,
            "evaluated_local_max_vertex_delta_mm": ev_local_max_mm,
            "evaluated_world_lip_delta": eval_world_lip,
        }
    finally:
        for obj in (dup_auth, dup_eval):
            if obj is not None:
                mesh_ref = obj.data
                bpy.data.objects.remove(obj, do_unlink=True)
                if mesh_ref is not None and mesh_ref.users == 0:
                    if mesh_ref == eval_mesh:
                        eval_mesh = None
                    bpy.data.meshes.remove(mesh_ref)
        if eval_mesh is not None and eval_mesh.users == 0:
            bpy.data.meshes.remove(eval_mesh)


def _is_isolated_wrong_adj_fail(neg_audit: dict) -> bool:
    return (
        not neg_audit["passed"]
        and neg_audit["adj_geom_mismatch_count"] >= 1
        and neg_audit["overlapping_faces_count"] == 0
        and neg_audit["adj_poly_len_mismatch_count"] == 0
        and neg_audit["invalid_adj_count"] == 0
        and neg_audit["missing_creases_count"] == 0
        and neg_audit["extra_creases_count"] == 0
    )


def _evaluate_v5_gates(runs, comparisons, lip_diffs, world_audits, aux_flags):
    cand, base, prev, v2 = runs["candidate"], runs["baseline"], runs["previous"], runs["v2"]
    c_topo, c_cr = cand["evaluated_metrics"]["topology"], cand["evaluated_metrics"]["cross_region"]
    b_cr, p_cr, v2_cr = (
        base["evaluated_metrics"]["cross_region"],
        prev["evaluated_metrics"]["cross_region"],
        v2["evaluated_metrics"]["cross_region"],
    )
    c_cmp, p_cmp = comparisons["candidate_vs_baseline"], comparisons["previous_vs_baseline"]
    lb, lv2 = lip_diffs["candidate_vs_baseline"], lip_diffs["candidate_vs_v2"]
    wc = world_audits["candidate_vs_v2"]
    nit = world_audits["non_identity_transform_self_check"]
    auth_rim = lip_diffs["authoring_rim_candidate_vs_v2"]

    thresholds = {
        "mctc_area_cv_max_vs_v2": v2_cr["mouth_corner_to_chin_area_cv"],
        "mctc_area_max_over_min_max_vs_v2": v2_cr["mouth_corner_to_chin_area_max_over_min"],
        "chin_center_density_max_vs_v2": v2_cr["chin_center_density_faces_per_cm2"],
        "chin_underside_ar_max_ceiling": round(b_cr["chin_underside_ar_max"] * 0.3, 4),
        "front_silhouette_rms_max_vs_v1_mm": p_cmp["front_silhouette_rms_vs_baseline_mm"],
        "midline_profile_rms_max_vs_v1_mm": p_cmp["midline_profile_rms_vs_baseline_mm"],
        "upper_seam_top12_max_delta_mm": 0.1,
        "authoring_mouth_rim_max_drift_vs_v2_mm": 0.01,
        "lip_corner_abs_dx_vs_base_max_mm": 0.75,
        "lip_corner_3d_dist_vs_base_max_mm": 0.80,
        "lip_corner_3d_dist_vs_v2_max_mm": 0.10,
        "lip_rim_rms_3d_vs_base_max_mm": 0.25,
        "lip_rim_max_3d_vs_base_max_mm": 0.45,
        "lip_mid_gap_abs_delta_vs_base_max_mm": 0.06,
        "world_crease_endpoint_tol_mm": 4.0,
        "world_aperture_endpoint_tol_mm": 0.05,
        "world_crease_weight_tol": 0.05,
        "world_adj_centroid_tol_mm": 4.5,
        "world_aperture_adj_centroid_tol_mm": 2.0,
        "world_adj_normal_tol_deg": 40.0,
        "world_adj_area_ratio_max": 2.0,
        "boundary_loop_count": 4,
        "ear_roots_matched": [16, 16],
        "oral_clearance_max_signed_distance_lt_m": 0.0,
    }
    gates = {
        "default_topology_resolves_to_v3": aux_flags["default_resolves_to_v3"],
        "valid_manifold_and_normals": c_cmp["valid_manifold_and_normals"],
        "no_invalid_faces": (
            c_topo["non_manifold_edges"] == 0
            and c_topo["loose_vertices"] == 0
            and c_topo["zero_area_faces"] == 0
            and c_topo["non_finite_vertices"] == 0
            and c_topo["ngon_count"] == 0
            and c_topo["high_valence_poles_ge6"] == 0
        ),
        "boundary_loop_count_preserved": cand["aux_diagnostics"]["boundary_loop_count"] == 4,
        "ear_roots_matched": cand["ear_roots_matched"] == [16, 16],
        "oral_clearance_valid": cand["oral_clearance"]["maximum_signed_distance_m"] < 0.0,
        "front_silhouette_rms_no_worse_than_previous": (
            c_cmp["front_silhouette_rms_vs_baseline_mm"] <= p_cmp["front_silhouette_rms_vs_baseline_mm"]
        ),
        "midline_profile_rms_no_worse_than_previous": (
            c_cmp["midline_profile_rms_vs_baseline_mm"] <= p_cmp["midline_profile_rms_vs_baseline_mm"]
        ),
        "mctc_area_cv_no_worse_than_v2": (
            c_cr["mouth_corner_to_chin_area_cv"] <= v2_cr["mouth_corner_to_chin_area_cv"]
            and c_cr["mouth_corner_to_chin_area_cv"] <= b_cr["mouth_corner_to_chin_area_cv"]
            and c_cr["mouth_corner_to_chin_area_cv"] < p_cr["mouth_corner_to_chin_area_cv"]
        ),
        "mctc_max_over_min_no_worse_than_v2": (
            c_cr["mouth_corner_to_chin_area_max_over_min"]
            <= v2_cr["mouth_corner_to_chin_area_max_over_min"]
        ),
        "chin_center_density_no_worse_than_v2": (
            c_cr["chin_center_density_faces_per_cm2"] <= v2_cr["chin_center_density_faces_per_cm2"]
            and c_cr["chin_center_density_faces_per_cm2"]
            < b_cr["chin_center_density_faces_per_cm2"] * 0.6
        ),
        "chin_underside_ar_max_preserved": c_cr["chin_underside_ar_max"] < b_cr["chin_underside_ar_max"] * 0.3,
        "upper_seam_top12_within_threshold": aux_flags["upper_seam_top12_max_delta_mm"] <= 0.1,
        "edge_flow_preserved_vs_v2_v3": (
            aux_flags["half_faces_match_v2_and_v3"]
            and cand["authoring_polygon_breakdown"] == v2["authoring_polygon_breakdown"]
        ),
        "authoring_mouth_rim_preserved_vs_v2": auth_rim["max_3d_mm"] <= 0.01,
        "lip_corner_vs_baseline_within_threshold": (
            abs(lb["corner_delta_xyz_mm"][0]) <= 0.75 and lb["corner_3d_dist_mm"] <= 0.80
        ),
        "lip_corner_vs_v2_within_threshold": lv2["corner_3d_dist_mm"] <= 0.10,
        "lip_rim_curve_vs_baseline_within_threshold": lb["rms_3d_mm"] <= 0.25 and lb["max_3d_mm"] <= 0.45,
        "lip_mid_gap_vs_baseline_within_threshold": abs(lb["mid_gap_delta_mm"]) <= 0.06,
        "world_crease_audit_vs_v2": wc["passed"] and cand["crease_counts"] == v2["crease_counts"],
        "world_audit_permutation_invariance": world_audits["permutation_self_check"]["passed"],
        "world_audit_non_identity_transform_with_matrix_passes": (
            nit["with_matrix_positive"]["passed"]
            and nit["evaluated_world_max_vertex_delta_mm"] <= 0.01
            and nit["evaluated_local_max_vertex_delta_mm"] >= 100.0
            and nit["evaluated_world_lip_delta"]["corner_3d_dist_mm"] <= 0.02
            and abs(nit["evaluated_world_lip_delta"]["mid_gap_delta_mm"]) <= 0.02
        ),
        "world_audit_non_identity_transform_ignored_matrix_fails": not nit["ignored_matrix_local_negative"]["passed"],
        "world_audit_non_identity_transform_shifted_world_fails": not nit["shifted_world_negative"]["passed"],
        "world_audit_deleted_crease_negative_fails": not world_audits["deleted_crease_negative"]["passed"],
        "world_audit_overlapping_face_negative_fails": not world_audits["overlapping_face_negative"]["passed"],
        "world_audit_wrong_adj_flipped_negative_fails": _is_isolated_wrong_adj_fail(
            world_audits["wrong_adj_flipped_negative"]
        ),
        "world_audit_wrong_adj_rewired_negative_fails": _is_isolated_wrong_adj_fail(
            world_audits["wrong_adj_rewired_negative"]
        ),
    }
    return thresholds, gates


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("output/lower-face-topology-v5"))
    args = parser.parse_args(argv)
    out_root = args.out.resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    results = {}
    all_passed = True
    for fixture_name in FIXTURES:
        style = load_fixture(fixture_name)
        runs, ctxs, lips = {}, {}, {}
        for ver in VERSIONS:
            rec, ctx, lip = _evaluate_version(style, ver)
            runs[ver], ctxs[ver], lips[ver] = rec, ctx, lip

        base_m = runs["baseline"]["evaluated_metrics"]
        comparisons = {
            "previous_vs_baseline": compare_metrics(base_m, runs["previous"]["evaluated_metrics"]),
            "v2_vs_baseline": compare_metrics(base_m, runs["v2"]["evaluated_metrics"]),
            "v3_vs_baseline": compare_metrics(base_m, runs["v3"]["evaluated_metrics"]),
            "candidate_vs_baseline": compare_metrics(base_m, runs["candidate"]["evaluated_metrics"]),
            "candidate_vs_v2": compare_metrics(runs["v2"]["evaluated_metrics"], runs["candidate"]["evaluated_metrics"]),
            "candidate_vs_v3": compare_metrics(runs["v3"]["evaluated_metrics"], runs["candidate"]["evaluated_metrics"]),
        }
        base_cage = build_baseline_cage(style)
        v2_cage = build_v2_cage(style)
        v3_cage = build_v3_cage(style)
        default_cage = build_default_cage(style)
        v5_cage = build_v5_cage(style)
        seam_top12_mm = round(
            max(abs(a - b) for a, b in zip(v5_cage["verts"][v5_cage["top_ids"][12]], base_cage["verts"][6 * 13 + 12]))
            * 1e3,
            6,
        )
        lip_diffs = {f"{v}_vs_baseline": compare_lip_boundaries(lips["baseline"], lips[v]) for v in ("previous", "v2", "v3", "candidate")}
        lip_diffs["candidate_vs_v2"] = compare_lip_boundaries(lips["v2"], lips["candidate"])
        lip_diffs["authoring_rim_candidate_vs_v2"] = measure_authoring_rim_drift_mm(
            ctxs["v2"]["half_verts_world"],
            v2_cage["mouth_rim_ids"],
            ctxs["candidate"]["half_verts_world"],
            v5_cage["mouth_rim_ids"],
        )

        v2_e = _to_crease_entries(ctxs["v2"]["crease_weights"])
        v3_e = _to_crease_entries(ctxs["v3"]["crease_weights"])
        v5_e = _to_crease_entries(ctxs["candidate"]["crease_weights"])
        v2_snap = build_world_crease_snapshot(ctxs["v2"]["half_verts_local"], ctxs["v2"]["half_faces"], v2_e, matrix_world=ctxs["v2"]["matrix_world"])
        v3_snap = build_world_crease_snapshot(ctxs["v3"]["half_verts_local"], ctxs["v3"]["half_faces"], v3_e, matrix_world=ctxs["v3"]["matrix_world"])
        v5_snap = build_world_crease_snapshot(ctxs["candidate"]["half_verts_local"], ctxs["candidate"]["half_faces"], v5_e, matrix_world=ctxs["candidate"]["matrix_world"])
        pv, pf, pc = permute_mesh_and_creases(ctxs["candidate"]["half_verts_world"], ctxs["candidate"]["half_faces"], v5_e)
        perm_snap = build_world_crease_snapshot(pv, pf, pc)
        del_snap = build_world_crease_snapshot(ctxs["candidate"]["half_verts_world"], ctxs["candidate"]["half_faces"], v5_e[1:])
        ovl_verts = list(ctxs["candidate"]["half_verts_world"]) + [ctxs["candidate"]["half_verts_world"][i] for i in ctxs["candidate"]["half_faces"][0]]
        n0 = len(ctxs["candidate"]["half_verts_world"])
        ovl_snap = build_world_crease_snapshot(ovl_verts, list(ctxs["candidate"]["half_faces"]) + [(n0, n0 + 1, n0 + 2, n0 + 3)], v5_e)
        wrong_cases = make_wrong_adjacent_face_cases(ctxs["candidate"]["half_verts_world"], ctxs["candidate"]["half_faces"], v5_e)
        world_audits = {
            "v3_vs_v2": audit_world_creases(v2_snap, v3_snap),
            "candidate_vs_v2": audit_world_creases(v2_snap, v5_snap),
            "permutation_self_check": audit_world_creases(
                v5_snap, perm_snap, endpoint_tol_mm=0.01, aperture_endpoint_tol_mm=0.01, weight_tol=0.0,
                adj_centroid_tol_mm=0.01, aperture_adj_centroid_tol_mm=0.01, adj_normal_tol_deg=0.05, adj_area_ratio_max=1.001,
            ),
            "non_identity_transform_self_check": _run_blender_non_identity_transform_check(
                ctxs["candidate"]["shell_obj"], ctxs["candidate"], v5_snap, lips["candidate"]
            ),
            "deleted_crease_negative": audit_world_creases(v5_snap, del_snap),
            "overlapping_face_negative": audit_world_creases(v5_snap, ovl_snap),
            "wrong_adj_flipped_negative": audit_world_creases(v5_snap, build_world_crease_snapshot(*wrong_cases["flipped_normal"])),
            "wrong_adj_rewired_negative": audit_world_creases(v5_snap, build_world_crease_snapshot(*wrong_cases["rewired_opposite_verts"])),
        }
        crease_ablation = run_crease_ablation(
            ctxs["candidate"]["shell_obj"], style, ctxs["candidate"]["mouth_y"], base_m, lips["baseline"],
            ctxs["v2"]["crease_weights"], _eval_obj_mesh_world, evaluate_mesh, compare_metrics,
        )
        aux_flags = {
            "default_resolves_to_v3": default_cage == v3_cage and default_cage["verts"] != v5_cage["verts"],
            "half_faces_match_v2_and_v3": ctxs["candidate"]["half_faces"] == ctxs["v2"]["half_faces"] == ctxs["v3"]["half_faces"],
            "upper_seam_top12_max_delta_mm": seam_top12_mm,
        }
        thresholds, gates = _evaluate_v5_gates(runs, comparisons, lip_diffs, world_audits, aux_flags)
        fixture_passed = all(gates.values())
        all_passed = all_passed and fixture_passed
        results[fixture_name] = {
            **runs, "comparisons": comparisons, "lip_diffs": lip_diffs, "world_crease_audits": world_audits,
            "crease_ablation": crease_ablation, "upper_seam_top12_max_delta_mm": seam_top12_mm,
            "thresholds": thresholds, "gate_checks": gates, "fixture_passed": fixture_passed, "renders": {},
        }

    if all_passed:
        for fixture_name in FIXTURES:
            style = load_fixture(fixture_name)
            renders = {}
            for r_ver in ("v2", "candidate"):
                ctx = _build_shell_in_blender(style, r_ver)
                renders[r_ver] = _render_all_modes(ctx["shell_obj"], ctx["sub"], out_root / fixture_name, r_ver)
            results[fixture_name]["renders"] = renders

    payload = {
        "all_passed": all_passed,
        "default_topology_module": "topology.py (v3)",
        "candidate_topology_module": "topology_v5.py (v5)",
        "coordinate_space": "world (matrix_world applied)",
        "fixtures": results,
    }
    report_path = out_root / "comparison_report_v5.json"
    report_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    summary = {
        fn: {
            "fixture_passed": results[fn]["fixture_passed"],
            "failed_gates": [k for k, v in results[fn]["gate_checks"].items() if not v],
            "world_crease_audit_vs_v2": results[fn]["world_crease_audits"]["candidate_vs_v2"],
        }
        for fn in FIXTURES
    }
    print("COMPARISON_V5_SUMMARY:", json.dumps(summary, indent=2))
    print("ALL_PASSED:", all_passed, "REPORT_PATH:", str(report_path))
    if not all_passed:
        sys.exit(2)


if __name__ == "__main__":
    main()
