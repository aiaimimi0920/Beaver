"""Staggered strip topology, append-only recovery and lossless stage transport."""

import json
import sys
import unittest
from collections import Counter
from functools import partial
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[2])]

from brow_audit import appended_brows
from brow_chart import brow_chart, brow_handles
from crown_chart import crown_grid
from disk_audit import boundary
from section_payload import pack_face_stages
from source_layout.package import literal_writes, modular_plan
from source_layout.test_package import PARAM, PIPE, PREFIX
from source_layout.transport_sources import validate_native_frame
from test_sparse_crown import chart


def fixture(side):
    original = chart()
    rails, cells, tips = crown_grid(original)
    # Two support rows and one untouched lower rim. Shuffle their vertex
    # numbers so an implementation assuming sequential grid slots fails.
    ids = np.random.default_rng(108).permutation(3 * 23).reshape(3, 23) + 250
    rows = np.vstack([ids, original.base])
    a, b = rows[:-1], rows[1:]
    grid = np.stack((a[:, :-1], a[:, 1:], b[:, 1:], b[:, :-1]), -1)
    cells = np.vstack([cells, grid.reshape(-1, 4)])
    faces = np.vstack([cells[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3), tips])
    order = np.random.default_rng(109).permutation(len(faces))
    plan = {
        "side": side,
        "tips": tips.tolist(),
        "rim": original.rim.tolist(),
        "rails": rails.tolist(),
    }
    return plan, cells, faces[order, ::side], rows


class BrowFlow(unittest.TestCase):
    def test_four_distinct_landings_preserve_oriented_exterior_and_open_roof(self):
        for side in (-1, 1):
            panel, cells, faces, rows = fixture(side)
            d = brow_chart(panel, cells, faces, 375)
            self.assertEqual(len(d.active), len(brow_handles()))
            np.testing.assert_array_equal(
                d.active[-13:], np.r_[rows[-2, 1:9], rows[-3, 1:6]]
            )
            np.testing.assert_array_equal(d.added, np.arange(375, 387))
            self.assertEqual(list(map(len, d.rows)), [18, 16, 14, 12, 10, 10])
            self.assertEqual(
                boundary(d.before), boundary(np.vstack([faces[d.fixed], d.cuts]))
            )
            targets = np.vstack([np.delete(faces, d.drop, axis=0), d.cuts])
            self.assertEqual(boundary(faces), boundary(targets))
            roof = {frozenset(t) for t in panel["tips"][8:]}
            full = np.vstack((np.delete(cells, d.removed, axis=0), d.grid))
            degree = Counter(full.ravel())
            for j, q in enumerate(d.grid[-4:]):
                self.assertEqual([degree[i] for i in q], [4, 3, 4, 5])
                self.assertIn(q[1], d.rows[j])
                self.assertIn(q[3], d.rows[j + 1])
            # A former tip may now be one half of a real quad. Prove the
            # remaining unpaired set, not the disappearance of a vertex triple.
            owned = np.zeros(len(targets), dtype=int)
            for q in full:
                used = np.isin(targets, q).all(1)
                owned += used
                both = targets[used]
                self.assertEqual(len(both), 2)
                self.assertEqual(set(both.flat), set(q))
            self.assertEqual(owned.max(), 1)
            self.assertEqual(set(map(frozenset, targets[owned == 0])), roof)

    def test_reject_partial_prior_disk_or_ambiguous_support(self):
        panel, cells, faces, rows = fixture(1)
        tip = panel["tips"][1]
        with self.assertRaisesRegex(ValueError, "footprint"):
            brow_chart(panel, cells, faces[~np.isin(faces, tip).all(1)], 330)
        support = cells[np.isin(cells, rows[-1, :2]).sum(1) == 2]
        with self.assertRaisesRegex(ValueError, "support"):
            brow_chart(panel, np.vstack((cells, support[-1])), faces, 330)

    def test_recovery_rejects_a_moving_or_renumbered_suffix(self):
        plans = []
        for k, side in enumerate((-1, 1)):
            data = brow_chart(*fixture(side)[:3], 350 + 12 * k)
            # Put the two old banks in independent ranges.
            ids = [int(i) + 350 * k if i < 350 else int(i) + 350 for i in data.active]
            plans.append(
                {
                    "side": side,
                    "active": ids,
                    "appended": (data.added + 350).tolist(),
                    "cells": data.grid.tolist(),
                }
            )
        crown = {"brow_flow": {"panels": plans}, "hard": []}
        proof = {
            "chin_shoulder": {},
            "brow_flow": {
                "appended": list(range(700, 724)),
                "active": sorted(i for p in plans for i in p["active"]),
            },
        }
        motion = np.zeros((3, 724, 3))

        def recover():
            return appended_brows(
                crown, proof, 724, motion, np.vstack([r["cells"] for r in plans])
            )

        self.assertEqual(recover(), 700)
        motion[2, -1, 1] = 1.0e-6
        with self.assertRaises(AssertionError):
            recover()
        motion[2, -1, 1] = 0
        plans[0]["appended"].reverse()
        with self.assertRaises(AssertionError):
            recover()


class StageTransport(unittest.TestCase):
    def test_stage_bytes_order_and_kept_sources_match_default_transport(self):
        for runtime in (False, True):
            with self.subTest(runtime=runtime):
                self.check_transport(partial(pack_face_stages, runtime=runtime))

    def check_transport(self, transport):
        pipe = PIPE.replace("x=[]", "mark='眉额'\nx=[]").replace(
            'x.append("assembly")', 'x.append("assembly")\n    mark+="汇流"'
        )
        sources = {
            "pipeline.py": pipe,
            "semantic_parameters.py": PARAM,
            "input-manifest.json": "{}",
        }
        writes = "".join(
            f"Path(beaver_output({PREFIX + name!r})).write_text({source!r})\n"
            for name, source in sources.items()
        )
        request = {"code": pipe + writes + "report={}\n", "outputs": []}
        ordinary = modular_plan(request, PREFIX)
        packed = modular_plan(request, PREFIX, transport_stages=transport)
        a, b = [d["source_packaging"] for d in (ordinary, packed)]
        self.assertNotEqual(
            a["generation_script_sha256"], b["generation_script_sha256"]
        )
        for name in ("helpers", "layout", "generation_outputs"):
            self.assertEqual(a[name], b[name])
        code = packed["generation"]["code"]
        validate_native_frame(packed["generation"])
        self.assertEqual(
            literal_writes(ordinary["generation"]["code"]), literal_writes(code)
        )
        out = {}

        class Destination:
            def __init__(self, path):
                self.path = path

            def write_text(self, value):
                out[self.path] = value

        env = {"beaver_output": str, "Path": Destination, "json": json}
        # Execute only the synthetic literals above, not a workspace payload.
        exec(compile(code, "packed_face_stage", "exec"), env)  # noqa: S102
        self.assertEqual(env["x"], ["assembly", "runtime", "export"])
        self.assertEqual(env["mark"], "眉额汇流")
        self.assertEqual(
            json.loads(out[PREFIX + "generation_report.json"])["source_layout"],
            a["layout"],
        )
        with self.assertRaisesRegex(ValueError, "order"):
            transport(code, [("pipeline_assembly.py", "bad")])

    def test_full_face_requires_runtime_after_assembly(self):
        stages = [("pipeline_geometry.py", "g"), ("pipeline_assembly.py", "a")]
        with self.assertRaisesRegex(ValueError, "order"):
            pack_face_stages("'g' 'a'", stages, runtime=True)


if __name__ == "__main__":
    unittest.main()
