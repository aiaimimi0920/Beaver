"""Unit tests for v8 rounded side-chin candidate without altering v7 review scope."""

import math
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from fixtures import build_baseline_cage, load_fixture
from metrics import compare_metrics, evaluate_mesh
from test_lower_face_topology import FORBIDDEN_MARKERS
from topology_v2 import build_rebuilt_face_cage as build_v2_face_cage
from topology_v5 import build_rebuilt_face_cage as build_v5_face_cage
from topology_v7 import build_rebuilt_face_cage as build_v7_face_cage
from topology_v8 import build_rebuilt_face_cage as build_v8_face_cage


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


class LowerFaceV8Tests(unittest.TestCase):
    def test_v8_source_neutrality(self):
        for name in ("topology_v8.py", "blender_compare_v8.py", "test_lower_face_v8.py"):
            src = (HERE / name).read_text(encoding="utf-8").lower()
            for marker in FORBIDDEN_MARKERS:
                self.assertNotIn(marker, src, f"{name} contains forbidden marker")

    def test_default_stays_v3_and_v7_stays_preserved(self):
        self.assertEqual((HERE / "topology.py").read_bytes(), (HERE / "topology_v3.py").read_bytes())
        self.assertNotEqual((HERE / "topology.py").read_bytes(), (HERE / "topology_v8.py").read_bytes())
        self.assertNotEqual((HERE / "topology_v7.py").read_bytes(), (HERE / "topology_v8.py").read_bytes())

    def test_v8_rounds_side_chin_keeps_seam_rim_cheek_flow_and_reduced_density(self):
        for fixture_name in ("retained_baseline", "faye_straight_tapered"):
            with self.subTest(fixture=fixture_name):
                style = load_fixture(fixture_name)
                base, v2, v5, v7, v8 = (
                    build_baseline_cage(style), build_v2_face_cage(style),
                    build_v5_face_cage(style), build_v7_face_cage(style), build_v8_face_cage(style),
                )
                self.assertEqual(len(v8["faces"]), len(v7["faces"]))
                self.assertLess(len(v8["faces"]), len(v5["faces"]))
                base_row6 = [base["verts"][6 * 13 + i] for i in range(13)]
                v8_top = [v8["verts"][i] for i in v8["top_ids"]]
                self.assertEqual(v8_top[:12], base_row6[:12])
                for ca, cb in zip(v8_top[12], base_row6[12]):
                    self.assertAlmostEqual(ca, cb, delta=0.0001)
                for ia, ib in zip(v2["mouth_rim_ids"], v8["mouth_rim_ids"]):
                    for ca, cb in zip(v2["verts"][ia], v8["verts"][ib]):
                        self.assertAlmostEqual(ca, cb, delta=1e-9)
                self.assertLess(_max_cheek_turn(v8), 25.0)

                # Side-chin control cage proof: front tip vertex recessed vs v7, while chin-pad projects fuller.
                tip_v7 = min([v for v in v7["verts"] if abs(v[0]) < 1e-6 and -v[1] > 0.070 and 1.545 <= v[2] <= 1.5465], key=lambda v: v[2])
                tip_v8 = min([v for v in v8["verts"] if abs(v[0]) < 1e-6 and -v[1] > 0.070 and 1.545 <= v[2] <= 1.5465], key=lambda v: v[2])
                self.assertLess(-tip_v8[1], -tip_v7[1] - 0.0006)
                pad_v7 = min([v for v in v7["verts"] if abs(v[0]) < 1e-6 and -v[1] > 0.070 and 1.549 <= v[2] <= 1.551], key=lambda v: v[2])
                pad_v8 = min([v for v in v8["verts"] if abs(v[0]) < 1e-6 and -v[1] > 0.070 and 1.549 <= v[2] <= 1.551], key=lambda v: v[2])
                self.assertGreater(-pad_v8[1], -pad_v7[1] + 0.0003)

                mb = evaluate_mesh(base["verts"], base["faces"], style, front_count=base["front_count"], underside_count=base["underside_count"], side_count=base["side_count"])
                mv8 = evaluate_mesh(v8["verts"], v8["faces"], style, front_count=v8["front_count"], underside_count=v8["underside_count"], side_count=v8["side_count"])
                self.assertTrue(compare_metrics(mb, mv8)["valid_manifold_and_normals"])
                self.assertEqual(mv8["topology"]["loose_vertices"], 0)
                self.assertEqual(mv8["topology"]["non_manifold_edges"], 0)
                self.assertEqual(mv8["topology"]["high_valence_poles_ge6"], 0)
                self.assertEqual(mv8["topology"]["triangle_count"], 1)
                self.assertEqual(mv8["topology"]["ngon_count"], 0)


if __name__ == "__main__":
    unittest.main()
