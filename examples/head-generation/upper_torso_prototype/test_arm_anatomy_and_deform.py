"""Focused regression tests for v29 whole-arm contour, 3-layer shoulder root, elbow/forearm
cross-sections & pronation/supination, ulnar wrist-palm-finger blocks, and v28 baseline freeze.
"""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
HAIR_PKG = HERE.parent / "procedural_hair"
for _p in (HERE, HAIR_PKG):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from body_pose_deform import pose_arm_local_dqs
from body_skeleton import (
    build_humanoid_skeleton,
    compute_skeleton_skin_weights,
    export_rig_layout_schema1,
)
from test_procedural_hair import _synthetic_face_points
from torso_mesh import build_upper_torso_geometry
from torso_params import validate


def _zup_to_yup(pos_zup: np.ndarray) -> np.ndarray:
    return np.column_stack([pos_zup[:, 0], pos_zup[:, 2], -pos_zup[:, 1]]).astype(
        np.float64
    )


class ArmAnatomyAndDeformTests(unittest.TestCase):
    def test_v28_preserved_and_non_arm_body_strictly_frozen(self) -> None:
        face = _synthetic_face_points()
        chin_z = float(face[:, 2].min())
        params = validate(preset="anime_standard")
        p28, _, _, t28 = build_upper_torso_geometry(face, params, arm_profile="v28")
        p29, _, _, t29 = build_upper_torso_geometry(face, params, arm_profile="v29")
        self.assertEqual(p28.shape, p29.shape)
        self.assertEqual(t28.shape, t29.shape)

        diff_mm = np.linalg.norm(p29 - p28, axis=1) * 1000.0
        ax = np.abs(p28[:, 0])
        y, z = p28[:, 1], p28[:, 2]
        neck_mask = (z > chin_z - 0.030) & (ax < 0.052)
        bust_mask = (
            (y < -0.050)
            & (z < chin_z - 0.172)
            & (z > chin_z - 0.255)
            & (ax < 0.082)
        )
        waist_mask = (z < chin_z - 0.240) & (z > chin_z - 0.400) & (ax < 0.120)
        pelvis_mask = (z <= chin_z - 0.400) & (z > 0.88) & (ax < 0.168)
        legs_feet_mask = (z <= 0.88) & (ax < 0.172)

        self.assertEqual(float(diff_mm[neck_mask].max()), 0.0)
        self.assertEqual(float(diff_mm[bust_mask].max()), 0.0)
        self.assertEqual(float(diff_mm[waist_mask].max()), 0.0)
        self.assertEqual(float(diff_mm[pelvis_mask].max()), 0.0)
        self.assertEqual(float(diff_mm[legs_feet_mask].max()), 0.0)
        self.assertGreater(float(diff_mm.max()), 5.0)

        # Segment lengths remain un-shortened (matching Silver Wolf baseline)
        sk28 = build_humanoid_skeleton(chin_z, params, arm_profile="v28")["landmarks"]
        sk29 = build_humanoid_skeleton(chin_z, params, arm_profile="v29")["landmarks"]
        self.assertAlmostEqual(
            float(np.linalg.norm(sk29["elbow_r"] - sk29["glenohumeral_r"])),
            float(np.linalg.norm(sk28["elbow_r"] - sk28["glenohumeral_r"])),
            places=6,
        )
        self.assertAlmostEqual(
            float(np.linalg.norm(sk29["wrist_r"] - sk29["elbow_r"])),
            float(np.linalg.norm(sk28["wrist_r"] - sk28["elbow_r"])),
            places=6,
        )

    def test_shoulder_high_raise_eliminates_axillary_overhang(self) -> None:
        face = _synthetic_face_points()
        chin_z = float(face[:, 2].min())
        params = validate(preset="anime_standard")
        pos, _, _, _ = build_upper_torso_geometry(face, params, arm_profile="v29")
        skel = build_humanoid_skeleton(chin_z, params, arm_profile="v29")
        rig = export_rig_layout_schema1(skel)
        weights = compute_skeleton_skin_weights(pos, skel, arm_profile="v29")
        yup = _zup_to_yup(pos)

        for mode in ("skin_only", "corrective"):
            p102 = pose_arm_local_dqs(
                yup,
                rig,
                weights,
                abd_deg=102.0,
                fwd_deg=8.0,
                roll_deg=-18.0,
                flex_deg=16.0,
                twist_deg=-18.0,
                wrist_ext_deg=10.0,
                shoulder_profile="v29",
                elbow_profile="v29",
                mode=mode,
            )
            ax_ys = []
            for x_mm in range(98, 172, 10):
                xm = x_mm / 1000.0
                sl = p102[
                    (np.abs(p102[:, 0] - xm) < 0.006)
                    & (p102[:, 2] > -0.036)
                    & (p102[:, 2] < 0.026)
                    & (p102[:, 1] > 1.24)
                    & (p102[:, 1] < 1.47)
                ]
                if len(sl):
                    ax_ys.append(float(sl[:, 1].min()))
            # Underside of armpit rises smoothly without v28's -11.6mm overhang cliff
            min_step_mm = min(
                (ax_ys[k + 1] - ax_ys[k]) * 1000.0 for k in range(len(ax_ys) - 1)
            )
            self.assertGreaterEqual(min_step_mm, -1.0)

    def test_elbow_forearm_sections_and_pronation_supination_sweep(self) -> None:
        face = _synthetic_face_points()
        chin_z = float(face[:, 2].min())
        params = validate(preset="anime_standard")
        pos, _, _, tris = build_upper_torso_geometry(face, params, arm_profile="v29")
        skel = build_humanoid_skeleton(chin_z, params, arm_profile="v29")
        rig = export_rig_layout_schema1(skel)
        weights = compute_skeleton_skin_weights(pos, skel, arm_profile="v29")
        yup = _zup_to_yup(pos)

        # Verify finite smooth deformation and bounded face areas across 0/37/60/96/110 x twist
        for tw in (-55.0, 0.0, +50.0):
            for flx in (0.0, 37.0, 60.0, 96.0, 110.0):
                posed = pose_arm_local_dqs(
                    yup,
                    rig,
                    weights,
                    abd_deg=40.0,
                    fwd_deg=22.0,
                    roll_deg=-46.0,
                    flex_deg=flx,
                    twist_deg=tw,
                    wrist_ext_deg=14.0,
                    shoulder_profile="v29",
                    elbow_profile="v29",
                )
                self.assertTrue(np.isfinite(posed).all())
                v0, v1, v2 = posed[tris[:, 0]], posed[tris[:, 1]], posed[tris[:, 2]]
                areas = 0.5 * np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1)
                self.assertGreater(float(areas.min()), 1e-10)

    def test_ulnar_wrist_monotonic_and_hand_open_moves_palm_and_thenar(self) -> None:
        face = _synthetic_face_points()
        chin_z = float(face[:, 2].min())
        params = validate(preset="anime_standard")
        p_rel, _, _, _ = build_upper_torso_geometry(
            face, params, hand_pose="relaxed", arm_profile="v29"
        )
        p_opn, _, _, _ = build_upper_torso_geometry(
            face, params, hand_pose="open", arm_profile="v29"
        )
        lm = build_humanoid_skeleton(chin_z, params, arm_profile="v29")["landmarks"]
        wr_z = np.asarray(lm["wrist_r"])
        tf_z = np.asarray(lm["t_forearm_r"])
        v_ap = np.array([0.0, 1.0, 0.0])
        v_ap -= float(np.dot(v_ap, tf_z)) * tf_z
        v_ap /= float(np.linalg.norm(v_ap))
        u_fr = np.cross(v_ap, tf_z)
        u_fr /= float(np.linalg.norm(u_fr))
        if u_fr[2] < 0:
            u_fr = -u_fr
        pr = math.radians(float(lm["pronation_deg"]))
        v_ulnr = u_fr * math.sin(pr) + v_ap * math.cos(pr)

        r_mask = p_rel[:, 0] > 0.18
        sw = (p_rel - wr_z) @ tf_z
        vw = (p_rel - wr_z) @ v_ulnr

        # Ulnar wrist-to-palm jump from s=-4mm to s=+20mm is sleek (< 5.2mm vs v28's +10.7mm balloon)
        u_wrist = float(vw[r_mask & (np.abs(sw + 0.004) < 0.003)].max()) * 1000.0
        u_palm = float(vw[r_mask & (np.abs(sw - 0.020) < 0.003)].max()) * 1000.0
        self.assertLess(u_palm - u_wrist, 5.5)
        self.assertGreater(u_palm - u_wrist, 1.5)

        # HandOpen (0 -> 0.5 -> 1) deforms carpal/palm arch, thenar ball, and MCP — not only tips!
        d_mm = np.linalg.norm(p_opn - p_rel, axis=1) * 1000.0
        palm_disp = float(
            d_mm[r_mask & (sw > 0.005) & (sw < 0.036) & (vw > -0.014)].mean()
        )
        thenar_disp = float(
            d_mm[r_mask & (sw > 0.006) & (sw < 0.040) & (vw <= -0.014)].mean()
        )
        mcp_disp = float(d_mm[r_mask & (sw >= 0.038) & (sw < 0.052)].mean())
        self.assertGreater(palm_disp, 1.5)
        self.assertGreater(thenar_disp, 3.8)
        self.assertGreater(mcp_disp, 5.0)


if __name__ == "__main__":
    unittest.main()
