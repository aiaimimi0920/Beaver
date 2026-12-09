"""Unit tests for v9 MCTC-equalized lower-face candidate without altering prior scope."""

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
from topology_v9 import build_rebuilt_face_cage as build_v9_face_cage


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


class LowerFaceV9Tests(unittest.TestCase):
    def test_v9_source_neutrality(self):
        for name in ("topology_v9.py", "blender_compare_v9.py", "test_lower_face_v9.py"):
            src = (HERE / name).read_text(encoding="utf-8").lower()
            for marker in FORBIDDEN_MARKERS:
                self.assertNotIn(marker, src, f"{name} contains forbidden marker")

    def test_default_stays_v3_and_v7_v8_preserved(self):
        self.assertEqual((HERE / "topology.py").read_bytes(), (HERE / "topology_v3.py").read_bytes())
        self.assertNotEqual((HERE / "topology.py").read_bytes(), (HERE / "topology_v9.py").read_bytes())
        self.assertNotEqual((HERE / "topology_v7.py").read_bytes(), (HERE / "topology_v9.py").read_bytes())
        self.assertNotEqual((HERE / "topology_v8.py").read_bytes(), (HERE / "topology_v9.py").read_bytes())

    def test_v9_improves_mctc_balance_preserves_seam_rim_cheek_flow_and_rounded_chin(self):
        for fixture_name in ("retained_baseline", "faye_straight_tapered"):
            with self.subTest(fixture=fixture_name):
                style = load_fixture(fixture_name)
                base, v2, v5, v7, v8, v9 = (
                    build_baseline_cage(style), build_v2_face_cage(style),
                    build_v5_face_cage(style), build_v7_face_cage(style),
                    build_v8_face_cage(style), build_v9_face_cage(style),
                )
                self.assertEqual(len(v9["faces"]), len(v8["faces"]))
                self.assertEqual(len(v9["faces"]), len(v7["faces"]))
                self.assertLess(len(v9["faces"]), len(v5["faces"]))
                base_row6 = [base["verts"][6 * 13 + i] for i in range(13)]
                v8_top = [v8["verts"][i] for i in v8["top_ids"]]
                v9_top = [v9["verts"][i] for i in v9["top_ids"]]
                self.assertEqual(v9_top[:12], base_row6[:12])
                delta_v8 = max(abs(a - b) for a, b in zip(v8_top[12], base_row6[12]))
                delta_v9 = max(abs(a - b) for a, b in zip(v9_top[12], base_row6[12]))
                self.assertLessEqual(delta_v9, 0.0001)
                self.assertLessEqual(delta_v9, delta_v8 + 1e-12)
                for ia, ib in zip(v2["mouth_rim_ids"], v9["mouth_rim_ids"]):
                    for ca, cb in zip(v2["verts"][ia], v9["verts"][ib]):
                        self.assertAlmostEqual(ca, cb, delta=1e-9)
                self.assertLess(_max_cheek_turn(v9), 25.0)

                # Side-chin control cage proof: front tip recessed vs v7, while chin-pad projects fuller.
                tip_v7 = min([v for v in v7["verts"] if abs(v[0]) < 1e-6 and -v[1] > 0.070 and 1.545 <= v[2] <= 1.5465], key=lambda v: v[2])
                tip_v9 = min([v for v in v9["verts"] if abs(v[0]) < 1e-6 and -v[1] > 0.070 and 1.545 <= v[2] <= 1.5465], key=lambda v: v[2])
                self.assertLess(-tip_v9[1], -tip_v7[1] - 0.0006)
                pad_v7 = min([v for v in v7["verts"] if abs(v[0]) < 1e-6 and -v[1] > 0.070 and 1.549 <= v[2] <= 1.551], key=lambda v: v[2])
                pad_v9 = min([v for v in v9["verts"] if abs(v[0]) < 1e-6 and -v[1] > 0.070 and 1.549 <= v[2] <= 1.551], key=lambda v: v[2])
                self.assertGreater(-pad_v9[1], -pad_v7[1] + 0.0001)
                upad_v7 = min([v for v in v7["verts"] if abs(v[0]) < 1e-6 and -v[1] > 0.070 and 1.552 <= v[2] <= 1.554], key=lambda v: v[2])
                upad_v9 = min([v for v in v9["verts"] if abs(v[0]) < 1e-6 and -v[1] > 0.070 and 1.552 <= v[2] <= 1.554], key=lambda v: v[2])
                self.assertGreater(-upad_v9[1], -upad_v7[1] + 0.0004)

                mb = evaluate_mesh(base["verts"], base["faces"], style, front_count=base["front_count"], underside_count=base["underside_count"], side_count=base["side_count"])
                mv9 = evaluate_mesh(v9["verts"], v9["faces"], style, front_count=v9["front_count"], underside_count=v9["underside_count"], side_count=v9["side_count"])
                self.assertTrue(compare_metrics(mb, mv9)["valid_manifold_and_normals"])
                self.assertEqual(mv9["topology"]["loose_vertices"], 0)
                self.assertEqual(mv9["topology"]["non_manifold_edges"], 0)
                self.assertEqual(mv9["topology"]["high_valence_poles_ge6"], 0)
                self.assertEqual(mv9["topology"]["triangle_count"], 1)
                self.assertEqual(mv9["topology"]["ngon_count"], 0)


if __name__ == "__main__":
    unittest.main()
