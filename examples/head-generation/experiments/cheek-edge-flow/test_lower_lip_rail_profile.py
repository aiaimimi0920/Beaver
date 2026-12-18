import json
import os
import unittest
from pathlib import Path

from build_coupled_nasal_request import (
    HOOK,
    INSERT,
    LIP_INSERT,
    LIP_MODULE_NAME,
    MODULE_NAME,
    build_profile_request,
    sha,
)
from lower_lip_rail_profile import (
    _KNOTS_MM,
    _RIM_Z_M,
    _SHIFT_MM,
    lower_lip_profile,
)
from test_build_coupled_nasal_request import sample_stage, stage_arguments


class LowerLipTest(unittest.TestCase):
    def test_anchors_and_symmetric_locality(self):
        self.assertIsNone(lower_lip_profile(0, _RIM_Z_M))
        self.assertIsNone(lower_lip_profile(0, _RIM_Z_M - 0.015))
        self.assertIsNone(lower_lip_profile(0.019, _RIM_Z_M - 0.006))
        for z, y in zip(_KNOTS_MM[1:-1], _SHIFT_MM[1:-1]):
            depth, dx, _ = lower_lip_profile(0, _RIM_Z_M - 0.001 * z)
            self.assertAlmostEqual(depth, 0.001 * y, places=12)
            self.assertEqual(dx, 0)
        for x in [0.003, 0.011, 0.018]:
            a = lower_lip_profile(x, _RIM_Z_M - 0.006)
            b = lower_lip_profile(-x, _RIM_Z_M - 0.006)
            self.assertAlmostEqual(a[0], b[0])
            self.assertAlmostEqual(a[1], -b[1])
            self.assertAlmostEqual(a[2], b[2])

    def test_gradient_and_clamped_endpoints(self):
        h = 1e-8
        x = 0.004
        for mm in [2.0, 3.8, 4.9, 6.2, 8.1, 11.0, 14.0]:
            z = _RIM_Z_M - 0.001 * mm
            _, gx, gz = lower_lip_profile(x, z)
            self.assertAlmostEqual(
                gx,
                (lower_lip_profile(x + h, z)[0] - lower_lip_profile(x - h, z)[0])
                / (2 * h),
                places=7,
            )
            self.assertAlmostEqual(
                gz,
                (lower_lip_profile(x, z + h)[0] - lower_lip_profile(x, z - h)[0])
                / (2 * h),
                places=7,
            )
        for j, direction in [(0, 1), (-1, -1)]:
            z = _RIM_Z_M - 0.001 * (_KNOTS_MM[j] + direction * 1e-6)
            d, xgrad, zgrad = lower_lip_profile(0, z)
            self.assertAlmostEqual(d, 0, places=11)
            self.assertAlmostEqual(xgrad, 0, places=11)
            self.assertAlmostEqual(zgrad, 0, places=6)

    def test_optional_route_rejects_unknown_control(self):
        body = (
            '    if data is not None:\n        flag = report["nose_arc_fairing"]\n'
            + HOOK
            + "=0\n"
        )
        code = sample_stage(body)
        desc = {
            "prefix": "assets/aster/test/",
            "generation_script_sha256": sha(code.encode()),
        }
        with self.assertRaisesRegex(ValueError, "verified bands160"):
            build_profile_request(
                {"code": code, "outputs": []}, desc, "", lower_lip_source=""
            )

    def test_exact_real_replay_adds_stage_only_when_enabled(self):
        value = os.environ.get("BEAVER_NASAL_REVIEW_REQUEST")
        if not value:
            self.skipTest("No locally owned review fixture")
        p = Path(value)
        src = json.loads(p.read_bytes())
        plan = json.loads(p.with_suffix(".source-plan.json").read_bytes())
        nose = Path(__file__).with_name(MODULE_NAME).read_text(encoding="utf-8")
        lip = Path(__file__).with_name(LIP_MODULE_NAME).read_text(encoding="utf-8")
        bare, plain_plan = build_profile_request(src, plan, nose)
        with_lip, new_plan = build_profile_request(
            src, plan, nose, lower_lip_source=lip
        )
        self.assertEqual(stage_arguments(bare["code"]), (HOOK, INSERT + HOOK))
        self.assertNotIn("lower_lip_rail_profile", plain_plan)
        self.assertEqual(
            stage_arguments(with_lip["code"]), (HOOK, INSERT + LIP_INSERT + HOOK)
        )
        self.assertEqual(
            new_plan["lower_lip_rail_profile"]["profile_source_sha256"],
            sha(lip.encode()),
        )
        self.assertEqual(
            new_plan["generation_script_sha256"], sha(with_lip["code"].encode())
        )
        self.assertEqual(
            with_lip["outputs"][-1],
            {
                "path": plan["prefix"] + LIP_MODULE_NAME,
                "expectedSha256": sha(lip.encode()),
            },
        )


if __name__ == "__main__":
    unittest.main()
