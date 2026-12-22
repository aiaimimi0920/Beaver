"""CPU unit tests for procedural_hair: parameters, lofting, oct normals, textures, GLB merge."""

from __future__ import annotations

import json
import struct
import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from build_hair import build_hair_geometry
from glb_hair_merge import merge_hair, read_glb, write_hair_definition_tres
from parameters import resolve_palette, validate
from skull_fit import build_inner_cap, fit_skull
from strand_loft import StrandSpec, loft_strand, oct_decode, oct_encode
from textures import generate_hair_textures


def _synthetic_face_points() -> np.ndarray:
    """Create a synthetic head-sized Face point cloud matching Aster proportions."""
    rng = np.random.default_rng(166)
    u = rng.uniform(-1.0, 1.0, 400)
    v = rng.uniform(-1.0, 1.0, 400)
    x = 0.095 * u
    z = 1.642 + 0.116 * v
    y = -0.095 * np.sqrt(np.clip(1.0 - 0.65 * u * u - 0.45 * v * v, 0.05, 1.0))
    # Add lateral ear samples
    ear_l = np.column_stack(
        [
            np.full(20, -0.105),
            np.linspace(-0.005, 0.025, 20),
            np.linspace(1.605, 1.685, 20),
        ]
    )
    ear_r = ear_l.copy()
    ear_r[:, 0] *= -1.0
    return np.vstack([np.column_stack([x, y, z]), ear_l, ear_r])


def _make_minimal_glb(nodes: list[dict], meshes: list[dict], payload: bytes) -> bytes:
    bin_b = payload + b"\x00" * (-len(payload) % 4)
    doc = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(bin_b)}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(payload)}],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": max(1, len(payload) // 12),
                "type": "VEC3",
            }
        ],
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


