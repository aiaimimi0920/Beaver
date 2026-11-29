"""Headless Blender 4.3.2 5-way comparison + lip/crease audit + conditional render."""

import argparse
import json
import sys
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from blender_compare_v2 import (
    _aux_diagnostics,
    _eval_obj_mesh,
    _poly_breakdown,
    _render_all_modes,
)
from blender_verify import _load_checkpoint_modules
from fixtures import build_baseline_cage, load_fixture
from lip_crease_audit import (
    compare_lip_boundaries,
    diff_crease_weights,
    extract_crease_weights,
    measure_authoring_rim_drift_mm,
    measure_lip_boundary,
    run_crease_ablation,
    strip_lip_pts,
)
from metrics import compare_metrics, evaluate_mesh
from topology_v1 import build_rebuilt_face_blender as build_v1_blender
from topology_v2 import build_rebuilt_face_blender as build_v2_blender
from topology_v2 import build_rebuilt_face_cage as build_v2_cage
from topology_v3 import build_rebuilt_face_blender as build_v3_blender
from topology_v4_experimental import build_rebuilt_face_blender as build_v4_blender
from topology_v4_experimental import build_rebuilt_face_cage as build_v4_cage

FIXTURES = ("retained_baseline", "faye_straight_tapered")
VERSIONS = ("baseline", "previous", "v2", "v3", "candidate")


def _build_shell_in_blender(style: dict, version: str):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    face, shell, mouth, ears, crease_rules = _load_checkpoint_modules(style)
    c, h, y0 = face.C, face.H, face.Y0
    builders = {
        "baseline": shell.build_face,
        "previous": lambda: build_v1_blender(style),
        "v2": lambda: build_v2_blender(style),
        "v3": lambda: build_v3_blender(style),
        "candidate": lambda: build_v4_blender(style),
    }
    build_report = builders[version]()
    face.build_eyes()
    shell_obj = next(o for o in face.PARTS if o.name == "Face shell editable half")
    front_count = shell_obj.get(
        "front_surface_face_count", len(shell_obj.data.polygons)
    )
    crease_edges, crease_counts = crease_rules.assign_creases(
        shell_obj, front_count, h, y0, face.width, c
    )
    _, cage_mirrored_faces = _eval_obj_mesh(shell_obj)
    half_verts = [tuple(v.co) for v in shell_obj.data.vertices]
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
        "half_verts": half_verts,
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
    verts, faces = _eval_obj_mesh(ctx["shell_obj"])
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


