"""Unit tests for lower-face topology rebuild, mesh quality metrics, and neutrality."""

import math
import sys
import unittest
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from fixtures import build_baseline_cage, load_fixture
from metrics import compare_metrics, evaluate_mesh
from topology import build_rebuilt_face_cage
from topology_v1 import build_rebuilt_face_cage as build_v1_face_cage
from topology_v2 import build_rebuilt_face_cage as build_v2_face_cage
from topology_v3 import build_rebuilt_face_cage as build_v3_face_cage
from topology_v4_experimental import build_rebuilt_face_cage as build_v4_exp_cage
from topology_v5 import build_rebuilt_face_cage as build_v5_face_cage
from topology_v6 import build_rebuilt_face_cage as build_v6_face_cage
from topology_v7 import build_rebuilt_face_cage as build_v7_face_cage
from world_crease_audit import (
    audit_world_creases,
    audit_world_creases_retopology,
    build_world_crease_snapshot,
    invert_rigid_matrix,
    make_rigid_matrix,
    make_wrong_adjacent_face_cases,
    permute_mesh_and_creases,
    transform_verts_to_world,
)

FORBIDDEN_MARKERS = (
    "silver_wolf",
    "silverwolf",
    "silver wolf",
    "银狼",
    "recovered-reference",
)


def _sample_creases(cage: dict) -> list:
    rim = cage["mouth_rim_ids"]
    creases = [(rim[i], rim[i + 1], 1.0, "aperture") for i in range(len(rim) - 1)]
    for fi in range(0, min(6, cage["front_count"])):
        f = cage["faces"][fi]
        creases.append((f[0], f[1], 0.5, "center"))
    return creases


