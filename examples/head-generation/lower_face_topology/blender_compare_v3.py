"""Headless Blender 4.3.2 4-way comparison (baseline vs previous vs v2 vs candidate)."""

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
from fixtures import load_fixture
from metrics import compare_metrics, evaluate_mesh
from topology import build_rebuilt_face_blender as build_v3_blender
from topology_v1 import build_rebuilt_face_blender as build_v1_blender
from topology_v2 import build_rebuilt_face_blender as build_v2_blender

FIXTURES = ("retained_baseline", "faye_straight_tapered")


def _build_shell_in_blender(style: dict, version: str):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    face, shell, mouth, ears, crease_rules = _load_checkpoint_modules(style)
    c, h, y0 = face.C, face.H, face.Y0
    builders = {
        "baseline": shell.build_face,
        "previous": lambda: build_v1_blender(style),
        "v2": lambda: build_v2_blender(style),
        "candidate": lambda: build_v3_blender(style),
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
    half_faces = [tuple(p.vertices) for p in shell_obj.data.polygons]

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
        "build_report": build_report,
        "half_faces": half_faces,
        "cage_mirrored_faces": cage_mirrored_faces,
        "crease_counts": crease_counts,
        "crease_effect": crease_effect,
        "ear_reports": ear_reports,
        "oral_report": oral_report,
    }


def _evaluate_version(style: dict, version: str):
    ctx = _build_shell_in_blender(style, version)
    verts, faces = _eval_obj_mesh(ctx["shell_obj"])
    metrics = evaluate_mesh(verts, faces, style)
    aux = _aux_diagnostics(verts, faces, style)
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
        "evaluated_metrics": metrics,
    }
    return record, ctx["half_faces"]