def _evaluate_v4_gates(runs, comparisons, lip_diffs, crease_diffs, aux_flags):
    cand = runs["candidate"]
    base = runs["baseline"]
    prev = runs["previous"]
    v2 = runs["v2"]
    c_topo = cand["evaluated_metrics"]["topology"]
    c_cr = cand["evaluated_metrics"]["cross_region"]
    b_cr = base["evaluated_metrics"]["cross_region"]
    p_cr = prev["evaluated_metrics"]["cross_region"]
    v2_cr = v2["evaluated_metrics"]["cross_region"]
    c_cmp = comparisons["candidate_vs_baseline"]
    p_cmp = comparisons["previous_vs_baseline"]
    lb = lip_diffs["candidate_vs_baseline"]
    lv2 = lip_diffs["candidate_vs_v2"]
    cdiff = crease_diffs["candidate_vs_v2"]
    auth_rim = lip_diffs["authoring_rim_candidate_vs_v2"]

    thresholds = {
        "mctc_area_cv_max_vs_v2": v2_cr["mouth_corner_to_chin_area_cv"],
        "mctc_area_max_over_min_max_vs_v2": v2_cr[
            "mouth_corner_to_chin_area_max_over_min"
        ],
        "chin_center_density_max_vs_v2": v2_cr["chin_center_density_faces_per_cm2"],
        "chin_underside_ar_max_ceiling": round(
            b_cr["chin_underside_ar_max"] * 0.3, 4
        ),
        "front_silhouette_rms_max_vs_v1_mm": p_cmp[
            "front_silhouette_rms_vs_baseline_mm"
        ],
        "midline_profile_rms_max_vs_v1_mm": p_cmp[
            "midline_profile_rms_vs_baseline_mm"
        ],
        "authoring_mouth_rim_max_drift_vs_v2_mm": 0.01,
        "lip_corner_abs_dx_vs_base_max_mm": 0.75,
        "lip_corner_3d_dist_vs_base_max_mm": 0.80,
        "lip_corner_3d_dist_vs_v2_max_mm": 0.10,
        "lip_rim_rms_3d_vs_base_max_mm": 0.25,
        "lip_rim_max_3d_vs_base_max_mm": 0.45,
        "lip_mid_gap_abs_delta_vs_base_max_mm": 0.06,
        "crease_aperture_weight_diff_count": 0,
        "crease_max_abs_weight_diff_vs_v2": 0.05,
        "boundary_loop_count": 4,
        "ear_roots_matched": [16, 16],
        "oral_clearance_max_signed_distance_lt_m": 0.0,
        "upper_seam_top12_max_delta_mm": 0.1,
    }
    gates = {
        "valid_manifold_and_normals": c_cmp["valid_manifold_and_normals"],
        "no_invalid_faces": (
            c_topo["non_manifold_edges"] == 0
            and c_topo["loose_vertices"] == 0
            and c_topo["zero_area_faces"] == 0
            and c_topo["non_finite_vertices"] == 0
            and c_topo["ngon_count"] == 0
            and c_topo["high_valence_poles_ge6"] == 0
        ),
        "boundary_loop_count_preserved": (
            cand["aux_diagnostics"]["boundary_loop_count"] == 4
        ),
        "ear_roots_matched": cand["ear_roots_matched"] == [16, 16],
        "oral_clearance_valid": cand["oral_clearance"]["maximum_signed_distance_m"]
        < 0.0,
        "front_silhouette_rms_no_worse_than_previous": (
            c_cmp["front_silhouette_rms_vs_baseline_mm"]
            <= p_cmp["front_silhouette_rms_vs_baseline_mm"]
        ),
        "midline_profile_rms_no_worse_than_previous": (
            c_cmp["midline_profile_rms_vs_baseline_mm"]
            <= p_cmp["midline_profile_rms_vs_baseline_mm"]
        ),
        "mctc_area_cv_no_worse_than_v2": (
            c_cr["mouth_corner_to_chin_area_cv"] <= v2_cr["mouth_corner_to_chin_area_cv"]
            and c_cr["mouth_corner_to_chin_area_cv"]
            <= b_cr["mouth_corner_to_chin_area_cv"]
            and c_cr["mouth_corner_to_chin_area_cv"]
            < p_cr["mouth_corner_to_chin_area_cv"]
        ),
        "mctc_max_over_min_no_worse_than_v2": (
            c_cr["mouth_corner_to_chin_area_max_over_min"]
            <= v2_cr["mouth_corner_to_chin_area_max_over_min"]
        ),
        "chin_center_density_no_worse_than_v2": (
            c_cr["chin_center_density_faces_per_cm2"]
            <= v2_cr["chin_center_density_faces_per_cm2"]
            and c_cr["chin_center_density_faces_per_cm2"]
            < b_cr["chin_center_density_faces_per_cm2"] * 0.6
        ),
        "chin_underside_ar_max_preserved": (
            c_cr["chin_underside_ar_max"] < b_cr["chin_underside_ar_max"] * 0.3
        ),
        "edge_flow_preserved_vs_v2_v3": (
            aux_flags["half_faces_match_v2_and_v3"]
            and cand["authoring_polygon_breakdown"]
            == v2["authoring_polygon_breakdown"]
        ),
        "authoring_mouth_rim_preserved_vs_v2": auth_rim["max_3d_mm"] <= 0.01,
        "lip_corner_vs_baseline_within_threshold": (
            abs(lb["corner_delta_xyz_mm"][0]) <= 0.75 and lb["corner_3d_dist_mm"] <= 0.80
        ),
        "lip_corner_vs_v2_within_threshold": lv2["corner_3d_dist_mm"] <= 0.10,
        "lip_rim_curve_vs_baseline_within_threshold": (
            lb["rms_3d_mm"] <= 0.25 and lb["max_3d_mm"] <= 0.45
        ),
        "lip_mid_gap_vs_baseline_within_threshold": abs(lb["mid_gap_delta_mm"])
        <= 0.06,
        "crease_edge_ids_and_counts_preserved_vs_v2": (
            cdiff["only_in_ref"] == 0
            and cdiff["only_in_cand"] == 0
            and cand["crease_counts"] == v2["crease_counts"]
        ),
        "crease_aperture_weights_preserved_vs_v2": (
            cdiff["aperture_weight_diff_count"] == 0
            and cdiff["max_abs_weight_diff"] <= 0.05
        ),
        "upper_seam_top12_within_threshold": (
            aux_flags["upper_seam_top12_max_delta_mm"] <= 0.1
        ),
    }
    return thresholds, gates


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=Path("output/lower-face-topology-v4")
    )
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
            "previous_vs_baseline": compare_metrics(
                base_m, runs["previous"]["evaluated_metrics"]
            ),
            "v2_vs_baseline": compare_metrics(base_m, runs["v2"]["evaluated_metrics"]),
            "v3_vs_baseline": compare_metrics(base_m, runs["v3"]["evaluated_metrics"]),
            "candidate_vs_baseline": compare_metrics(
                base_m, runs["candidate"]["evaluated_metrics"]
            ),
            "candidate_vs_v2": compare_metrics(
                runs["v2"]["evaluated_metrics"], runs["candidate"]["evaluated_metrics"]
            ),
            "candidate_vs_v3": compare_metrics(
                runs["v3"]["evaluated_metrics"], runs["candidate"]["evaluated_metrics"]
            ),
        }
        base_cage = build_baseline_cage(style)
        v2_cage, v4_cage = build_v2_cage(style), build_v4_cage(style)
        seam_top12_mm = round(
            max(
                abs(a - b)
                for a, b in zip(
                    v4_cage["verts"][v4_cage["top_ids"][12]],
                    base_cage["verts"][6 * 13 + 12],
                )
            )
            * 1e3,
            6,
        )
        lip_diffs = {
            f"{v}_vs_baseline": compare_lip_boundaries(lips["baseline"], lips[v])
            for v in ("previous", "v2", "v3", "candidate")
        }
        lip_diffs["v3_vs_v2"] = compare_lip_boundaries(lips["v2"], lips["v3"])
        lip_diffs["candidate_vs_v2"] = compare_lip_boundaries(
            lips["v2"], lips["candidate"]
        )
        lip_diffs["authoring_rim_candidate_vs_v2"] = measure_authoring_rim_drift_mm(
            ctxs["v2"]["half_verts"],
            v2_cage["mouth_rim_ids"],
            ctxs["candidate"]["half_verts"],
            v4_cage["mouth_rim_ids"],
        )
        crease_diffs = {
            "v3_vs_v2": diff_crease_weights(
                ctxs["v2"]["crease_weights"],
                ctxs["v3"]["crease_weights"],
                ctxs["v2"]["half_verts"],
                ctxs["v3"]["half_verts"],
            ),
            "candidate_vs_v2": diff_crease_weights(
                ctxs["v2"]["crease_weights"],
                ctxs["candidate"]["crease_weights"],
                ctxs["v2"]["half_verts"],
                ctxs["candidate"]["half_verts"],
            ),
        }
        crease_ablation = run_crease_ablation(
            ctxs["candidate"]["shell_obj"],
            style,
            ctxs["candidate"]["mouth_y"],
            base_m,
            lips["baseline"],
            ctxs["v2"]["crease_weights"],
            _eval_obj_mesh,
            evaluate_mesh,
            compare_metrics,
        )
        aux_flags = {
            "half_faces_match_v2_and_v3": (
                ctxs["candidate"]["half_faces"]
                == ctxs["v2"]["half_faces"]
                == ctxs["v3"]["half_faces"]
            ),
            "upper_seam_top12_max_delta_mm": seam_top12_mm,
        }
        thresholds, gates = _evaluate_v4_gates(
            runs, comparisons, lip_diffs, crease_diffs, aux_flags
        )
        fixture_passed = all(gates.values())
        all_passed = all_passed and fixture_passed
        results[fixture_name] = {
            **runs,
            "comparisons": comparisons,
            "lip_diffs": lip_diffs,
            "crease_diffs": crease_diffs,
            "crease_ablation": crease_ablation,
            "upper_seam_top12_max_delta_mm": seam_top12_mm,
            "thresholds": thresholds,
            "gate_checks": gates,
            "fixture_passed": fixture_passed,
            "renders": {},
        }

    if all_passed:
        for fixture_name in FIXTURES:
            style = load_fixture(fixture_name)
            ctx = _build_shell_in_blender(style, "candidate")
            results[fixture_name]["renders"] = _render_all_modes(
                ctx["shell_obj"], ctx["sub"], out_root / fixture_name, "candidate"
            )

    payload = {"all_passed": all_passed, "fixtures": results}
    report_path = out_root / "comparison_report_v4.json"
    report_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    summary = {
        fn: {
            "fixture_passed": results[fn]["fixture_passed"],
            "failed_gates": [k for k, v in results[fn]["gate_checks"].items() if not v],
            "lip_vs_base_cand": results[fn]["lip_diffs"]["candidate_vs_baseline"],
            "lip_vs_v2_cand": results[fn]["lip_diffs"]["candidate_vs_v2"],
            "crease_ablation_own_minus_v2": results[fn]["crease_ablation"][
                "own_minus_v2_creases"
            ],
        }
        for fn in FIXTURES
    }
    print("COMPARISON_V4_SUMMARY:", json.dumps(summary, indent=2))
    print("ALL_PASSED:", all_passed, "REPORT_PATH:", str(report_path))
    if not all_passed:
        sys.exit(2)


if __name__ == "__main__":
    main()