class LowerFaceTopologyTests(unittest.TestCase):
    def test_source_neutrality_no_reference_asset_dependency(self):
        for name in (
            "__init__.py",
            "fixtures.py",
            "metrics.py",
            "topology.py",
            "topology_v1.py",
            "topology_v2.py",
            "topology_v3.py",
            "topology_v4_experimental.py",
            "topology_v5.py",
            "topology_v6.py",
            "topology_v7.py",
            "lip_crease_audit.py",
            "world_crease_audit.py",
            "blender_verify.py",
            "blender_compare_v2.py",
            "blender_compare_v3.py",
            "blender_compare_v4.py",
            "blender_compare_v5.py",
            "blender_compare_v6.py",
            "blender_compare_v7.py",
        ):
            source = (HERE / name).read_text(encoding="utf-8").lower()
            for marker in FORBIDDEN_MARKERS:
                self.assertNotIn(marker, source, f"{name} contains forbidden marker")

    def test_default_topology_resolves_to_v3_not_v5(self):
        default_bytes = (HERE / "topology.py").read_bytes()
        v3_bytes = (HERE / "topology_v3.py").read_bytes()
        v5_bytes = (HERE / "topology_v5.py").read_bytes()
        self.assertEqual(default_bytes, v3_bytes)
        self.assertNotEqual(default_bytes, v5_bytes)
        for fixture_name in ("retained_baseline", "faye_straight_tapered"):
            with self.subTest(fixture=fixture_name):
                style = load_fixture(fixture_name)
                default_cage = build_rebuilt_face_cage(style)
                v3_cage = build_v3_face_cage(style)
                v5_cage = build_v5_face_cage(style)
                self.assertEqual(default_cage, v3_cage)
                self.assertNotEqual(default_cage["verts"], v5_cage["verts"])

    def test_metrics_detect_synthetic_non_manifold_zero_area_and_sliver(self):
        style = load_fixture("retained_baseline")
        verts = [
            (0.0, -0.08, 1.56),
            (0.01, -0.08, 1.56),
            (0.0, -0.08, 1.57),
            (0.0, -0.08, 1.55),
            (0.005, -0.08, 1.565),
            (0.0, -0.08, 1.56),
            (0.0, -0.08, 1.59),
            (0.02, -0.08, 1.59),
        ]
        faces = [
            (0, 1, 2),
            (0, 3, 1),
            (0, 1, 4),
            (0, 5, 1),
            (0, 1, 7),
        ]
        report = evaluate_mesh(verts, faces, style)
        topo = report["topology"]
        self.assertGreaterEqual(topo["non_manifold_edges"], 1)
        self.assertGreaterEqual(topo["zero_area_faces"], 1)
        self.assertEqual(topo["loose_vertices"], 1)
        self.assertGreater(report["global_quality"]["ar_max"], 2.0)

    def test_rebuilt_cage_improves_both_fixtures_without_breaking_silhouette(self):
        for fixture_name in ("retained_baseline", "faye_straight_tapered"):
            with self.subTest(fixture=fixture_name):
                style = load_fixture(fixture_name)
                baseline = build_baseline_cage(style)
                rebuilt = build_rebuilt_face_cage(style)
                base_row6 = [baseline["verts"][6 * 13 + i] for i in range(13)]
                rebuilt_top = [rebuilt["verts"][i] for i in rebuilt["top_ids"]]
                self.assertEqual(rebuilt_top[:12], base_row6[:12])
                for c_a, c_b in zip(rebuilt_top[12], base_row6[12]):
                    self.assertAlmostEqual(c_a, c_b, delta=0.0001)

                mb = evaluate_mesh(
                    baseline["verts"],
                    baseline["faces"],
                    style,
                    front_count=baseline["front_count"],
                    underside_count=baseline["underside_count"],
                    side_count=baseline["side_count"],
                )
                mr = evaluate_mesh(
                    rebuilt["verts"],
                    rebuilt["faces"],
                    style,
                    front_count=rebuilt["front_count"],
                    underside_count=rebuilt["underside_count"],
                    side_count=rebuilt["side_count"],
                )
                cmp = compare_metrics(mb, mr)
                self.assertTrue(cmp["valid_manifold_and_normals"])
                self.assertEqual(mr["topology"]["loose_vertices"], 0)
                self.assertEqual(mr["topology"]["non_manifold_edges"], 0)
                self.assertEqual(mr["topology"]["high_valence_poles_ge6"], 0)
                self.assertEqual(mr["topology"]["triangle_count"], 1)
                self.assertEqual(mr["topology"]["ngon_count"], 0)
                self.assertLess(
                    mr["cross_region"]["chin_center_density_faces_per_cm2"],
                    mb["cross_region"]["chin_center_density_faces_per_cm2"] * 0.6,
                )
                self.assertLess(
                    mr["cross_region"]["chin_to_cheek_density_ratio"],
                    mb["cross_region"]["chin_to_cheek_density_ratio"] * 0.6,
                )
                self.assertLess(
                    mr["cross_region"]["chin_underside_ar_max"],
                    mb["cross_region"]["chin_underside_ar_max"] * 0.3,
                )
                self.assertLess(
                    mr["regions"]["mouth_corner_to_chin"]["ar_p95"],
                    mb["regions"]["mouth_corner_to_chin"]["ar_p95"],
                )
                self.assertLess(cmp["front_silhouette_rms_vs_baseline_mm"], 1.0)
                self.assertLess(cmp["midline_profile_rms_vs_baseline_mm"], 1.0)
                self.assertLess(mr["contour_fidelity"]["midline_profile_rms_delta_mm"], 1.5)

    def test_candidate_beats_v1_and_does_not_regress_baseline_mctc_dispersion(self):
        for fixture_name in ("retained_baseline", "faye_straight_tapered"):
            with self.subTest(fixture=fixture_name):
                style = load_fixture(fixture_name)
                baseline = build_baseline_cage(style)
                v1 = build_v1_face_cage(style)
                cand = build_rebuilt_face_cage(style)
                mb = evaluate_mesh(
                    baseline["verts"],
                    baseline["faces"],
                    style,
                    front_count=baseline["front_count"],
                    underside_count=baseline["underside_count"],
                    side_count=baseline["side_count"],
                )
                mv1 = evaluate_mesh(
                    v1["verts"],
                    v1["faces"],
                    style,
                    front_count=v1["front_count"],
                    underside_count=v1["underside_count"],
                    side_count=v1["side_count"],
                )
                mc = evaluate_mesh(
                    cand["verts"],
                    cand["faces"],
                    style,
                    front_count=cand["front_count"],
                    underside_count=cand["underside_count"],
                    side_count=cand["side_count"],
                )
                self.assertLessEqual(
                    mc["cross_region"]["mouth_corner_to_chin_area_cv"],
                    mb["cross_region"]["mouth_corner_to_chin_area_cv"],
                )
                self.assertLess(
                    mc["cross_region"]["mouth_corner_to_chin_area_cv"],
                    mv1["cross_region"]["mouth_corner_to_chin_area_cv"],
                )
                self.assertLess(
                    mc["cross_region"]["mouth_corner_to_chin_area_max_over_min"],
                    mv1["cross_region"]["mouth_corner_to_chin_area_max_over_min"],
                )

    def test_v3_preserves_v2_edge_flow_and_connectivity(self):
        for fixture_name in ("retained_baseline", "faye_straight_tapered"):
            with self.subTest(fixture=fixture_name):
                style = load_fixture(fixture_name)
                v2 = build_v2_face_cage(style)
                v3 = build_rebuilt_face_cage(style)
                self.assertEqual(len(v3["verts"]), len(v2["verts"]))
                self.assertEqual(v3["faces"], v2["faces"])
                self.assertEqual(v3["front_count"], v2["front_count"])
                self.assertEqual(v3["underside_count"], v2["underside_count"])
                self.assertEqual(v3["side_count"], v2["side_count"])
                self.assertEqual(v3["top_ids"], v2["top_ids"])
                self.assertEqual(v3["mouth_rim_ids"], v2["mouth_rim_ids"])

    def test_v4_preserves_v2_v3_connectivity_and_v2_mouth_rim(self):
        for fixture_name in ("retained_baseline", "faye_straight_tapered"):
            with self.subTest(fixture=fixture_name):
                style = load_fixture(fixture_name)
                v2 = build_v2_face_cage(style)
                v3 = build_v3_face_cage(style)
                v4 = build_v4_exp_cage(style)
                for ref in (v2, v3):
                    self.assertEqual(len(v4["verts"]), len(ref["verts"]))
                    self.assertEqual(v4["faces"], ref["faces"])
                    self.assertEqual(v4["front_count"], ref["front_count"])
                    self.assertEqual(v4["underside_count"], ref["underside_count"])
                    self.assertEqual(v4["side_count"], ref["side_count"])
                    self.assertEqual(v4["top_ids"], ref["top_ids"])
                    self.assertEqual(v4["mouth_rim_ids"], ref["mouth_rim_ids"])
                for idx_a, idx_b in zip(v2["mouth_rim_ids"], v4["mouth_rim_ids"]):
                    for c_a, c_b in zip(v2["verts"][idx_a], v4["verts"][idx_b]):
                        self.assertAlmostEqual(c_a, c_b, delta=1e-9)

    def test_v5_explicit_preserves_connectivity_seam_rim_and_metrics(self):
        for fixture_name in ("retained_baseline", "faye_straight_tapered"):
            with self.subTest(fixture=fixture_name):
                style = load_fixture(fixture_name)
                baseline = build_baseline_cage(style)
                v1 = build_v1_face_cage(style)
                v2 = build_v2_face_cage(style)
                v3 = build_v3_face_cage(style)
                v5 = build_v5_face_cage(style)
                for ref in (v2, v3):
                    self.assertEqual(len(v5["verts"]), len(ref["verts"]))
                    self.assertEqual(v5["faces"], ref["faces"])
                    self.assertEqual(v5["front_count"], ref["front_count"])
                    self.assertEqual(v5["underside_count"], ref["underside_count"])
                    self.assertEqual(v5["side_count"], ref["side_count"])
                    self.assertEqual(v5["top_ids"], ref["top_ids"])
                    self.assertEqual(v5["mouth_rim_ids"], ref["mouth_rim_ids"])
                for idx_a, idx_b in zip(v2["mouth_rim_ids"], v5["mouth_rim_ids"]):
                    for c_a, c_b in zip(v2["verts"][idx_a], v5["verts"][idx_b]):
                        self.assertAlmostEqual(c_a, c_b, delta=1e-9)
                base_row6 = [baseline["verts"][6 * 13 + i] for i in range(13)]
                v5_top = [v5["verts"][i] for i in v5["top_ids"]]
                self.assertEqual(v5_top[:12], base_row6[:12])
                for c_a, c_b in zip(v5_top[12], base_row6[12]):
                    self.assertAlmostEqual(c_a, c_b, delta=0.0001)
                mv1 = evaluate_mesh(v1["verts"], v1["faces"], style, front_count=v1["front_count"], underside_count=v1["underside_count"], side_count=v1["side_count"])
                mv5 = evaluate_mesh(v5["verts"], v5["faces"], style, front_count=v5["front_count"], underside_count=v5["underside_count"], side_count=v5["side_count"])
                self.assertLess(mv5["cross_region"]["mouth_corner_to_chin_area_cv"], mv1["cross_region"]["mouth_corner_to_chin_area_cv"])

    def test_world_crease_audit_permutation_and_negative_cases(self):
        for fixture_name in ("retained_baseline", "faye_straight_tapered"):
            with self.subTest(fixture=fixture_name):
                style = load_fixture(fixture_name)
                v5 = build_v5_face_cage(style)
                verts, faces, creases = v5["verts"], v5["faces"], _sample_creases(v5)
                ref_snap = build_world_crease_snapshot(verts, faces, creases)

                pv, pf, pc = permute_mesh_and_creases(verts, faces, creases, seed=11)
                perm_snap = build_world_crease_snapshot(pv, pf, pc)
                perm_audit = audit_world_creases(
                    ref_snap, perm_snap, endpoint_tol_mm=0.01, aperture_endpoint_tol_mm=0.01, weight_tol=0.0,
                    adj_centroid_tol_mm=0.01, aperture_adj_centroid_tol_mm=0.01, adj_normal_tol_deg=0.05, adj_area_ratio_max=1.001,
                )
                self.assertTrue(perm_audit["passed"])
                self.assertEqual(perm_audit["adj_geom_mismatch_count"], 0)
                self.assertEqual(perm_audit["max_matched_endpoint_dist_mm"], 0.0)

                del_snap = build_world_crease_snapshot(verts, faces, creases[1:])
                del_audit = audit_world_creases(ref_snap, del_snap)
                self.assertFalse(del_audit["passed"])
                self.assertEqual(del_audit["missing_creases_count"], 1)

                dup_faces_a = faces + [tuple(reversed(faces[0]))]
                ovl_a = audit_world_creases(ref_snap, build_world_crease_snapshot(verts, dup_faces_a, creases))
                self.assertFalse(ovl_a["passed"])
                self.assertGreaterEqual(ovl_a["overlapping_faces_count"], 1)

                n0 = len(verts)
                dup_verts_b = list(verts) + [verts[i] for i in faces[0]]
                dup_faces_b = list(faces) + [(n0, n0 + 1, n0 + 2, n0 + 3)]
                ovl_b = audit_world_creases(ref_snap, build_world_crease_snapshot(dup_verts_b, dup_faces_b, creases))
                self.assertFalse(ovl_b["passed"])
                self.assertGreaterEqual(ovl_b["overlapping_faces_count"], 1)

    def test_world_crease_audit_non_identity_transform_separates_object_and_world_space(self):
        m_world = make_rigid_matrix(17.0, -23.0, 31.0, 0.12, -0.08, 0.25)
        m_inv = invert_rigid_matrix(m_world)
        for fixture_name in ("retained_baseline", "faye_straight_tapered"):
            with self.subTest(fixture=fixture_name):
                style = load_fixture(fixture_name)
                v5 = build_v5_face_cage(style)
                verts, faces, creases = v5["verts"], v5["faces"], _sample_creases(v5)
                ref_snap = build_world_crease_snapshot(verts, faces, creases)

                comp_local_verts = transform_verts_to_world(verts, m_inv)
                with_mat_snap = build_world_crease_snapshot(comp_local_verts, faces, creases, matrix_world=m_world)
                self.assertTrue(with_mat_snap["matrix_world_applied"])
                pass_audit = audit_world_creases(
                    ref_snap, with_mat_snap, endpoint_tol_mm=0.01, aperture_endpoint_tol_mm=0.01, weight_tol=0.0,
                    adj_centroid_tol_mm=0.01, aperture_adj_centroid_tol_mm=0.01, adj_normal_tol_deg=0.05, adj_area_ratio_max=1.001,
                )
                self.assertTrue(pass_audit["passed"])
                self.assertEqual(pass_audit["max_matched_endpoint_dist_mm"], 0.0)
                self.assertEqual(pass_audit["max_adj_centroid_delta_mm"], 0.0)
                self.assertEqual(pass_audit["max_adj_normal_angle_deg"], 0.0)

                ignored_mat_snap = build_world_crease_snapshot(comp_local_verts, faces, creases, matrix_world=None)
                self.assertFalse(ignored_mat_snap["matrix_world_applied"])
                self.assertFalse(audit_world_creases(ref_snap, ignored_mat_snap)["passed"])

                shifted_snap = build_world_crease_snapshot(verts, faces, creases, matrix_world=m_world)
                self.assertFalse(audit_world_creases(ref_snap, shifted_snap)["passed"])

    def test_world_crease_audit_rejects_same_edge_count_wrong_adjacent_faces(self):
        for fixture_name in ("retained_baseline", "faye_straight_tapered"):
            with self.subTest(fixture=fixture_name):
                style = load_fixture(fixture_name)
                v5 = build_v5_face_cage(style)
                verts, faces, creases = v5["verts"], v5["faces"], _sample_creases(v5)
                ref_snap = build_world_crease_snapshot(verts, faces, creases)
                wrong_cases = make_wrong_adjacent_face_cases(verts, faces, creases)
                for key in ("flipped_normal", "rewired_opposite_verts"):
                    neg = audit_world_creases(ref_snap, build_world_crease_snapshot(*wrong_cases[key]))
                    self.assertFalse(neg["passed"], key)
                    self.assertGreaterEqual(neg["adj_geom_mismatch_count"], 1, key)
                    self.assertEqual(neg["overlapping_faces_count"], 0, key)
                    self.assertEqual(neg["adj_poly_len_mismatch_count"], 0, key)
                    self.assertEqual(neg["invalid_adj_count"], 0, key)
                    self.assertEqual(neg["missing_creases_count"], 0, key)
                    self.assertEqual(neg["extra_creases_count"], 0, key)

    def test_v6_retopology_reduces_lower_bands_moves_poles_to_outer_cheek_and_keeps_default_v3(self):
        self.assertEqual((HERE / "topology.py").read_bytes(), (HERE / "topology_v3.py").read_bytes())
        self.assertNotEqual((HERE / "topology.py").read_bytes(), (HERE / "topology_v6.py").read_bytes())
        for fixture_name in ("retained_baseline", "faye_straight_tapered"):
            with self.subTest(fixture=fixture_name):
                style = load_fixture(fixture_name)
                base, v1, v2, v5, v6 = (
                    build_baseline_cage(style), build_v1_face_cage(style),
                    build_v2_face_cage(style), build_v5_face_cage(style), build_v6_face_cage(style),
                )
                self.assertLess(len(v6["faces"]), len(v5["faces"]))
                self.assertLess(len(v6["verts"]), len(v5["verts"]))
                base_row6 = [base["verts"][6 * 13 + i] for i in range(13)]
                v6_top = [v6["verts"][i] for i in v6["top_ids"]]
                self.assertEqual(v6_top[:12], base_row6[:12])
                for ca, cb in zip(v6_top[12], base_row6[12]):
                    self.assertAlmostEqual(ca, cb, delta=0.0001)
                for ia, ib in zip(v2["mouth_rim_ids"], v6["mouth_rim_ids"]):
                    for ca, cb in zip(v2["verts"][ia], v6["verts"][ib]):
                        self.assertAlmostEqual(ca, cb, delta=1e-9)

                eu, fv = Counter(), Counter()
                for fi in range(v6["front_count"]):
                    f = v6["faces"][fi]
                    for a, b in zip(f, f[1:] + f[:1]):
                        eu[(min(a, b), max(a, b))] += 1
                    for vi in f:
                        fv[vi] += 1
                bnd = {vi for (a, b), cnt in eu.items() if cnt == 1 for vi in (a, b)}
                retopo_poles = [
                    v6["verts"][vi] for vi in range(len(v6["verts"]))
                    if vi not in bnd and v6["verts"][vi][2] < 1.598
                    and (fv[vi] == 3 or (fv[vi] == 5 and v6["verts"][vi][2] >= 1.570))
                ]
                self.assertEqual(len(retopo_poles), 4)
                for pt in retopo_poles:
                    self.assertGreaterEqual(pt[0], 0.035)

                mb = evaluate_mesh(base["verts"], base["faces"], style, front_count=base["front_count"], underside_count=base["underside_count"], side_count=base["side_count"])
                mv1 = evaluate_mesh(v1["verts"], v1["faces"], style, front_count=v1["front_count"], underside_count=v1["underside_count"], side_count=v1["side_count"])
                mv5 = evaluate_mesh(v5["verts"], v5["faces"], style, front_count=v5["front_count"], underside_count=v5["underside_count"], side_count=v5["side_count"])
                mv6 = evaluate_mesh(v6["verts"], v6["faces"], style, front_count=v6["front_count"], underside_count=v6["underside_count"], side_count=v6["side_count"])
                cmp6 = compare_metrics(mb, mv6)
                self.assertTrue(cmp6["valid_manifold_and_normals"])
                self.assertEqual(mv6["topology"]["loose_vertices"], 0)
                self.assertEqual(mv6["topology"]["non_manifold_edges"], 0)
                self.assertEqual(mv6["topology"]["high_valence_poles_ge6"], 0)
                self.assertEqual(mv6["topology"]["triangle_count"], 1)
                self.assertEqual(mv6["topology"]["ngon_count"], 0)
                self.assertLess(mv6["cross_region"]["mouth_corner_to_chin_area_cv"], mv5["cross_region"]["mouth_corner_to_chin_area_cv"])
                self.assertLess(mv6["cross_region"]["mouth_corner_to_chin_area_cv"], mv1["cross_region"]["mouth_corner_to_chin_area_cv"])
                self.assertLess(mv6["cross_region"]["chin_center_density_faces_per_cm2"], mv5["cross_region"]["chin_center_density_faces_per_cm2"])

    def test_world_crease_audit_retopology_passes_valid_and_rejects_broken_chin_chain(self):
        for fixture_name in ("retained_baseline", "faye_straight_tapered"):
            with self.subTest(fixture=fixture_name):
                style = load_fixture(fixture_name)
                v5, v6 = build_v5_face_cage(style), build_v6_face_cage(style)

                def _center_and_ap(cage: dict) -> list:
                    verts = cage["verts"]
                    front_v = {vi for f in cage["faces"][: cage["front_count"]] for vi in f}
                    entries = list(_sample_creases(cage))
                    mids = [
                        i for i in front_v
                        if abs(verts[i][0]) < 1e-6 and 1.551 <= verts[i][2] <= 1.566
                    ]
                    mids.sort(key=lambda i: verts[i][2])
                    for a, b in zip(mids, mids[1:]):
                        z_mid = 0.5 * (verts[a][2] + verts[b][2])
                        entries.append((a, b, 0.02 + 10.0 * (z_mid - 1.552), "center"))
                    return entries

                v5_e, v6_e = _center_and_ap(v5), _center_and_ap(v6)
                v5_snap = build_world_crease_snapshot(v5["verts"], v5["faces"], v5_e)
                v6_snap = build_world_crease_snapshot(v6["verts"], v6["faces"], v6_e)
                ok = audit_world_creases_retopology(v5_snap, v6_snap)
                self.assertTrue(ok["passed"], ok)
                self.assertTrue(ok["retopo_center_chain"]["passed"])

                drop_i = next(
                    i for i, (a, b, _, cat) in enumerate(v6_e)
                    if cat == "center" and 1.551 <= min(v6["verts"][a][2], v6["verts"][b][2]) <= 1.5645
                )
                broken_snap = build_world_crease_snapshot(v6["verts"], v6["faces"], v6_e[:drop_i] + v6_e[drop_i + 1 :])
                bad = audit_world_creases_retopology(v5_snap, broken_snap)
                self.assertFalse(bad["passed"])
                self.assertFalse(bad["retopo_center_chain"]["passed"])

    def test_v7_smooths_cheek_turn_preserves_v6_reduction_seam_rim_and_default_v3(self):
        self.assertEqual((HERE / "topology.py").read_bytes(), (HERE / "topology_v3.py").read_bytes())
        self.assertNotEqual((HERE / "topology.py").read_bytes(), (HERE / "topology_v7.py").read_bytes())
        self.assertNotEqual((HERE / "topology_v6.py").read_bytes(), (HERE / "topology_v7.py").read_bytes())

        def _max_cheek_turn(cage: dict) -> float:
            verts, faces = cage["verts"], cage["faces"][: cage["front_count"]]
            adj = {}
            for f in faces:
                for a, b in zip(f, f[1:] + f[:1]):
                    adj.setdefault(a, set()).add(b)
                    adj.setdefault(b, set()).add(a)
            turns = []
            for vi in cage["top_ids"][5:11]:
                vt = verts[vi]
                above = [n for n in adj[vi] if verts[n][2] > vt[2] + 1e-4]
                below = [n for n in adj[vi] if verts[n][2] < vt[2] - 1e-4]
                va = min(above, key=lambda n: abs(verts[n][0] - vt[0]))
                vb = min(below, key=lambda n: abs(verts[n][0] - vt[0]))
                ux, uz = vt[0] - verts[va][0], vt[2] - verts[va][2]
                wx, wz = verts[vb][0] - vt[0], verts[vb][2] - vt[2]
                dot = max(-1.0, min(1.0, (ux * wx + uz * wz) / (math.hypot(ux, uz) * math.hypot(wx, wz))))
                turns.append(math.degrees(math.acos(dot)))
            return max(turns)

        for fixture_name in ("retained_baseline", "faye_straight_tapered"):
            with self.subTest(fixture=fixture_name):
                style = load_fixture(fixture_name)
                base, v2, v5, v6, v7 = (
                    build_baseline_cage(style), build_v2_face_cage(style),
                    build_v5_face_cage(style), build_v6_face_cage(style), build_v7_face_cage(style),
                )
                self.assertEqual(len(v7["faces"]), len(v6["faces"]))
                self.assertLess(len(v7["faces"]), len(v5["faces"]))
                base_row6 = [base["verts"][6 * 13 + i] for i in range(13)]
                v7_top = [v7["verts"][i] for i in v7["top_ids"]]
                self.assertEqual(v7_top[:12], base_row6[:12])
                for ca, cb in zip(v7_top[12], base_row6[12]):
                    self.assertAlmostEqual(ca, cb, delta=0.0001)
                for ia, ib in zip(v2["mouth_rim_ids"], v7["mouth_rim_ids"]):
                    for ca, cb in zip(v2["verts"][ia], v7["verts"][ib]):
                        self.assertAlmostEqual(ca, cb, delta=1e-9)
                self.assertLess(_max_cheek_turn(v7), 25.0)
                self.assertLess(_max_cheek_turn(v7), _max_cheek_turn(v6) - 20.0)
                mv7 = evaluate_mesh(v7["verts"], v7["faces"], style, front_count=v7["front_count"], underside_count=v7["underside_count"], side_count=v7["side_count"])
                self.assertEqual(mv7["topology"]["loose_vertices"], 0)
                self.assertEqual(mv7["topology"]["non_manifold_edges"], 0)
                self.assertEqual(mv7["topology"]["high_valence_poles_ge6"], 0)
                self.assertEqual(mv7["topology"]["triangle_count"], 1)
                self.assertEqual(mv7["topology"]["ngon_count"], 0)


if __name__ == "__main__":
    unittest.main()
