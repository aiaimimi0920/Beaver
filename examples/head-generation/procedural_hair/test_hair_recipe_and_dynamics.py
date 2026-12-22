"""CPU unit tests for HairRecipe platformization, Y-Split, 3-level LOD, and Schema 3 dynamics."""

from __future__ import annotations

import copy
import json
import struct
import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from dynamics_export import align_dynamics_to_vertex_order, build_schema3_dynamics
from glb_hair_merge import write_hair_definition_tres
from parameters import resolve_palette, validate
from recipe import load_recipe, validate_recipe
from recipe_eval import evaluate_recipe
from skull_fit import fit_skull
from strand_loft import sample_adaptive_curve
from test_procedural_hair import _synthetic_face_points


def _synthetic_body_points() -> np.ndarray:
    """Create a synthetic neck + shoulder point cloud matching Aster proportions."""
    theta = np.linspace(0.0, 2.0 * np.pi, 48, endpoint=False)
    neck = np.column_stack(
        [0.045 * np.cos(theta), 0.01 + 0.045 * np.sin(theta), np.full(48, 1.48)]
    )
    sx = np.linspace(-0.18, 0.18, 60)
    shoulders = np.column_stack([sx, np.full(60, 0.01), np.full(60, 1.40)])
    return np.vstack([neck, shoulders])


def _pack_role_glb(
    body_yup: np.ndarray,
    face_yup: np.ndarray,
    hair_yup: np.ndarray,
    hair_tris: np.ndarray,
) -> bytes:
    """Pack a minimal valid 3-node (Body/Face/Hair) GLB with positions and triangle indices."""
    chunks: list[bytes] = []
    bvs: list[dict] = []
    accs: list[dict] = []

    def _add(arr: np.ndarray, comp: int, atype: str) -> int:
        raw = arr.tobytes()
        pad = -len(raw) % 4
        off = sum(len(c) for c in chunks)
        chunks.append(raw + b"\x00" * pad)
        bv_i = len(bvs)
        bvs.append({"buffer": 0, "byteOffset": off, "byteLength": len(raw)})
        acc_i = len(accs)
        accs.append(
            {
                "bufferView": bv_i,
                "componentType": comp,
                "count": len(arr),
                "type": atype,
            }
        )
        return acc_i

    tri0 = np.array([[0, 1, 2]], dtype=np.uint32)
    face_tri = np.array([[0, 1, 2], [2, 3, 4], [4, 5, 6]], dtype=np.uint32)
    meshes = []
    nodes = []
    for i, (name, pts, tris) in enumerate(
        (
            ("Body", body_yup, tri0),
            ("Face", face_yup, face_tri),
            ("Hair", hair_yup, hair_tris),
        )
    ):
        p_acc = _add(pts.astype(np.float32), 5126, "VEC3")
        i_acc = _add(tris.reshape(-1).astype(np.uint32), 5125, "SCALAR")
        meshes.append(
            {
                "name": name,
                "primitives": [{"attributes": {"POSITION": p_acc}, "indices": i_acc}],
            }
        )
        nodes.append({"name": name, "mesh": i})

    bin_b = b"".join(chunks)
    doc = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(bin_b)}],
        "bufferViews": bvs,
        "accessors": accs,
        "nodes": nodes,
        "meshes": meshes,
    }
    j_b = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    j_b += b" " * (-len(j_b) % 4)
    total = 12 + 8 + len(j_b) + 8 + len(bin_b)
    return (
        struct.pack("<III", 0x46546C67, 2, total)
        + struct.pack("<II", len(j_b), 0x4E4F534A)
        + j_b
        + struct.pack("<II", len(bin_b), 0x004E4942)
        + bin_b
    )


