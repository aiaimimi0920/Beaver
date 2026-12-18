"""CPU tests for eye-shape adaptive and explicit upper-dominant eyelid blink share."""

import itertools
import json
import sys
import tempfile
import unittest
from pathlib import Path

from blink_runtime import adaptive_blink_lower_share, blink_lower_share, closure_delta
from bundle import RECIPE, REQUIRED, build_request
from contour_warp import lower_shape, upper_shape
from parameters import adapt_style, validate


class BlinkLowerShareTests(unittest.TestCase):
    def setUp(self):
        self.head = Path(__file__).resolve().parent.parent
        self.style = json.loads((RECIPE / "face_style.json").read_text())

    def test_default_is_legacy_identity_and_bounds_fail_closed(self):
        self.assertEqual(adapt_style(self.style, {"blink_lower_share": 0}), self.style)
        self.assertIsNone(blink_lower_share(self.style["calibration"]))
        for invalid in (-1.01, -0.5, -0.01, 0.05, 0.119, 0.451, float("nan"), True):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate({"blink_lower_share": invalid})
        for valid in (-1, 0, 0.12, 0.20, 0.28, 0.45):
            self.assertEqual(
                validate({"blink_lower_share": valid})["blink_lower_share"],
                float(valid),
            )

    def test_adaptive_mode_scales_monotonically_with_eye_aspect_ratio(self):
        cat = json.loads((self.head / "face_components/catalog.json").read_text())
        shares = {}
        for slot, eid in cat["eyes"].items():
            if eid == "baseline-795":
                ep = json.loads(
                    (
                        self.head / "facial_surface/emerald-baseline-795-eyes.json"
                    ).read_text()
                )
            else:
                ep = json.loads(
                    (self.head / "eye_presets" / f"{eid}.json").read_text()
                )["eye_parameters"]
            c = adapt_style(self.style, {**ep, "blink_lower_share": -1})["calibration"]
            self.assertEqual(c["blink_lower_share"], 0.0)
            share = blink_lower_share(c)
            self.assertAlmostEqual(share, adaptive_blink_lower_share(c))
            self.assertGreaterEqual(share, 0.14)
            self.assertLessEqual(share, 0.28)
            shares[slot] = share
        # Narrow slender eyes lift the lower lid less than tall round-open eyes.
        self.assertLess(shares["slender"], shares["upturned"])
        self.assertLess(shares["upturned"], shares["almond"])
        self.assertLess(shares["almond"], shares["downturned"])
        self.assertLess(shares["downturned"], shares["round-open"])

    def test_seam_hits_target_share_at_center_and_is_tangent_to_corners(self):
        ep = json.loads(
            (self.head / "eye_presets/almond-taper-experiment-803.json").read_text()
        )["eye_parameters"]
        for req_share in (-1.0, 0.15, 0.25, 0.40):
            c = adapt_style(self.style, {**ep, "blink_lower_share": req_share})[
                "calibration"
            ]
            expected_share = (
                adaptive_blink_lower_share(c) if req_share < 0 else req_share
            )
            h = c["height_m"]
            # Center t=0: exact lower/upper split using warped aperture endpoints
            x0 = h * c["eye_center_x"]
            center0 = c["origin_y_m"] + h * c["eye_corner_y"]
            up0 = center0 + h * c["eye_upper_arch"] * upper_shape(0.0, c)
            lo0 = center0 - h * c["eye_lower_arch"] * lower_shape(0.0, c)
            du = closure_delta(x0, up0, "upper", c)
            dl = closure_delta(x0, lo0, "lower", c)
            self.assertAlmostEqual(up0 + du, lo0 + dl)
            self.assertAlmostEqual(dl / (up0 - lo0), expected_share, places=6)
            self.assertAlmostEqual(-du / (up0 - lo0), 1.0 - expected_share, places=6)
            # Across full aperture and corner-settle falloff: skin closure remains
            # strictly monotonic and continuous across |t| = 1.0, reaching zero outside reach.
            for t in (-1.5, -1.0, -0.95, -0.7, -0.3, 0.0, 0.3, 0.7, 0.95, 1.0, 1.5):
                x = h * (c["eye_center_x"] + c["eye_half_width"] * t)
                clamped = max(-1.0, min(1.0, t))
                center = c["origin_y_m"] + h * (
                    c["eye_corner_y"] + c["eye_corner_slope"] * clamped
                )
                ys = [center - 0.03 + 0.06 * i / 80 for i in range(81)]
                for w in (0.0, 0.5, 1.0):
                    posed = [y + w * closure_delta(x, y, "skin", c) for y in ys]
                    self.assertTrue(all(a < b for a, b in itertools.pairwise(posed)))
            # Continuity across |t| = 1.0 and zero displacement past horizontal reach
            for sign in (-1.0, 1.0):
                x_in = h * (c["eye_center_x"] + c["eye_half_width"] * sign * 0.9999)
                x_out = h * (c["eye_center_x"] + c["eye_half_width"] * sign * 1.0001)
                ce = c["origin_y_m"] + h * (
                    c["eye_corner_y"] + c["eye_corner_slope"] * sign
                )
                for kind in ("upper", "lower", "skin", "upper_ink"):
                    self.assertAlmostEqual(
                        closure_delta(x_in, ce, kind, c),
                        closure_delta(x_out, ce, kind, c),
                        places=4,
                    )
                x_far = h * (c["eye_center_x"] + c["eye_half_width"] * sign * 1.85)
                for kind in ("upper", "lower", "skin", "upper_ink"):
                    self.assertEqual(closure_delta(x_far, ce, kind, c), 0.0)
            # Inner reach never touches sagittal midline (x -> 0)
            self.assertEqual(closure_delta(1e-4, center0, "skin", c), 0.0)

    def test_tilted_corners_anchor_closed_seam_to_corner_line(self):
        ep = json.loads(
            (self.head / "eye_presets/clean-downturned-810.json").read_text()
        )["eye_parameters"]
        c = adapt_style(self.style, {**ep, "blink_lower_share": -1})["calibration"]
        h = c["height_m"]
        # At symmetric +/-t, seam slope follows eye_corner_slope (negative = outer corner lower)
        t = 0.6
        x_in = h * (c["eye_center_x"] - c["eye_half_width"] * t)
        x_out = h * (c["eye_center_x"] + c["eye_half_width"] * t)
        c_in = c["origin_y_m"] + h * (c["eye_corner_y"] - c["eye_corner_slope"] * t)
        c_out = c["origin_y_m"] + h * (c["eye_corner_y"] + c["eye_corner_slope"] * t)
        s_in = c_in + closure_delta(x_in, c_in, "upper_ink", c)
        s_out = c_out + closure_delta(x_out, c_out, "upper_ink", c)
        self.assertAlmostEqual(s_out - s_in, c_out - c_in, places=10)
        self.assertLess(s_out, s_in)

    def test_rounded_upper_and_all_catalog_eyes_keep_smooth_bounded_sag(self):
        ep = json.loads(
            (self.head / "eye_presets/rounded-arch-shallow-805.json").read_text()
        )["eye_parameters"]
        for req_share in (-1.0, 0.12, 0.25, 0.35):
            c = adapt_style(self.style, {**ep, "blink_lower_share": req_share})[
                "calibration"
            ]
            h = c["height_m"]
            for i in range(-98, 99, 2):
                t = i / 100.0
                x = h * (c["eye_center_x"] + c["eye_half_width"] * t)
                center = c["origin_y_m"] + h * (
                    c["eye_corner_y"] + c["eye_corner_slope"] * t
                )
                up = center + h * c["eye_upper_arch"] * (
                    upper_shape(t, c)
                    if (
                        c.get("eye_upper_asymmetry", 0)
                        or c.get("eye_upper_angularity", 0)
                    )
                    else max(0, 1 - abs(t) ** c["eye_horizontal_power"])
                    ** c["eye_upper_power"]
                )
                lo = center - h * c["eye_lower_arch"] * (
                    lower_shape(t, c)
                    if c.get("eye_lower_shoulder", 0)
                    else max(0, 1 - abs(t) ** c["eye_lower_horizontal_power"])
                    ** c["eye_lower_power"]
                )
                seam = up + closure_delta(x, up, "upper", c)
                self.assertAlmostEqual(seam, lo + closure_delta(x, lo, "lower", c))
                self.assertLess(seam, up)
                if i == 0:
                    self.assertGreater(seam, lo)
            # Near corners (t = ±0.96), seam keeps the calibrated downward bias
            # below center so shallow lower-lid corner triangles do not invert.
            for t in (-0.96, 0.96):
                x = h * (c["eye_center_x"] + c["eye_half_width"] * t)
                center = c["origin_y_m"] + h * (
                    c["eye_corner_y"] + c["eye_corner_slope"] * t
                )
                seam = center + closure_delta(x, center, "upper_ink", c)
                self.assertLess(seam, center)
        # Across every catalog eye shape in adaptive mode, corner-relative closed sag
        # stays within a gentle anime arc (<= 4.5 mm), avoiding deep U-bowls.
        cat = json.loads((self.head / "face_components/catalog.json").read_text())
        for eid in cat["eyes"].values():
            eye_p = (
                json.loads(
                    (
                        self.head / "facial_surface/emerald-baseline-795-eyes.json"
                    ).read_text()
                )
                if eid == "baseline-795"
                else json.loads(
                    (self.head / "eye_presets" / f"{eid}.json").read_text()
                )["eye_parameters"]
            )
            c = adapt_style(self.style, {**eye_p, "blink_lower_share": -1})[
                "calibration"
            ]
            h = c["height_m"]
            x0 = h * c["eye_center_x"]
            x1 = h * (c["eye_center_x"] + c["eye_half_width"])
            c0 = c["origin_y_m"] + h * c["eye_corner_y"]
            c1 = c["origin_y_m"] + h * (c["eye_corner_y"] + c["eye_corner_slope"])
            seam0 = c0 + closure_delta(x0, c0, "upper_ink", c)
            seam1 = c1 + closure_delta(x1, c1, "upper_ink", c)
            rel_sag_mm = ((seam1 - c1) - (seam0 - c0)) * 1000.0
            self.assertGreater(rel_sag_mm, 1.0)
            self.assertLessEqual(rel_sag_mm, 4.5)

    def test_face_components_compose_and_request_preserve_blink_override(self):
        sys.path.insert(0, str(self.head / "face_components"))
        try:
            from compose import resolve

            sel = json.loads(
                (self.head / "face_components/example-selection.json").read_text()
            )
            plain = resolve(sel)
            self.assertNotIn("blink_lower_share", plain["eye_parameters"])
            adaptive = resolve(sel, eye_overrides={"blink_lower_share": -1.0})
            self.assertEqual(adaptive["eye_parameters"]["blink_lower_share"], -1.0)
            with self.assertRaises(ValueError):
                resolve(sel, eye_overrides={"eye_width": 1.05})
        finally:
            sys.path.pop(0)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in REQUIRED:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"fixture")
            req = build_request(
                {
                    "supplemental_lashes": 0,
                    "lid_fold": 0,
                    "lash_contour_follow": 1,
                    "blink_lower_share": -1,
                },
                "assets/aster/general_face_eyes_blink_adapt/",
                root,
                blink=True,
            )
            self.assertIn("adaptive_blink_lower_share", req["code"])
            self.assertIn('"blink_lower_share": 0.0', req["code"])
            self.assertNotIn(
                "from contour_warp import lower_shape, upper_shape", req["code"]
            )


if __name__ == "__main__":
    unittest.main()
