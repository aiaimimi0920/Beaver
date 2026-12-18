"""Crossings, key quantization and paired outline controls for the lower bands."""

import sys
import unittest
from pathlib import Path

import numpy as np
from verify_jaw_outline import compare, inspect_band

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chin_entry import entry_lattice
from lower_relief import relief_axis, relief_routes, relief_shape
from surface_bands import surface_network


class LowerChart(unittest.TestCase):
    def setUp(self):
        order = np.random.default_rng(42).permutation(8 * 13).reshape(8, 13)
        self.rows = order[2:5, 1:12]
        self.hard = set(self.rows[:, -1])
        self.cells = np.stack(
            (order[:-1, :-1], order[:-1, 1:], order[1:, 1:], order[1:, :-1]), -1
        ).reshape(-1, 4)
        self.paths = np.array(surface_network(self.cells.tolist(), self.hard)[0])
        self.axis = order[3:7, 8:11].T
        self.entry = order[1:5, 2:7]
        self.sleeve = {
            "rails": self.rows,
            "rim": self.entry[:, 1],
            "inside": self.entry[:, 2:].ravel(),
        }

    def test_trace_true_crossings_with_reversed_numbering(self):
        follow = relief_routes(self.paths[::-1, ::-1])
        np.testing.assert_array_equal(
            relief_axis(self.rows, follow, self.hard), self.axis
        )
        np.testing.assert_array_equal(
            entry_lattice(self.sleeve, self.cells, follow, self.hard), self.entry
        )

    def test_poles_and_ambiguous_routes_cannot_be_bridged(self):
        a, b, c = self.axis[:, 2]
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            relief_routes(np.vstack([self.paths, [c, b, self.rows[0, 0]]]))
        without = self.paths[(self.paths[:, 1] != b) | ~np.isin(self.paths, a).any(1)]
        with self.assertRaisesRegex(ValueError, "Broken"):
            relief_axis(self.rows, relief_routes(without), self.hard)
        with self.assertRaisesRegex(ValueError, "Protected"):
            relief_axis(
                self.rows, relief_routes(self.paths), self.hard | {self.axis[0, 3]}
            )

    def test_chin_driver_requires_the_actual_perimeter_and_cells(self):
        follow = relief_routes(self.paths)
        with self.assertRaisesRegex(ValueError, "Protected"):
            entry_lattice(
                {**self.sleeve, "rim": self.entry[:, 0]}, self.cells, follow, self.hard
            )
        with self.assertRaisesRegex(ValueError, "Protected"):
            entry_lattice(
                self.sleeve, self.cells, follow, self.hard | {self.entry[1, 2]}
            )
        hole = self.cells[~np.isin(self.cells, self.entry[:2, :2]).all(1)]
        with self.assertRaisesRegex(ValueError, "Missing chin entry cell"):
            entry_lattice(self.sleeve, hole, follow, self.hard)

    def test_correct_half_ulp_without_retargeting_the_key(self):
        base = np.full((2, 3), 1.5, dtype=np.float32)
        unit = np.spacing(base).astype(float)
        step = unit / 2
        trial = base + unit.astype(np.float32)
        self.assertTrue(np.all((trial + step.astype(np.float32)) - trial != 0))
        fit = relief_shape(base.astype(float) * 1000, step * 1000, unit * 1000)
        stored = (fit / 1000).astype(np.float32)
        self.assertTrue(np.all(stored >= trial))
        np.testing.assert_array_equal(stored + step.astype(np.float32), stored)
        # A step at the old exponent cannot always be represented at the new one.
        with self.assertRaisesRegex(ValueError, "speech key"):
            relief_shape(
                np.array([[875.0]]),
                np.array([[np.spacing(np.float32(0.875)) * 1000]]),
                np.array([[300.0]]),
            )


class PairedOutline(unittest.TestCase):
    def test_edt_excludes_both_the_exterior_and_the_deep_face(self):
        off = np.full((164, 164, 3), 50, np.uint8)
        off[:, 72:] = 220
        on = off.copy()
        on[82, [71, 72, 73, 74, 82, 83, 98]] = 15
        hit = inspect_band(on, off, 82, 82)
        self.assertEqual((hit["outer"], hit["pixels"], hit["depth"]), (3, 2, 11))
        self.assertEqual(inspect_band(off, on, 82, 82)["pixels"], 0)

    def test_no_pass_if_stroke_removed_or_only_worst_shot_repaired(self):
        def report(identity, n, outer):
            side = {"pixels": n, "center": [70, 72]}
            return {
                "sha256": identity,
                "frames": 2,
                "samples": {
                    "worst": [side.copy(), side.copy()],
                    "other": [side.copy(), side.copy()],
                },
                "interior_pixels": n * 4,
                "frames_with_inner_ink": 2 if n else 0,
                "outline_pixels": outer,
                "lower_span": {"inside_px": n, "frames": ["other"] if n else []},
            }

        old = report("a", 30, [120, 110])
        compare(old, report("b", 0, [118, 112]))
        with self.assertRaises(AssertionError):
            compare(old, report("b", 0, [118, 0]))
        # Both side crops can be clean while one stroke remains under the chin.
        central = report("b", 0, [118, 112])
        central["lower_span"] = {"inside_px": 1, "frames": ["other"]}
        with self.assertRaises(AssertionError):
            compare(old, central)
        for field, value in (("center", [71, 72]), ("pixels", 1)):
            changed = report("b", 0, [118, 112])
            changed["samples"]["other"][0][field] = value
            with self.assertRaises(AssertionError):
                compare(old, changed)


if __name__ == "__main__":
    unittest.main()
