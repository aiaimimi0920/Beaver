"""Exact numeric behavior of the derived-source depth fast paths."""

import ast
import json
import subprocess
import sys
import unittest
from pathlib import Path

from bundle import once
from runtime_field import base_delta, rim_slope_delta
from source_speed import install_reviewed_depth, skip_zero_weight_sections
from study import fit_profile, scope

RECIPE = Path(__file__).resolve().parents[1] / "checkpoints" / "current"


class SourceSpeedTests(unittest.TestCase):
    def test_single_sample_matches_independent_skin_and_support(self):
        from unittest.mock import Mock

        source = (RECIPE / "face.py").read_text()
        c = json.loads((RECIPE / "face_style.json").read_text())["calibration"]
        fit = fit_profile(source, c)
        old = scope(source, c, fit, 0)
        data = {
            "parameters": {
                "axial_smoothing": 0.45,
                "cheek_roundness": 0.06,
                "orbit_shallowing": 0.14,
                "orbit_rim_flattening": 0.11,
            },
            "segments": fit["segments"],
            "transverse": {"axial": [1] * 8, "rounding": [0.1] * 8},
        }
        base = Mock(wraps=old["base_depth"])
        shift = Mock(wraps=base_delta)
        rim = Mock(wraps=old["rim_depth"])
        env = dict(
            old,
            DATA=data,
            REVIEWED_BOUND=1.0,
            inherited_base_depth=base,
            inherited_rim_depth=rim,
            base_delta=shift,
            rim_slope_delta=rim_slope_delta,
        )
        tree = ast.parse(install_reviewed_depth(source, once))
        tree.body = [
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name in {"depth", "base_depth", "rim_depth"}
        ]
        # Only the three generated functions from the in-repo checkpoint.
        exec(compile(tree, "<reviewed skin>", "exec"), env)  # noqa: S102
        independent = scope(source, c, fit, 0)
        independent.update(
            base_depth=env["base_depth"],
            rim_depth=lambda x, y: env["rim_depth"](x, y, False),
        )
        for h in (0.05, 0.22, c["eye_corner_y"], 0.71, 0.96):
            y = c["origin_y_m"] + c["height_m"] * h
            for t in (-1.18, -0.8, 0, 0.84, 1.15):
                x = c["height_m"] * (c["eye_center_x"] + t * c["eye_half_width"])
                for dx in (-0.0002, 0, 0.0002):
                    expected = independent["depth"](x + dx, y)
                    for calc in (base, shift, rim):
                        calc.reset_mock()
                    self.assertEqual(expected, env["depth"](x + dx, y))
                    for calc in (base, shift, rim):
                        calc.assert_called_once()
        env["REVIEWED_BOUND"] = 0.0
        with self.assertRaisesRegex(ValueError, "Actual depth"):
            env["depth"](0, c["origin_y_m"] + c["height_m"] * 0.3)

    def test_depth_and_numerical_normals_exact(self):
        source = (RECIPE / "face.py").read_text()
        c = json.loads((RECIPE / "face_style.json").read_text())["calibration"]
        fit = fit_profile(source, c)
        old = scope(source, c, fit, 0)
        new = scope(skip_zero_weight_sections(source), c, fit, 0)
        for i in range(81):
            y = c["origin_y_m"] + c["height_m"] * (-0.1 + i / 60)
            for j in range(51):
                x = c["height_m"] * (j - 25) / 40
                for dx, dy in ((0, 0), (0.00001, 0), (0, 0.00001)):
                    self.assertEqual(
                        old["base_depth"](x + dx, y + dy),
                        new["base_depth"](x + dx, y + dy),
                    )

    def test_stdlib_profiler_does_not_shadow_curve_helper(self):
        command = "import cProfile,sys; sys.path.insert(0,sys.argv[1]); import study; assert callable(study.evaluate)"
        subprocess.run(
            [sys.executable, "-c", command, str(Path(__file__).resolve().parent)],
            check=True,
        )

    def test_contract_drift_rejected(self):
        with self.assertRaises(ValueError):
            skip_zero_weight_sections("def base_depth(x,y): return 0")


if __name__ == "__main__":
    unittest.main()
