"""Exercise corner order and the actual per-vertex distance shown in the viewer."""

import base64
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_ear_views import corner_peaks, rim_ink
from prepare import compared, comparison, digest, raw_ear_faces, wire_mask


class ReviewInputs(unittest.TestCase):
    def setUp(self):
        self.faces = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 6]])
        self.cells = np.array([[0, 1, 2, 3]])

    def test_quad_diagonal_and_lone_triangle_are_not_segments(self):
        for faces in (self.faces, np.roll(self.faces[::-1], 1, axis=1)):
            data = base64.b64decode(wire_mask(faces, self.cells, [2, 6]))
            drawn, marked = [], []
            for flags, (a, b, c) in zip(data, faces, strict=True):
                for i, (v, x, y) in enumerate(((a, c, b), (c, b, a), (b, a, c))):
                    if flags & (1 << i):
                        drawn.append(tuple(sorted((x, y))))
                    if flags & (8 << i):
                        marked.append(v)
            self.assertCountEqual(drawn, [(0, 3), (0, 1), (2, 3), (1, 2)])
            self.assertCountEqual(marked, [2, 2, 6])
        with self.assertRaises(ValueError):
            wire_mask(self.faces, np.vstack([self.cells, self.cells]))

    def test_only_the_uncaged_ear_uses_real_triangles(self):
        codes = base64.b64decode(
            wire_mask(self.faces, self.cells, [5], raw=np.array([False, False, True]))
        )
        self.assertEqual([x & 7 for x in codes[:2]], [3, 5])
        self.assertEqual(codes[2], 7 | 32)
        with self.assertRaisesRegex(ValueError, "selector"):
            wire_mask(self.faces, self.cells, raw=np.array([True]))

    def test_screen_outline_excludes_outer_ink_but_finds_a_local_reversal(self):
        red = np.zeros((110, 933), np.uint8)
        red[:, 320:] = 240
        red[:, 322] = 60
        self.assertEqual(rim_ink(red), 0)
        red[54, 323] = 60
        self.assertEqual(rim_ink(red), 1)
        self.assertEqual(max(corner_peaks(red)), 0)
        red[51, 316:320] = 240
        self.assertGreater(min(corner_peaks(red)), 10)
        red[55] = 0
        with self.assertRaisesRegex(ValueError, "clipped"):
            corner_peaks(red)

    def test_mixed_pose_uses_vectors_not_interpolated_magnitudes(self):
        def sample():
            return [
                None,
                None,
                None,
                self.faces,
                self.cells,
                np.zeros((7, 3)),
                np.zeros((3, 7, 3)),
            ]

        a, b = sample(), sample()
        a[5][2, 0] = 0.1
        a[5][1, 2] = 0.06
        a[6][2, 2, 0] = -0.2
        a[6][1, 1, 1] = 0.08
        changed, peak, field = compared(a, b)
        np.testing.assert_array_equal(changed, [1, 2])
        coeff = np.frombuffer(base64.b64decode(field), "<f4").reshape(-1, 3)
        for i in [0, 25, 50, 80, 100]:
            t = i / 100
            x, y = abs(0.1 - t * 0.2), np.hypot(0.06, 0.08 * t)
            np.testing.assert_allclose(
                coeff @ [1, t, t**2], np.square([x, y, x]), atol=1e-8
            )
            self.assertAlmostEqual(peak[i], max(x, y))
        a[6][0, 5, 0] = 0.1
        with self.assertRaisesRegex(ValueError, "unchanged mouth"):
            compared(a, b)

    def test_both_ear_charts_hide_their_own_diagonals_only(self):
        regions = np.array([48, 48, 1])
        other = np.array([[1, 2, 3], [3, 0, 1], [4, 5, 6]])
        for triangles, diagonal in ((self.faces, {0, 2}), (other, {1, 3})):
            self.assertIsNone(raw_ear_faces(triangles, self.cells, regions))
            codes = base64.b64decode(wire_mask(triangles, self.cells))
            for code, row in zip(codes[:2], triangles[:2], strict=True):
                order = row[[0, 2, 1]]
                for i in range(3):
                    edge = set(np.delete(order, i))
                    self.assertEqual(bool(code & (1 << i)), edge != diagonal)
        np.testing.assert_array_equal(
            raw_ear_faces(other, self.cells[:0], regions), [True, True, False]
        )
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            raw_ear_faces(other, self.cells, np.full(3, 48))

    def test_same_ear_cells_still_use_the_hash_bound_audit(self):
        with TemporaryDirectory() as root:
            old, new = Path(root) / "old", Path(root) / "new"
            old.write_bytes(b"ear")
            new.write_bytes(b"rolled")
            args = (None, None, self.faces, self.cells, np.zeros((7, 3)))
            files = [(new, *args), (old, *args)]
            report = {
                "sha256": [digest(old), digest(new)],
                "ribbon_review": {"focus": "pinna", "support": [1, 2]},
            }
            indices, peaks, field = comparison(files, report)
            np.testing.assert_array_equal(indices, [1, 2])
            self.assertEqual((peaks, field), ([], None))
            with self.assertRaisesRegex(ValueError, "different comparison"):
                comparison(files[::-1], report)

    def test_local_ear_overlays_require_the_prior_and_every_moved_point(self):
        for stage in ("lobe", "caps", "taper"):
            with self.subTest(stage=stage):
                self.check_direct_ear_pair(stage)

    def check_direct_ear_pair(self, stage):
        with TemporaryDirectory() as root:
            a, b = Path(root) / "current", Path(root) / "vault"
            a.write_bytes(b"lobe")
            b.write_bytes(b"vault")
            args = (None, None, self.faces, self.cells)
            files = [(p, *args, np.zeros((7, 3)), np.zeros((3, 7, 3))) for p in (a, b)]
            files[0][5][[2, 4], 1] = 0.15
            report = {
                "sha256": ["original", digest(a)],
                "ribbon_review": {"focus": "pinna", "support": [1, 2, 4]},
                stage: {
                    "sha256": [digest(b), digest(a)],
                    "ribbon_review": {"focus": "pinna", "support": [2, 4]},
                },
            }
            np.testing.assert_array_equal(comparison(files, report)[0], [2, 4])
            report["sha256"][1] = "stale current"
            with self.assertRaisesRegex(ValueError, "different comparison"):
                comparison(files, report)
            report["sha256"][1] = digest(a)
            files[0][6][2, 4, 0] = 0.2
            with self.assertRaises(AssertionError):
                comparison(files, report)
            files[0][6].fill(0)
            report[stage]["ribbon_review"]["support"] = [2]
            with self.assertRaisesRegex(ValueError, "exported positions"):
                comparison(files, report)
            b.write_bytes(b"other vault")
            with self.assertRaisesRegex(ValueError, "different comparison"):
                comparison(files, report)

    def test_cheek_overlay_covers_the_append_and_only_actual_edits(self):
        with TemporaryDirectory() as root:
            new, old = Path(root) / "new", Path(root) / "old"
            new.write_bytes(b"cheek")
            old.write_bytes(b"taper")
            args = (None, None, self.faces, self.cells)
            a = (new, *args, np.zeros((15, 3)), np.zeros((3, 15, 3)))
            b = (old, *args, np.zeros((7, 3)), np.zeros((3, 7, 3)))
            a[5][4, 0] = 0.1
            expected = [4, *range(7, 15)]
            report = {
                "sha256": [digest(old), digest(new)],
                "projection": {},
                "ribbon_review": {"focus": "pinna", "support": expected},
            }
            np.testing.assert_array_equal(comparison([a, b], report)[0], expected)
            a[6][0, 7, 2] = 0.02
            with self.assertRaisesRegex(ValueError, "static cheek"):
                comparison([a, b], report)
            a[6].fill(0)
            report["ribbon_review"]["support"] = expected[:-1]
            with self.assertRaises(AssertionError):
                comparison([a, b], report)

    def test_remesh_shows_audited_support_not_recycled_slot_distances(self):
        with TemporaryDirectory() as root:
            current, prior = Path(root) / "new", Path(root) / "old"
            current.write_bytes(b"latest")
            prior.write_bytes(b"parent")
            a = (current, None, None, self.faces, self.cells, np.zeros((7, 3)))
            b = (prior, None, None, self.faces[:2], self.cells, np.zeros((4, 3)))
            audit = {
                "sha256": [digest(prior), digest(current)],
                "ribbon_review": {"support": [1, 5, 6]},
            }
            ids, peaks, field = comparison([a, b], audit)
            np.testing.assert_array_equal(ids, [1, 5, 6])
            self.assertEqual(peaks, [])
            self.assertIsNone(field)
            for bad in ([2, 2], [1, 7], [3, 1], [-1], [1.5], []):
                audit["ribbon_review"]["support"] = bad
                with self.assertRaisesRegex(ValueError, "support"):
                    comparison([a, b], audit)
            with self.assertRaisesRegex(ValueError, "different comparison"):
                comparison([b, a], audit)
