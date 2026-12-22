"""CPU unit tests for reversible upper_torso_prototype: bounds, manifold, ratios, GLB freeze."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
HAIR_PKG = HERE.parent / "procedural_hair"
for _p in (HERE, HAIR_PKG):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from body_diagnostics import (
    compute_cross_section_profile,
    compute_mesh_vertex_identity,
    compute_neck_connection_metrics,
    inspect_cage_poles,
)
from body_performance_schema1 import (
    export_performance_schema1,
    export_soft_tissue_schema1,
    validate_performance_schema1,
    validate_soft_tissue_schema1,
)
from body_skeleton import (
    CANONICAL_BONES,
    build_humanoid_skeleton,
    compute_skeleton_skin_weights,
    export_rig_layout_schema1,
    validate_rig_layout_schema1,
)
from glb_body_merge import merge_body
from glb_hair_merge import read_glb
from test_procedural_hair import _make_minimal_glb, _synthetic_face_points
from torso_colliders import refit_dynamics_colliders_to_torso
from torso_mesh import build_control_cage, build_upper_torso_geometry
from torso_params import BODY_PRESETS, compute_proportion_report, validate


class UpperTorsoPrototypeTests(unittest.TestCase):
    def test_parameter_validation(self):
        defaults = validate()
        self.assertAlmostEqual(defaults["shoulder_half_width_m"], 0.128)
        self.assertAlmostEqual(defaults["arm_abduction_deg"], 23.5)
        with self.assertRaises(ValueError):
            validate({"unknown_param": 1.0})
        with self.assertRaises(ValueError):
            validate({"shoulder_half_width_m": 0.99})
        with self.assertRaises(TypeError):
            validate({"arm_length_m": True})

    def test_torso_mesh_is_closed_manifold_with_anime_proportions(self):
        face = _synthetic_face_points()
        params = validate()
        pos, nrm, uv0, tris = build_upper_torso_geometry(face, params)
        self.assertTrue(np.isfinite(pos).all() and np.isfinite(nrm).all())
        self.assertTrue(((uv0 >= 0.0) & (uv0 <= 1.0)).all())
        # Verify single connected 1-boundary commercial manifold (open neck/lower-occiput bowl!)
        edges: dict[tuple[int, int], int] = {}
        adj: list[list[int]] = [[] for _ in range(len(pos))]
        for a, b, c in tris:
            ia, ib, ic = int(a), int(b), int(c)
            for u, v in ((ia, ib), (ib, ic), (ic, ia)):
                edges[(u, v)] = edges.get((u, v), 0) + 1
                adj[u].append(v)
        self.assertTrue(all(cnt == 1 for cnt in edges.values()))
        open_edges = [(u, v) for (u, v) in edges if (v, u) not in edges]
        self.assertEqual(len(open_edges), 64)
        # Every open boundary vertex belongs to the single upper neck/lower-occiput rim above chin_z
        chin_z = float(face[:, 2].min())
        open_verts = {u for u, _ in open_edges} | {v for _, v in open_edges}
        self.assertEqual(len(open_verts), 64)
        self.assertTrue(all(float(pos[vi, 2]) > chin_z for vi in open_verts))
        # Euler characteristic V - E + F == 1 (genus-0 manifold with exactly 1 open neck boundary!)
        undirected_edges = (len(edges) + len(open_edges)) // 2
        self.assertEqual(len(pos) - undirected_edges + len(tris), 1)
        # BFS confirms 100% single continuous component (no detached shoulder tubes)
        seen = {0}
        stack = [0]
        while stack:
            cur = stack.pop()
            for nb in adj[cur]:
                if nb not in seen:
                    seen.add(nb)
                    stack.append(nb)
        self.assertEqual(len(seen), len(pos))

        rep = compute_proportion_report(face, pos, params)
        # Lower-occiput bowl stops around ear-base (~30% head height) & soles rest flat on Z = 0.000m
        self.assertTrue(55.0 <= rep["neck_tuck_above_chin_mm"] <= 95.0)
        self.assertAlmostEqual(rep["foot_sole_z_mm"], 0.0, delta=0.5)
        self.assertTrue(5.6 <= rep["estimated_head_count"] <= 6.6)
        # Graceful stylized commercial anime female ratios (on wide 188mm synth skull; ~0.40 & ~1.64 on real Aster 163mm skull)
        self.assertTrue(0.32 <= rep["neck_to_skull_width_ratio"] <= 0.55)
        self.assertTrue(1.38 <= rep["shoulder_to_skull_width_ratio"] <= 2.35)
        self.assertTrue(0.50 <= rep["waist_to_shoulder_ratio"] <= 0.70)
        self.assertTrue(0.52 <= rep["waist_to_hip_ratio"] <= 0.72)
        # Shoulder-to-armpit junction must remain C1-smooth (zero inverted >95° armpit accordion folds)
        t0, t1, t2 = pos[tris[:, 0]], pos[tris[:, 1]], pos[tris[:, 2]]
        fn = np.cross(t1 - t0, t2 - t0)
        fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)
        cen = (t0 + t1 + t2) / 3.0
        edge_fn: dict[tuple[int, int], np.ndarray] = {}
        max_sh_dih = 0.0
        for ti, (a, b, c) in enumerate(tris.tolist()):
            if (
                abs(cen[ti, 0]) < 0.055
                or abs(cen[ti, 0]) > 0.28
                or cen[ti, 2] < chin_z - 0.26
                or cen[ti, 2] > chin_z - 0.02
            ):
                continue
            for u, v in ((a, b), (b, c), (c, a)):
                k = (u, v) if u < v else (v, u)
                if k in edge_fn:
                    dot = float(np.clip(np.dot(edge_fn[k], fn[ti]), -1.0, 1.0))
                    max_sh_dih = max(max_sh_dih, float(np.degrees(np.arccos(dot))))
                else:
                    edge_fn[k] = fn[ti]
        self.assertLess(max_sh_dih, 95.0)
        # 307-item report checks: upright 3-volume posture (no hunchback/swayback) & zero axilla 6-poles
        cs = compute_cross_section_profile(face, pos, params)
        self.assertGreater(cs["posture_checks"]["chest_ahead_of_waist_mm"], 2.0)
        self.assertGreater(cs["posture_checks"]["bust_ahead_of_belly_mm"], 12.0)
        self.assertGreater(cs["posture_checks"]["lumbar_hollow_mm"], 5.5)
        self.assertGreater(cs["posture_checks"]["glute_curve_mm"], 32.0)
        cage_pos, cage_quads = build_control_cage(face, params)
        poles = inspect_cage_poles(cage_pos, cage_quads, chin_z, params)
        self.assertEqual(poles["acromion_peak_poles"], 0)
        self.assertEqual(poles["axilla_chest_valence6plus_poles"], 0)
        # Commercial lower-occiput & jaw-seam checks: zero nape dent, flush jaw snap, no upper skull bloat
        nk = compute_neck_connection_metrics(face, pos, params, body_tris=tris)
        self.assertLessEqual(abs(nk["nape_dent_mm"]), 3.5)
        self.assertLessEqual(nk["max_jaw_seam_gap_mm"], 0.25)
        self.assertTrue(25.0 <= nk["occiput_height_pct_of_head"] <= 36.0)

    def test_multi_family_presets_and_vertex_order_identity_negative_guard(self):
        face = _synthetic_face_points()
        sh_widths: dict[str, float] = {}
        bust_depths: dict[str, float] = {}
        base_pos = None
        base_tris = None
        for preset in ("anime_slender", "anime_standard", "anime_curvy"):
            self.assertIn(preset, BODY_PRESETS)
            p = validate(preset=preset)
            pos, _, _, tris = build_upper_torso_geometry(face, p)
            if preset == "anime_standard":
                base_pos, base_tris = pos, tris
            rep = compute_proportion_report(face, pos, p)
            cs = compute_cross_section_profile(face, pos, p)
            self.assertAlmostEqual(rep["foot_sole_z_mm"], 0.0, delta=0.5)
            self.assertGreater(cs["posture_checks"]["chest_ahead_of_waist_mm"], 2.0)
            sh_widths[preset] = rep["shoulder_width_mm"]
            bust_depths[preset] = cs["sections"]["bust"]["front_depth_mm"]
        # Distinct body-family presets produce strictly ordered design silhouettes
        self.assertLess(sh_widths["anime_slender"], sh_widths["anime_standard"])
        self.assertLess(sh_widths["anime_standard"], sh_widths["anime_curvy"])
        self.assertLess(bust_depths["anime_slender"], bust_depths["anime_standard"])
        self.assertLess(bust_depths["anime_standard"], bust_depths["anime_curvy"])
        # Negative guard: same vertex count with two swapped vertex indices MUST fail identity match!
        assert base_pos is not None and base_tris is not None
        id_orig = compute_mesh_vertex_identity(base_pos, base_tris)
        swapped = base_pos.copy()
        swapped[[0, 1]] = swapped[[1, 0]]
        id_swap = compute_mesh_vertex_identity(swapped, base_tris)
        self.assertEqual(id_orig["vertex_count"], id_swap["vertex_count"])
        self.assertNotEqual(
            id_orig["vertex_order_sha256"], id_swap["vertex_order_sha256"]
        )

    def test_merge_body_freezes_face_and_hair_bit_for_bit(self):
        base_nodes = [
            {"mesh": 0, "name": "Body"},
            {"mesh": 1, "name": "Face", "weights": [0.0, 0.0, 0.0]},
            {"mesh": 2, "name": "Hair"},
        ]
        base_meshes = [
            {"name": "OldBody", "primitives": [{"attributes": {"POSITION": 0}}]},
            {
                "name": "Face",
                "extras": {"targetNames": ["MouthOpen", "blink.L", "blink.R"]},
                "primitives": [{"attributes": {"POSITION": 0}}],
            },
            {"name": "Hair167", "primitives": [{"attributes": {"POSITION": 0}}]},
        ]
        base_glb = _make_minimal_glb(base_nodes, base_meshes, b"\x00" * 36)
        new_body = _make_minimal_glb(
            [{"mesh": 0, "name": "Body", "weights": [0.0]}],
            [
                {
                    "name": "UpperTorsoProto",
                    "weights": [0.0],
                    "extras": {"targetNames": ["HandOpen"]},
                    "primitives": [
                        {
                            "attributes": {"POSITION": 0},
                            "targets": [{"POSITION": 1}],
                        }
                    ],
                }
            ],
            b"\x02" * 24,
        )
        # Attach a sparse morph target accessor to verify sparse bufferView remapping!
        src_doc, src_bin = read_glb(new_body)
        src_doc["accessors"].append(
            {
                "componentType": 5126,
                "count": 3,
                "type": "VEC3",
                "sparse": {
                    "count": 1,
                    "indices": {"bufferView": 0, "componentType": 5123},
                    "values": {"bufferView": 0},
                },
            }
        )
        from glb_body_merge import _pack_glb

        new_body = _pack_glb(src_doc, src_bin)
        merged, rep = merge_body(base_glb, new_body)
        self.assertTrue(rep["frozen_roles"]["Face"])
        self.assertTrue(rep["frozen_roles"]["Hair"])
        self.assertTrue(rep["original_binary_prefix_preserved"])
        doc, _ = read_glb(merged)
        self.assertEqual(doc["meshes"][0]["name"], "UpperTorsoProto")
        self.assertEqual(doc["meshes"][0]["extras"]["targetNames"], ["HandOpen"])
        tgt_acc_i = doc["meshes"][0]["primitives"][0]["targets"][0]["POSITION"]
        tgt_sp = doc["accessors"][tgt_acc_i]["sparse"]
        self.assertGreater(tgt_sp["indices"]["bufferView"], 0)
        self.assertGreater(tgt_sp["values"]["bufferView"], 0)
        self.assertEqual(doc["meshes"][2]["name"], "Hair167")
        self.assertEqual(
            doc["meshes"][1]["extras"]["targetNames"],
            ["MouthOpen", "blink.L", "blink.R"],
        )

    def test_refit_colliders_avoids_chest_arm_saddle_trap_and_preserves_chains(self):
        face = _synthetic_face_points()
        params = validate()
        pos, _, _, _ = build_upper_torso_geometry(face, params)
        chin_y = float(face[:, 2].min())
        dyn = {
            "schema": 3,
            "weights": {"0": [], "2": [[0, [[5, 1.0]]]]},
            "head_surface": {"parent": 5, "bvh_origin": [0.0, chin_y + 0.10, 0.0]},
            "chains": [
                {
                    "name": "tail_main",
                    "radius": 0.013,
                    "motion": {"pinned_nodes": [0]},
                    "points": [
                        [0.14, chin_y + 0.05, -0.04],
                        [0.18, chin_y - 0.08, -0.08],
                        [0.20, chin_y - 0.22, -0.10],
                    ],
                }
            ],
            "colliders": [],
        }
        out = refit_dynamics_colliders_to_torso(dyn, pos, face, params)
        # Chains, weights, and head_surface remain untouched; only Body colliders refitted!
        self.assertEqual(out["chains"], dyn["chains"])
        self.assertEqual(out["weights"], dyn["weights"])
        self.assertEqual(out["head_surface"], dyn["head_surface"])
        cmap = {c["name"]: c for c in out["colliders"]}
        self.assertEqual(len(cmap), 7)
        # Verify chest_upper and arm_r do NOT form a deep (>20 mm) concave saddle deadlock!
        chest_outer_x = (
            abs(cmap["chest_upper"]["end"][0]) + cmap["chest_upper"]["radius"]
        )
        arm_inner_x = abs(cmap["arm_r"]["start"][0]) - cmap["arm_r"]["radius"]
        self.assertLess(chest_outer_x - arm_inner_x, 0.025)
        # Verify shoulder_l/r capsules match slender A-pose & arms parent to canonical arm.L(6)/arm.R(8)
        self.assertLessEqual(cmap["shoulder_l"]["radius"], 0.056)
        self.assertLessEqual(cmap["shoulder_r"]["radius"], 0.056)
        self.assertEqual(cmap["arm_l"]["parent"], 6)
        self.assertEqual(cmap["arm_r"]["parent"], 8)
        self.assertGreater(
            abs(cmap["arm_r"]["end"][0]), abs(cmap["arm_r"]["start"][0]) + 0.045
        )
        # Verify dynamic chain nodes stay strictly clear of every refitted capsule at rest
        for col in out["colliders"]:
            a = np.asarray(col["start"], dtype=np.float64)
            b = np.asarray(col["end"], dtype=np.float64)
            ab = b - a
            denom = float(np.dot(ab, ab))
            for pt_raw in out["chains"][0]["points"][1:]:
                pt = np.asarray(pt_raw, dtype=np.float64)
                t = (
                    0.0
                    if denom < 1e-12
                    else float(np.clip(np.dot(pt - a, ab) / denom, 0.0, 1.0))
                )
                dist = float(np.linalg.norm(pt - (a + t * ab)))
                self.assertGreaterEqual(dist, col["radius"] + 0.013 + 0.002)

    def test_humanoid_skeleton_rig_layout_and_skin_weights(self):
        face = _synthetic_face_points()
        chin_z = float(face[:, 2].min())
        params = validate()
        skel = build_humanoid_skeleton(chin_z, params)
        layout = export_rig_layout_schema1(skel)
        self.assertEqual(validate_rig_layout_schema1(layout), [])
        self.assertEqual(
            [b["name"] for b in layout["bones"]],
            list(CANONICAL_BONES),
        )
        # Physiological rest posture: elbow posterior to shoulder, wrist anterior to elbow, knee micro-bend
        lm = skel["landmarks"]
        self.assertGreater(float(lm["elbow_r"][1]), float(lm["glenohumeral_r"][1]))
        self.assertLess(float(lm["wrist_r"][1]), float(lm["elbow_r"][1]))
        self.assertLess(float(lm["knee_r"][0]), float(lm["hip_socket_r"][0]))
        self.assertLess(float(lm["knee_r"][1]), float(lm["hip_socket_r"][1]))
        # Negative guard: zero-length bone segment must fail Schema-1 rig layout validation
        bad = export_rig_layout_schema1(skel)
        bad["bones"][3]["tail"] = list(bad["bones"][3]["head"])
        self.assertNotEqual(validate_rig_layout_schema1(bad), [])
        # Skin weights: 1..4 normalized influences summing to 1.0, strict L/R limb separation
        pos, _, _, _ = build_upper_torso_geometry(face, params)
        weights = compute_skeleton_skin_weights(pos, skel)
        self.assertEqual(len(weights), len(pos))
        for vi, infs in enumerate(weights):
            self.assertTrue(1 <= len(infs) <= 4)
            self.assertAlmostEqual(sum(float(w) for _, w in infs), 1.0, places=5)
            if pos[vi, 0] > 0.05:
                self.assertTrue(
                    all(int(bi) not in (6, 7, 10, 11, 14) for bi, _ in infs)
                )

    def test_neck_arm_wrist_and_hand_anatomical_proportions(self):
        face = _synthetic_face_points()
        chin_z = float(face[:, 2].min())
        params = validate()
        pos, _, _, _ = build_upper_torso_geometry(face, params)
        skel = build_humanoid_skeleton(chin_z, params)
        lm = skel["landmarks"]

        # 1. Oval swan neck: mid-neck width > front-to-back depth (eliminates thick stovepipe side-neck)
        mid_nk = pos[
            (np.abs(pos[:, 2] - (chin_z - 0.022)) < 0.006) & (np.abs(pos[:, 0]) < 0.08)
        ]
        nk_w = float(mid_nk[:, 0].max() - mid_nk[:, 0].min())
        nk_d = float(mid_nk[:, 1].max() - mid_nk[:, 1].min())
        self.assertGreater(nk_w, nk_d * 1.04)

        # 2. Chain-link upper arm (non-circular) & flat-oval bony wrist -> sleek non-shovel palm
        right_pts = pos[pos[:, 0] > 0.08]
        t_hum = lm["t_humerus_r"]
        t_rad = lm["t_forearm_r"]

        def _slice_axes(origin: np.ndarray, axis: np.ndarray) -> tuple[float, float]:
            rel = right_pts - origin
            along = rel @ axis
            perp = rel - np.outer(along, axis)
            pts_s = perp[
                (np.abs(along) < 0.008) & (np.linalg.norm(perp, axis=1) < 0.065)
            ]
            _, vecs = np.linalg.eigh(np.cov(pts_s.T))
            maj = float((pts_s @ vecs[:, 2]).max() - (pts_s @ vecs[:, 2]).min())
            mnr = float((pts_s @ vecs[:, 1]).max() - (pts_s @ vecs[:, 1]).min())
            return maj, mnr

        ua_maj, ua_min = _slice_axes(lm["glenohumeral_r"] + t_hum * 0.14, t_hum)
        wr_maj, wr_min = _slice_axes(lm["wrist_r"], t_rad)
        pm_knk_maj, _ = _slice_axes(lm["wrist_r"] + t_rad * 0.046, t_rad)
        self.assertGreater(ua_maj / ua_min, 1.06)
        self.assertTrue(1.30 <= (wr_maj / wr_min) <= 1.85)
        # Trapezoidal palm + abducted thumb span at MCP (+46mm) must flare decisively past the dainty wrist (1.45x..2.25x)!
        self.assertTrue(1.45 <= (pm_knk_maj / wr_maj) <= 2.25)

        # 3. Hand/wrist must have ZERO collapsed 180° ribbon folds & 100% isolated forearm skinning
        _, _, _, tris = build_upper_torso_geometry(face, params)
        t0, t1, t2 = pos[tris[:, 0]], pos[tris[:, 1]], pos[tris[:, 2]]
        fn = np.cross(t1 - t0, t2 - t0)
        fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)
        cen = (t0 + t1 + t2) / 3.0
        emap: dict[tuple[int, int], np.ndarray] = {}
        max_hand_dih = 0.0
        for ti, (a, b, c) in enumerate(tris.tolist()):
            if abs(cen[ti, 0]) < 0.22:
                continue
            for u, v in ((a, b), (b, c), (c, a)):
                k = (u, v) if u < v else (v, u)
                if k in emap:
                    dot = float(np.clip(np.dot(emap[k], fn[ti]), -1.0, 1.0))
                    max_hand_dih = max(max_hand_dih, float(np.degrees(np.arccos(dot))))
                else:
                    emap[k] = fn[ti]
        self.assertLess(max_hand_dih, 148.0)

        weights = compute_skeleton_skin_weights(pos, skel)
        wri_r = lm["wrist_r"]
        for vi in np.where((pos[:, 0] > 0.22) & ((pos - wri_r) @ t_rad > 0.0))[0]:
            self.assertEqual(weights[int(vi)], [[9, 1.0]])
        # Outer hip/pelvis must have ZERO upper-limb (6..9) weight bleed when flexing the elbow
        waist_z = float(lm["waist_z"])
        for vi in np.where((np.abs(pos[:, 0]) < 0.166) & (pos[:, 2] < waist_z - 0.04))[
            0
        ]:
            self.assertTrue(
                all(int(bi) not in (6, 7, 8, 9) for bi, _ in weights[int(vi)])
            )

    def test_schema1_performance_soft_tissue_and_imported_vertex_remap(self):
        face = _synthetic_face_points()
        chin_z = float(face[:, 2].min())
        params = validate()
        pos, _, _, _ = build_upper_torso_geometry(face, params)
        skel = build_humanoid_skeleton(chin_z, params)
        weights = compute_skeleton_skin_weights(pos, skel)

        # Simulate UV-seam vertex split + Godot ImporterMesh vertex-cache permutation
        pos_yup = np.column_stack([pos[:, 0], pos[:, 2], -pos[:, 1]]).astype(np.float32)
        seam_split_yup = np.vstack([pos_yup, pos_yup[:64]])
        rng = np.random.default_rng(42)
        perm = rng.permutation(len(seam_split_yup))
        godot_imported_yup = seam_split_yup[perm]

        perf, meta = export_performance_schema1(
            godot_imported_yup, 128, 256, pos, weights, skel
        )
        soft = export_soft_tissue_schema1(len(godot_imported_yup))
        counts = (len(godot_imported_yup), 128, 256)
        self.assertEqual(validate_performance_schema1(perf, counts), [])
        self.assertEqual(validate_soft_tissue_schema1(soft, counts[0]), [])
        self.assertFalse(meta["finger_bones_present"])
        self.assertLess(meta["max_weight_remap_distance_mm"], 0.005)
        # Verify every permuted vertex recovered the exact bone weights of its geometric source!
        expected_split = [*weights, *weights[:64]]
        for idx_gd, idx_orig in enumerate(perm.tolist()):
            self.assertEqual(perf["weights"][0][idx_gd], expected_split[idx_orig])
        # Negative guard: pre-export vertex count (len(pos)) must be rejected against counts!
        self.assertNotEqual(
            validate_performance_schema1(perf, (len(pos), 128, 256)), []
        )
        # Verify refit_dynamics_colliders_to_torso syncs source_vertices['0'] to imported Body count
        dyn_in = {
            "schema": 3,
            "source_vertices": {"0": 3251, "2": 256},
            "weights": {"0": [], "2": []},
            "head_surface": {"parent": 5, "bvh_origin": [0.0, chin_z + 0.1, 0.0]},
            "chains": [],
            "colliders": [],
        }
        dyn_out = refit_dynamics_colliders_to_torso(
            dyn_in, pos, face, params, body_vertex_count=len(godot_imported_yup)
        )
        self.assertEqual(dyn_out["source_vertices"]["0"], len(godot_imported_yup))


if __name__ == "__main__":
    unittest.main()
