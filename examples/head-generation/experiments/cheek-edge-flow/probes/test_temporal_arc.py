"""Crossing orientation, protected temple seam and bundled recipe transport."""

import runpy
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lower_relief import relief_routes
from orbital_finish import orbital_controls, orbital_rim
from section_payload import pack_sections
from surface_bands import surface_network
from temporal_arc import temporal_chart


class TemporalChart(unittest.TestCase):
    def setUp(self):
        # Random labels before compaction. Never rely on row-major vertex IDs.
        n = 18 * 8
        rng = np.random.default_rng(79)
        self.index = rng.permutation(n)
        x = rng.permutation(n).reshape(18, 8)
        grid = self.index[x]
        self.table = grid[2:16, :7]
        self.hard = set(grid[:, 0]) | set(grid[:9, 6])
        faces = np.stack(
            (grid[:-1, :-1], grid[:-1, 1:], grid[1:, 1:], grid[1:, :-1]), -1
        )
        # Anchors end a ray but do not cut the arc before it.
        self.paths = np.asarray(
            surface_network(faces.reshape(-1, 4).tolist(), self.hard)[0]
        )
        old = np.r_[x[8:10, 2], x[10:15, 2:4].ravel()]
        self.orbit = {
            "canthus": {"rays": x[5:0:-1, :7], "active": x[5:1:-1, 2:6].ravel()},
            "strip": x[5:0:-1, 1:5].copy(),
            "locked": x[:2, 1:3].ravel(),
            "blink": {
                "upper": [{"active": old[::-1]}, {"active": x[16:, 2:5].ravel()}]
            },
        }

    def trace(self, *, lower=(), step=()):
        return temporal_chart(
            self.orbit,
            self.index,
            relief_routes(self.paths[::-1, ::-1]),
            self.hard,
            lower,
            step,
        )

    def test_four_arcs_seven_rays_and_two_untouched_lash_columns(self):
        grid, table, old = self.trace()
        np.testing.assert_array_equal(table, self.table)
        np.testing.assert_array_equal(grid, self.table[4:11, 2:6])
        self.assertEqual(len(np.intersect1d(grid, old)), 8)
        self.assertFalse(np.isin(grid, table[:, :2]).any())

    def test_reject_ambiguous_bend_protected_or_reused_handles(self):
        for field in ("step", "lower"):
            with self.assertRaisesRegex(ValueError, "temporal ports"):
                self.trace(**{field: [self.table[8, 2]]})
        self.hard.add(self.table[4, 5])
        with self.assertRaisesRegex(ValueError, "temporal ports"):
            self.trace()
        self.hard.remove(self.table[4, 5])
        self.paths = self.paths[self.paths[:, 1] != self.table[8, 4]]
        with self.assertRaisesRegex(ValueError, "Broken"):
            self.trace()

    def test_reversed_seed_cannot_flip_the_chart(self):
        self.orbit["strip"] = self.orbit["strip"][::-1]
        with self.assertRaisesRegex(ValueError, "Reversed"):
            self.trace()


class TemporalTransfer(unittest.TestCase):
    def test_downward_blink_only_and_no_motion_on_stationary_side(self):
        points = np.array([[40, -51, 1660], [43, -50, 1662]], float)
        motion = np.array([[0.01, 0.02, -0.8], [0, 0, 0]])
        change = np.zeros((2, 2, 3))
        change[0] = [0.12, 0.04, -0.03]
        change[1, 0] = [0, 0, 0.1]

        def install():
            return orbital_controls(
                points,
                motion,
                [0, 1],
                change,
                [-1, 1, 1],
                lambda p: p[:, 2] * 0.001,
                upper=True,
            )

        v, corrections, _ = install()
        corrections[:, 2] += v[:, 2] * 0.001
        self.assertLess(corrections[0, 2], 0)
        np.testing.assert_array_equal(corrections[1], np.zeros(3))
        change[1, 0, 2] = 0.15
        motion[0, 2] = -0.10
        with self.assertRaisesRegex(ValueError, "Unstable"):
            install()

    def test_rim_requires_exact_anchor_set_and_a_single_skin_fan(self):
        faces = np.array([[0, 1, 2], [2, 1, 3]])
        saved = np.tile([0.0, 0.0, 1.0], (6, 1))
        skin = np.ones(len(faces), bool)

        def run(anchors):
            return orbital_rim(
                list(map(tuple, saved)),
                saved,
                faces,
                skin,
                [0],
                {1},
                np.asarray,
                lambda target, *_: (target, {}),
                anchors=anchors,
            )

        self.assertEqual(run([1])["fans"], 2)
        for wrong in ([], [2], [1, 2]):
            with self.assertRaisesRegex(ValueError, "protected"):
                run(wrong)
        skin[1] = False
        with self.assertRaisesRegex(ValueError, "protected"):
            run([1])
        skin[1] = True
        saved[4, 0] = 0.002
        with self.assertRaisesRegex(ValueError, "Split"):
            run([1])


class SectionTransport(unittest.TestCase):
    def test_joint_text_preserves_utf8_and_order_even_if_list_is_reversed(self):
        sources = [("a.py", "原样保留 ‘引号’\n"), ("b.py", "v = 'hello'\r\n")]
        original = [value for _, value in sources]
        for joint in (True, False):
            result = pack_sections(f"out = {original!r}", sources[::-1], joint=joint)
            with TemporaryDirectory() as folder:
                script = Path(folder) / "transport.py"
                script.write_text(result, encoding="utf-8")
                self.assertEqual(runpy.run_path(str(script))["out"], original)

    def test_no_mixed_ownership_of_one_literal_or_embedded_delimiter(self):
        for text, name in (("'a' + 'a'", "a"), ("''", "b"), (repr("a\x00b"), "a\x00b")):
            with self.assertRaisesRegex(ValueError, "one shared"):
                pack_sections(text, [("run.py", name)], joint=True)
        with self.assertRaisesRegex(ValueError, "already in use"):
            pack_sections("_authored_sections = 'src'", [("x.py", "src")], joint=True)


if __name__ == "__main__":
    unittest.main()