class HairRecipeAndDynamicsTests(unittest.TestCase):
    def test_shipped_recipes_validate_and_have_unique_ids(self):
        for fname, min_strands in (
            ("short_asym_ear.json", 30),
            ("long_side_ponytail.json", 30),
            ("high_twintails.json", 30),
            ("long_hime_straight.json", 30),
            ("fluffy_wolf_bob.json", 30),
        ):
            rec = load_recipe(HERE / "recipes" / fname)
            self.assertEqual(rec["schema"], 1)
            self.assertGreaterEqual(len(rec["strands"]), min_strands)
            ids = [s["strand_id"] for s in rec["strands"]]
            self.assertEqual(len(ids), len(set(ids)))
        tt = load_recipe(HERE / "recipes/high_twintails.json")
        self.assertIn("left", tt["tie_anchors"])
        self.assertIn("right", tt["tie_anchors"])

    def test_recipe_validation_rejects_duplicates_and_bad_forks(self):
        rec = load_recipe(HERE / "recipes/short_asym_ear.json")
        dup = copy.deepcopy(rec)
        dup["strands"].append(copy.deepcopy(dup["strands"][0]))
        with self.assertRaises(ValueError):
            validate_recipe(dup)

        bad_fork = copy.deepcopy(rec)
        bad_fork["strands"][0]["forks"] = [{"fork_id": "bad", "split_u": 1.2}]
        with self.assertRaises(ValueError):
            validate_recipe(bad_fork)

    def test_curvature_adaptive_sampling_concentrates_points_at_bend(self):
        pts = np.array(
            [
                [0.0, 0.0, 0.0],
                [0.0, 0.0, -0.10],
                [0.01, 0.0, -0.11],
                [0.10, 0.0, -0.11],
            ]
        )
        uniform, _ = sample_adaptive_curve(pts, 20, curvature_weight=0.0)
        adaptive, _ = sample_adaptive_curve(pts, 20, curvature_weight=0.8)
        bend = np.array([0.005, 0.0, -0.105])
        near_u = int(np.sum(np.linalg.norm(uniform - bend, axis=1) < 0.025))
        near_a = int(np.sum(np.linalg.norm(adaptive - bend, axis=1) < 0.025))
        self.assertGreater(near_a, near_u)

    def test_local_overrides_and_3level_volume_preserving_lod(self):
        skull = fit_skull(_synthetic_face_points())
        body = _synthetic_body_points()
        for fname in (
            "short_asym_ear.json",
            "long_side_ponytail.json",
            "high_twintails.json",
            "long_hime_straight.json",
            "fluffy_wolf_bob.json",
        ):
            rec = load_recipe(HERE / "recipes" / fname)
            tri_counts = []
            for lod in (0, 1, 2):
                pos, nrm, uv0, geo_nrm, tris, own, _info = evaluate_recipe(
                    rec, skull, body_points=body, lod_level=lod
                )
                self.assertTrue(np.isfinite(pos).all() and np.isfinite(nrm).all())
                self.assertTrue(np.isfinite(geo_nrm).all())
                self.assertTrue(((uv0 >= 0.0) & (uv0 <= 1.0)).all())
                self.assertEqual(len(own.strand_ids), len(pos))
                self.assertEqual(len(own.u_coords), len(pos))
                self.assertTrue(((own.u_coords >= 0.0) & (own.u_coords <= 1.0)).all())
                tri_counts.append(len(tris))
            self.assertGreater(tri_counts[0], tri_counts[1])
            self.assertGreater(tri_counts[1], tri_counts[2])

        rec_short = load_recipe(HERE / "recipes/short_asym_ear.json")
        _, _, _, _, tris_base, _, m_base = evaluate_recipe(
            rec_short, skull, lod_level=0
        )
        rec_ov = copy.deepcopy(rec_short)
        rec_ov["overrides"] = {"crown_ahoge": {"enabled": False}}
        _, _, _, _, tris_ov, _, m_ov = evaluate_recipe(rec_ov, skull, lod_level=0)
        self.assertEqual(m_ov["total_lock_count"], m_base["total_lock_count"] - 1)
        self.assertLess(len(tris_ov), len(tris_base))

    def test_schema3_dynamics_contract_and_godot_vertex_alignment(self):
        face = _synthetic_face_points()
        skull = fit_skull(face)
        body = _synthetic_body_points()
        rec = load_recipe(HERE / "recipes/long_side_ponytail.json")
        pos, _, _, _, tris, own, _ = evaluate_recipe(
            rec, skull, body_points=body, lod_level=0
        )

        def to_yup(arr: np.ndarray) -> np.ndarray:
            return np.column_stack([arr[:, 0], arr[:, 2], -arr[:, 1]])

        pos_yup = to_yup(pos)
        glb = _pack_role_glb(to_yup(body), to_yup(face), pos_yup, tris)
        dyn = build_schema3_dynamics(glb, pos, own, style_id=rec["style_id"])
        self.assertEqual(dyn["schema"], 3)
        self.assertGreaterEqual(len(dyn["chains"]), 6)
        self.assertEqual(len(dyn["bones"]), len(set(dyn["bones"])))

        # Normalized weights summing to 1.0, 1..4 influences per vertex
        mw = dyn["weights"]["2"]
        self.assertGreater(len(mw), 1000)
        for vi, infl in mw:
            self.assertGreaterEqual(int(vi), 0)
            self.assertLess(int(vi), len(pos_yup))
            self.assertGreaterEqual(len(infl), 1)
            self.assertLessEqual(len(infl), 4)
            wsum = sum(float(p[1]) for p in infl)
            self.assertAlmostEqual(wsum, 1.0, places=4)

        # Outward unit normals on surface contact planes & rest-safe collider clamping
        colliders = dyn["colliders"]
        for ch in dyn["chains"]:
            self.assertGreaterEqual(len(ch["surface_samples"]), 1)
            for smp in ch["surface_samples"]:
                nvec = np.asarray(smp[2][:3], dtype=np.float64)
                self.assertAlmostEqual(float(np.linalg.norm(nvec)), 1.0, places=3)
            c_rad = float(ch["radius"])
            n_pin = len(ch["motion"]["pinned_nodes"])
            for node in ch["points"][n_pin:]:
                p = np.asarray(node, dtype=np.float64)
                for col in colliders:
                    a = np.asarray(col["start"], dtype=np.float64)
                    b = np.asarray(col["end"], dtype=np.float64)
                    ab = b - a
                    t = float(
                        np.clip(
                            np.dot(p - a, ab) / max(float(np.dot(ab, ab)), 1e-12),
                            0.0,
                            1.0,
                        )
                    )
                    dist = float(np.linalg.norm(p - (a + t * ab)))
                    self.assertGreater(dist, float(col["radius"]) + c_rad - 1e-4)

        # 1-to-1 Godot vertex-order alignment under random permutation
        rng = np.random.default_rng(168)
        perm = rng.permutation(len(pos_yup))
        godot_verts = pos_yup[perm]
        aligned = align_dynamics_to_vertex_order(dyn, pos_yup, godot_verts)
        for ch in aligned["chains"]:
            for smp in ch["surface_samples"]:
                err = float(
                    np.linalg.norm(np.asarray(smp[0]) - godot_verts[int(smp[4])])
                )
                self.assertLess(err, 1e-5)
        # Idempotency guard: calling align_dynamics_to_vertex_order twice never double-permutes
        aligned_twice = align_dynamics_to_vertex_order(aligned, pos_yup, godot_verts)
        self.assertEqual(aligned_twice["weights"]["2"], aligned["weights"]["2"])

        tres = write_hair_definition_tres(
            "res://assets/aster/ponytail168",
            validate(),
            resolve_palette(),
            hair_dynamics_path="res://assets/aster/ponytail168/hair_dynamic_v1.json",
        )
        self.assertIn(
            'hair_dynamics_data_path = "res://assets/aster/ponytail168/hair_dynamic_v1.json"',
            tres,
        )


if __name__ == "__main__":
    unittest.main()