class ProceduralHairTests(unittest.TestCase):
    def test_parameter_validation_and_bounds(self):
        defaults = validate()
        self.assertAlmostEqual(defaults["crown_loft_m"], 0.019)
        custom = validate({"side_flare": 1.25, "ahoge_scale": 0.0})
        self.assertAlmostEqual(custom["side_flare"], 1.25)
        self.assertEqual(custom["ahoge_scale"], 0.0)
        for bad in (
            {"unknown_key": 1.0},
            {"side_flare": 5.0},
            {"side_flare": float("nan")},
        ):
            with self.assertRaises(ValueError):
                validate(bad)
        with self.assertRaises(TypeError):
            validate({"ahoge_scale": True})

    def test_oct_normal_encode_decode_roundtrip(self):
        rng = np.random.default_rng(42)
        raw = rng.normal(size=(500, 3))
        unit = raw / np.linalg.norm(raw, axis=1, keepdims=True)
        uv2 = oct_encode(unit)
        self.assertTrue(((uv2 >= 0.0) & (uv2 <= 1.0)).all())
        decoded = oct_decode(uv2)
        dots = np.einsum("ij,ij->i", unit, decoded)
        self.assertGreater(float(dots.min()), 0.99999)

    def test_lofted_strand_is_closed_finite_and_outward_oriented(self):
        pts = np.array(
            [
                [0.0, -0.04, 1.79],
                [0.01, -0.09, 1.75],
                [0.02, -0.11, 1.69],
                [0.03, -0.11, 1.64],
            ]
        )
        spec = StrandSpec(pts, width_m=0.018, thickness_m=0.008, uv_band=0)
        pos, nrm, uv0, geo_nrm, tris = loft_strand(spec, np.array([0.0, 0.008, 1.686]))
        self.assertTrue(np.isfinite(pos).all() and np.isfinite(nrm).all())
        self.assertTrue(((uv0 >= 0.0) & (uv0 <= 1.0)).all())
        # Verify closed manifold: every directed edge has an opposite partner
        edges = {}
        for a, b, c in tris:
            for u, v in ((a, b), (b, c), (c, a)):
                edges[(int(u), int(v))] = edges.get((int(u), int(v)), 0) + 1
        self.assertTrue(all(cnt == 1 for cnt in edges.values()))
        self.assertTrue(all((v, u) in edges for (u, v) in edges))
        self.assertEqual(geo_nrm.shape, pos.shape)

    def test_full_hair_geometry_generation_and_clearance(self):
        face = _synthetic_face_points()
        params = validate()
        pos, nrm, uv0, uv2, tris, metrics = build_hair_geometry(face, params)
        self.assertGreaterEqual(metrics["strand_count"], 40)
        self.assertGreater(metrics["triangle_count"], 7000)
        self.assertGreater(metrics["min_triangle_area_m2"], 1e-10)
        self.assertEqual(metrics["inside_front_face_vertices"], 0)
        self.assertEqual(metrics["inside_ear_vertices"], 0)
        self.assertTrue(((uv0 >= 0.0) & (uv0 <= 1.0)).all())
        self.assertTrue(((uv2 >= 0.0) & (uv2 <= 1.0)).all())
        self.assertEqual(nrm.shape, pos.shape)
        self.assertEqual(tris.shape[1], 3)

    def test_inner_cap_is_closed_double_sided_manifold_with_inward_lining(self):
        skull = fit_skull(_synthetic_face_points())
        pos, nrm, uv0, geo_nrm, tris = build_inner_cap(skull, 0.019, -0.012)
        self.assertEqual(pos.shape, nrm.shape)
        self.assertEqual(geo_nrm.shape, pos.shape)
        self.assertTrue(((uv0 >= 0.0) & (uv0 <= 1.0)).all())
        # Watertight closed thick cap: every directed edge has an exact opposite partner
        edges: dict[tuple[int, int], int] = {}
        for a, b, c in tris.tolist():
            for u, v in ((a, b), (b, c), (c, a)):
                edges[(u, v)] = edges.get((u, v), 0) + 1
        self.assertTrue(all(cnt == 1 for cnt in edges.values()))
        self.assertTrue(all((v, u) in edges for (u, v) in edges))
        # Verify both outward cap and inward/downward dark inner lining exist
        p0, p1, p2 = pos[tris[:, 0]], pos[tris[:, 1]], pos[tris[:, 2]]
        fn = np.cross(p1 - p0, p2 - p0)
        fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)
        rad = (p0 + p1 + p2) / 3.0 - skull.center
        rad /= np.maximum(np.linalg.norm(rad, axis=1, keepdims=True), 1e-12)
        dots = np.einsum("ij,ij->i", fn, rad)
        self.assertGreater(int((dots > 0.2).sum()), 800)
        self.assertGreater(int((dots < -0.2).sum()), 800)

    def test_textures_produce_nonconstant_ao_angel_ring_and_anisotropy(self):
        params = validate()
        palette = resolve_palette()
        base_a, ilm_a, fx_a = generate_hair_textures(palette, params, size=256)
        self.assertEqual(base_a.shape, (256, 256, 4))
        self.assertEqual(ilm_a.shape, (256, 256, 4))
        self.assertEqual(fx_a.shape, (256, 256, 4))
        # Real AO variance in ilm.g (not constant 128!)
        self.assertGreater(int(ilm_a[..., 1].max()) - int(ilm_a[..., 1].min()), 50)
        # Real angel-ring highlight contrast in ilm.r (outer bands lit, inner band 3 dark)
        self.assertGreater(int(ilm_a[:192, :, 0].max()), 200)
        self.assertEqual(int(ilm_a[196:, :, 0].max()), 0)
        # Real Kajiya-Kay anisotropy mask in fx.r
        self.assertGreater(int(fx_a[:192, :, 0].max()), 180)
        self.assertEqual(int(fx_a[196:, :, 0].max()), 0)
        # Inner dark band (band 3) is darker than outer band 1
        self.assertLess(
            float(base_a[200:250, :, :3].mean()), float(base_a[70:120, :, :3].mean())
        )

    def test_merge_hair_preserves_body_and_face_and_definition_tres(self):
        base_nodes = [
            {"mesh": 0, "name": "Body"},
            {"mesh": 1, "name": "Face", "weights": [0.0, 0.0, 0.0]},
            {"mesh": 2, "name": "Hair"},
        ]
        base_meshes = [
            {"name": "Body", "primitives": [{"attributes": {"POSITION": 0}}]},
            {
                "name": "Face",
                "extras": {"targetNames": ["MouthOpen", "blink.L", "blink.R"]},
                "primitives": [{"attributes": {"POSITION": 0}}],
            },
            {"name": "OldHair", "primitives": [{"attributes": {"POSITION": 0}}]},
        ]
        base_glb = _make_minimal_glb(base_nodes, base_meshes, b"\x00" * 36)
        new_hair = _make_minimal_glb(
            [{"mesh": 0, "name": "Hair"}],
            [
                {
                    "name": "NewHair",
                    "primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_1": 0}}],
                }
            ],
            b"\x01" * 24,
        )
        merged, rep = merge_hair(base_glb, new_hair)
        self.assertTrue(rep["frozen_roles"]["Body"])
        self.assertTrue(rep["frozen_roles"]["Face"])
        self.assertTrue(rep["original_binary_prefix_preserved"])
        doc, _ = read_glb(merged)
        self.assertEqual(doc["meshes"][2]["name"], "NewHair")
        self.assertEqual(
            doc["meshes"][1]["extras"]["targetNames"],
            ["MouthOpen", "blink.L", "blink.R"],
        )
        tres = write_hair_definition_tres(
            "res://assets/aster/general_face_eyes_combohair166",
            validate(),
            resolve_palette(),
        )
        self.assertIn("hair_anisotropy_enabled = true", tres)
        self.assertIn("hair_outline_smooth_normal_source = 2", tres)
        self.assertIn("hair_effects = ExtResource", tres)


if __name__ == "__main__":
    unittest.main()