def _evaluate_gates(runs, comparisons):
    cand = runs["candidate"]
    base = runs["baseline"]
    prev = runs["previous"]
    v2 = runs["v2"]
    cand_topo = cand["evaluated_metrics"]["topology"]
    cand_cross = cand["evaluated_metrics"]["cross_region"]
    base_cross = base["evaluated_metrics"]["cross_region"]
    prev_cross = prev["evaluated_metrics"]["cross_region"]
    cand_cmp = comparisons["candidate_vs_baseline"]
    prev_cmp = comparisons["previous_vs_baseline"]

    thresholds = {
        "front_silhouette_rms_vs_baseline_max_mm": prev_cmp[
            "front_silhouette_rms_vs_baseline_mm"
        ],
        "midline_profile_rms_vs_baseline_max_mm": prev_cmp[
            "midline_profile_rms_vs_baseline_mm"
        ],
        "mctc_area_cv_max_vs_baseline": base_cross["mouth_corner_to_chin_area_cv"],
        "mctc_area_cv_lt_previous": prev_cross["mouth_corner_to_chin_area_cv"],
        "chin_center_density_max_faces_per_cm2": round(
            base_cross["chin_center_density_faces_per_cm2"] * 0.6, 4
        ),
        "chin_underside_ar_max_ceiling": round(
            base_cross["chin_underside_ar_max"] * 0.3, 4
        ),
        "boundary_loop_count": 4,
        "ear_roots_matched": [16, 16],
        "oral_clearance_max_signed_distance_lt_m": 0.0,
    }
    gates = {
        "valid_manifold_and_normals": cand_cmp["valid_manifold_and_normals"],
        "no_invalid_faces": (
            cand_topo["non_manifold_edges"] == 0
            and cand_topo["loose_vertices"] == 0
            and cand_topo["zero_area_faces"] == 0
            and cand_topo["non_finite_vertices"] == 0
            and cand_topo["ngon_count"] == 0
            and cand_topo["high_valence_poles_ge6"] == 0
        ),
        "boundary_loop_count_preserved": (
            cand["aux_diagnostics"]["boundary_loop_count"] == 4
        ),
        "ear_roots_matched": cand["ear_roots_matched"] == [16, 16],
        "oral_clearance_valid": cand["oral_clearance"]["maximum_signed_distance_m"]
        < 0.0,
        "front_silhouette_rms_no_worse_than_previous": (
            cand_cmp["front_silhouette_rms_vs_baseline_mm"]
            <= prev_cmp["front_silhouette_rms_vs_baseline_mm"]
        ),
        "midline_profile_rms_no_worse_than_previous": (
            cand_cmp["midline_profile_rms_vs_baseline_mm"]
            <= prev_cmp["midline_profile_rms_vs_baseline_mm"]
        ),
        "mctc_area_cv_improved": (
            cand_cross["mouth_corner_to_chin_area_cv"]
            <= base_cross["mouth_corner_to_chin_area_cv"]
            and cand_cross["mouth_corner_to_chin_area_cv"]
            < prev_cross["mouth_corner_to_chin_area_cv"]
        ),
        "chin_underside_preserved": (
            cand_cross["chin_center_density_faces_per_cm2"]
            < base_cross["chin_center_density_faces_per_cm2"] * 0.6
            and cand_cross["chin_underside_ar_max"]
            < base_cross["chin_underside_ar_max"] * 0.3
        ),
        "edge_flow_preserved_vs_v2": (
            cand["_half_faces_match_v2"]
            and cand["authoring_polygon_breakdown"]
            == v2["authoring_polygon_breakdown"]
        ),
        "crease_counts_preserved_vs_v2": cand["crease_counts"]
        == v2["crease_counts"],
    }
    return thresholds, gates


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=Path("output/lower-face-topology-v3")
    )
    args = parser.parse_args(argv)
    out_root = args.out.resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    results = {}
    all_passed = True
    for fixture_name in FIXTURES:
        style = load_fixture(fixture_name)
        runs = {}
        half_faces_map = {}
        for ver in ("baseline", "previous", "v2", "candidate"):
            rec, half_faces = _evaluate_version(style, ver)
            runs[ver] = rec
            half_faces_map[ver] = half_faces
        runs["candidate"]["_half_faces_match_v2"] = (
            half_faces_map["candidate"] == half_faces_map["v2"]
        )
        base_m = runs["baseline"]["evaluated_metrics"]
        prev_m = runs["previous"]["evaluated_metrics"]
        comparisons = {
            "previous_vs_baseline": compare_metrics(base_m, prev_m),
            "v2_vs_baseline": compare_metrics(
                base_m, runs["v2"]["evaluated_metrics"]
            ),
            "candidate_vs_baseline": compare_metrics(
                base_m, runs["candidate"]["evaluated_metrics"]
            ),
            "candidate_vs_previous": compare_metrics(
                prev_m, runs["candidate"]["evaluated_metrics"]
            ),
            "candidate_vs_v2": compare_metrics(
                runs["v2"]["evaluated_metrics"], runs["candidate"]["evaluated_metrics"]
            ),
        }
        thresholds, gates = _evaluate_gates(runs, comparisons)
        runs["candidate"].pop("_half_faces_match_v2", None)
        fixture_passed = all(gates.values())
        all_passed = all_passed and fixture_passed
        results[fixture_name] = {
            **runs,
            "comparisons": comparisons,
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
    report_path = out_root / "comparison_report_v3.json"
    report_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    summary = {
        fn: {
            "fixture_passed": results[fn]["fixture_passed"],
            "thresholds": results[fn]["thresholds"],
            "gate_checks": results[fn]["gate_checks"],
            "candidate_vs_baseline": results[fn]["comparisons"][
                "candidate_vs_baseline"
            ],
            "v2_vs_baseline": results[fn]["comparisons"]["v2_vs_baseline"],
            "previous_vs_baseline": results[fn]["comparisons"][
                "previous_vs_baseline"
            ],
        }
        for fn in FIXTURES
    }
    print("COMPARISON_V3_SUMMARY:", json.dumps(summary, indent=2))
    print("ALL_PASSED:", all_passed, "REPORT_PATH:", str(report_path))
    if not all_passed:
        sys.exit(2)


if __name__ == "__main__":
    main()
