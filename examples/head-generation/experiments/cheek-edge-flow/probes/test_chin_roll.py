"""The rest fit is keyed by oriented stations, never a particular export order."""

import sys
import unittest
from copy import deepcopy
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chin_roll import roll_handles, roll_stations
from chin_roll_audit import verify_roll_record
from lower_relief import relief_routes, relief_shape
from surface_bands import surface_network


def sample(seed):
    rng = np.random.default_rng(seed)
    ids = rng.permutation(240)
    g = ids[:88].reshape(8, 11)
    rows = g[1:7, -2:-6:-1]
    cells = np.stack([g[:-1, :-1], g[:-1, 1:], g[1:, 1:], g[1:, :-1]], -1).reshape(
        -1, 4
    )
    # The outermost rear vertex ends at a five-way port. Add one sector
    # outside the rectangle, not a fictional continuation through the port.
    port = rows[-1, -1]
    (sector,) = cells[cells[:, 1] == port]
    cells = cells[cells[:, 1] != port]
    cells = np.vstack(
        (
            cells,
            [port, sector[2], ids[88], ids[89]],
            [port, ids[89], ids[90], sector[0]],
        )
    )
    rng.shuffle(cells)
    return g, rows, cells, ids[91:119]


class ChinRoll(unittest.TestCase):
    def setUp(self):
        self.g, self.rows, self.cells, rim = sample(881)
        rim[2:6] = self.rows[0]
        self.jaw = {"side": 1, "grid": self.rows[2:].tolist()}
        self.fan = {"side": 1, "rim": rim.tolist()}
        self.hard = set(self.g[:, -1])
        self.paths = surface_network(self.cells, self.hard)[0]

    def stations(self, protected=()):
        return roll_stations(
            self.jaw,
            self.fan,
            self.cells,
            relief_routes(self.paths[::-1]),
            self.hard.union(protected),
        )

    def test_follow_crossings_but_stop_before_branching(self):
        ids = self.stations(self.rows[0, 1:])
        self.assertEqual(len(set(ids)), 20)
        self.assertTrue(set(ids).isdisjoint(self.hard))
        self.assertNotIn(self.rows[1, 3], ids)
        np.testing.assert_array_equal(ids[3:19].reshape(4, 4), self.rows[2:])
        self.assertNotIn(ids[-2], np.asarray(self.paths)[:, 1])

    def test_protected_controls_and_reversed_fan_are_not_alternatives(self):
        with self.assertRaisesRegex(ValueError, "Protected"):
            self.stations([self.rows[1, 1]])
        self.fan["side"] = -1
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.stations()
        self.fan["side"] = 1
        self.fan["rim"][2:6] = self.fan["rim"][2:6][::-1]
        with self.assertRaisesRegex(ValueError, "missed"):
            self.stations()

    def test_missing_continuation_does_not_fall_back_to_nearest_point(self):
        self.paths = [p for p in self.paths if p[1] != self.rows[3, 1]]
        with self.assertRaisesRegex(ValueError, "continuation"):
            self.stations()

    def test_same_valence_does_not_prove_a_real_crossing(self):
        a, b = self.rows[2, :2]
        i, j = [
            np.flatnonzero((self.cells == p).any(1) & ~(self.cells == q).any(1))[0]
            for p, q in ((a, b), (b, a))
        ]
        self.cells[i, self.cells[i] == a] = b
        self.cells[j, self.cells[j] == b] = a
        with self.assertRaisesRegex(ValueError, "Missing chin roll cell"):
            self.stations()

    def test_both_signed_fits_preserve_the_stored_speech_key(self):
        handles = roll_handles()
        self.assertEqual(handles.shape, (20, 3))
        p = np.tile([0.012, -0.058, 1.53], (20, 1)).astype(np.float32)
        # Half-ULP ties move with the base unless the fitting routine
        # preserves the before/after subtraction, not just the input offset.
        step = np.spacing(abs(p)) * np.float32(48.5)
        for side in (-1, 1):
            sign = np.array([side, 1, 1], np.float32)
            before = p * sign
            after = relief_shape(
                before.astype(float) * 1000, step.astype(float) * 1000, handles * sign
            )
            after = (after / 1000).astype(np.float32)
            np.testing.assert_array_equal(
                (before + step) - before, (after + step) - after
            )
            np.testing.assert_allclose(
                (after - before) * 1000, handles * sign, atol=0.00019, rtol=0
            )


class Record(unittest.TestCase):
    def setUp(self):
        self.crown = c = {
            "hard": [],
            "chin_fan": [],
            "chin_shoulder": [],
            "jaw_polish": [],
            "malar_weave": {},
            "chin_roll": [],
        }
        rails, self.paths = [], []
        self.xyz = np.zeros((480, 3))
        self.moves = np.zeros((3, 480, 3))
        for k, side in enumerate((-1, 1)):
            g, rows, cells, rim = sample(42 + k)
            g += 240 * k
            cells += 240 * k
            rim += 240 * k
            rim[2:6] = rows[0]
            c["hard"].extend(g[:, -1])
            self.paths.extend(surface_network(cells, set(c["hard"]))[0])
            c["chin_fan"].append({"side": side, "rim": rim.tolist()})
            c["jaw_polish"].append({"side": side, "grid": rows[2:].tolist()})
            c["chin_shoulder"].append({"side": side, "active": rows[0, 2:].tolist()})
            ids = np.r_[rows[1, :3], rows[2:].ravel(), rows[0, 0]]
            self.xyz[ids, 0] = side * 5
            c["chin_roll"].append(
                {"side": side, "active": ids.tolist(), "max_mm": 0.21}
            )
            rails.append(g[1:4])
        self.rails = np.array(rails)
        self.receipt = {
            "sha256": ["base", "after"],
            "malar_weave": {"parent_sha256": "relay"},
            "chin_roll": {
                "parent_sha256": "weave",
                "max_mm": 0.21,
                "moved": sorted(v for r in c["chin_roll"] for v in r["active"]),
                "triangles": 124,
                "projected_corners": 244,
            },
        }

    def check(self, crown):
        verify_roll_record(
            crown, self.receipt, self.paths, self.rails, self.xyz, self.moves
        )

    def test_receipt_requires_order_not_just_the_right_set(self):
        self.check(self.crown)
        for change in ("swap", "wrong-side", "missing", "locked"):
            c = deepcopy(self.crown)
            panel = c["chin_roll"][1]
            if change == "swap":
                panel["active"][:2] = panel["active"][1::-1]
            elif change == "wrong-side":
                panel["side"] = -1
            elif change == "missing":
                del c["chin_roll"]
            else:
                c["hard"].append(panel["active"][3])
            with self.subTest(change=change), self.assertRaises(AssertionError):
                self.check(c)

    def test_blink_leakage_and_unrelated_parent_are_rejected(self):
        i = self.crown["chin_roll"][0]["active"][2]
        self.moves[1, i, 2] = 0.001
        with self.assertRaises(AssertionError):
            self.check(self.crown)
        self.moves[1, i, 2] = 0
        self.receipt["chin_roll"]["parent_sha256"] = "relay"
        with self.assertRaises(AssertionError):
            self.check(self.crown)


if __name__ == "__main__":
    unittest.main()
