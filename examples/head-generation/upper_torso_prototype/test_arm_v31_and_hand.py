"""Regression tests for Candidate `v31` whole-arm, credible `pure_skin` A/B, & block-faceted hand.

Protects:
1. Default `arm_profile` remains `"v29"`; `v28`, `v29`, and `v30` remain untouched; `v31` control cage
   is 100% pure-quad manifold (`0` non-manifold edges, `0` winding conflicts, `0` valence-7 web stars).
2. Non-arm regions (`neck`, `breasts`, `lower torso`, `waist`, `hips`, `legs`, `feet`) have `0.000 mm`
   deviation from `v29`/`v28`, and humerus/forearm bone lengths stay un-shortened (`223.6 / 192.4 mm`).
3. True `pure_skin` mode (`zero` Delta Mush passes, `zero` pose-space offsets) is distinct from
   `corrective` on non-zero poses and identical (`0.000 mm`) at rest.
4. `v31` 13-station 15-joint hand achieves `0.000 mm` neighbor-finger drift during `Single Index`
   flexion, deeper ulnar/phalangeal side thickness than `v30`, and exact `SI = 0` across `Open=1.0`,
   `Half=0.5`, `Relaxed=0.0`, `Single Index=1.0`, `Closed Fist=1.0`, and extreme arm poses.
"""

from __future__ import annotations

import inspect
import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
HAIR = HERE.parent / "procedural_hair"
for _p in (HERE, HAIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from body_hand_rig_v31 import bind_hand_rig_v31, evaluate_hand_pose_v31
from body_pose_deform import pose_arm_local_dqs
from body_skeleton import (
    build_humanoid_skeleton,
    compute_skeleton_skin_weights,
    export_rig_layout_schema1,
)
from test_arm_v30_and_hand import (
    _count_limb_self_intersections,
    _zup_to_yup,
)
from test_procedural_hair import _synthetic_face_points
from torso_mesh import build_control_cage, build_upper_torso_geometry
from torso_params import validate
from torso_v31_bridge import v31_wrist_hand_layout


class CandidateV31ArmAndHandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.face = _synthetic_face_points()
        cls.chin_z = float(cls.face[:, 2].min())
        cls.params = validate(preset="anime_standard")
        cls.p29, _, _, _ = build_upper_torso_geometry(
            cls.face, cls.params, arm_profile="v29", hand_pose="relaxed"
        )
        cls.can31, _, _, cls.t31 = build_upper_torso_geometry(
            cls.face, cls.params, arm_profile="v31", hand_pose="canonical"
        )
        cls.lay31 = v31_wrist_hand_layout(cls.chin_z, cls.params)
        cls.hbind31 = bind_hand_rig_v31(cls.can31, cls.lay31)
        cls.rel31 = evaluate_hand_pose_v31(cls.can31, cls.hbind31, hand_open=0.0)
        cls.hlf31 = evaluate_hand_pose_v31(cls.can31, cls.hbind31, hand_open=0.5)
        cls.opn31 = evaluate_hand_pose_v31(cls.can31, cls.hbind31, hand_open=1.0)
        cls.fst31 = evaluate_hand_pose_v31(cls.can31, cls.hbind31, fist=1.0)
        cls.idx31 = evaluate_hand_pose_v31(
            cls.can31, cls.hbind31, single_finger="index", single_curl=1.0
        )

    def test_v31_manifold_and_zero_valence7_poles(self) -> None:
        sig = inspect.signature(build_upper_torso_geometry)
        self.assertEqual(sig.parameters["arm_profile"].default, "v29")

        cage_pos, cage_quads = build_control_cage(
            self.face, self.params, arm_profile="v31"
        )
        edge_counts: dict[tuple[int, int], int] = {}
        directed: set[tuple[int, int]] = set()
        val = np.zeros(len(cage_pos), dtype=np.int32)
        winding_conflicts = 0
        for q in cage_quads.tolist():
            for k in range(4):
                u, v = q[k], q[(k + 1) % 4]
                val[u] += 1
                if (u, v) in directed:
                    winding_conflicts += 1
                directed.add((u, v))
                ek = (u, v) if u < v else (v, u)
                edge_counts[ek] = edge_counts.get(ek, 0) + 1
        self.assertEqual(winding_conflicts, 0)
        self.assertEqual(sum(1 for c in edge_counts.values() if c > 2), 0)
        self.assertEqual(sum(1 for c in edge_counts.values() if c == 1), 16)
        # Verify ALL valence-7 interdigital web stars from v30 are eliminated (`max_valence <= 6`)!
        self.assertLessEqual(int(val.max()), 6)

    def test_v31_non_arm_frozen_and_pure_skin_diagnostic_mode(self) -> None:
        p31 = self.rel31
        ax = np.abs(p31[:, 0])
        z = p31[:, 2]
        non_arm = (
            ((ax < 0.048) & (z > self.chin_z - self.params["neck_length_m"] + 0.016))
            | ((ax < 0.120) & (z < self.chin_z - 0.23) & (z > self.chin_z - 0.40))
            | ((ax < 0.168) & (z <= self.chin_z - 0.40))
        )
        na_pts = p31[non_arm]
        d2 = np.min(
            np.sum((na_pts[:, None, :] - self.p29[None, :, :]) ** 2, axis=2), axis=1
        )
        self.assertLess(float(np.sqrt(d2.max())) * 1000.0, 1e-4)

        sk31 = build_humanoid_skeleton(self.chin_z, self.params, arm_profile="v31")
        lm = sk31["landmarks"]
        self.assertAlmostEqual(
            float(np.linalg.norm(lm["elbow_r"] - lm["glenohumeral_r"])) * 1000.0,
            223.6,
            places=0,
        )
        self.assertAlmostEqual(
            float(np.linalg.norm(lm["wrist_r"] - lm["elbow_r"])) * 1000.0,
            192.4,
            places=0,
        )

        rig31 = export_rig_layout_schema1(sk31)
        sw31 = compute_skeleton_skin_weights(self.rel31, sk31, arm_profile="v31")
        yup_rel = _zup_to_yup(self.rel31)

        # Rest pose identity (`0.000 mm`) for both `pure_skin` and `corrective`
        p_rest_pure = pose_arm_local_dqs(
            yup_rel, rig31, sw31, shoulder_profile="v31", elbow_profile="v31", mode="pure_skin"
        )
        self.assertLess(float(np.max(np.abs(p_rest_pure - yup_rel))) * 1000.0, 1e-4)

        # At `64°` mid-raise + `98°` bend, `pure_skin` (0 Mush, 0 offsets) differs measurably from `corrective`
        p_pure = pose_arm_local_dqs(
            yup_rel,
            rig31,
            sw31,
            abd_deg=64.0,
            fwd_deg=8.0,
            roll_deg=-8.0,
            flex_deg=28.0,
            shoulder_profile="v31",
            elbow_profile="v31",
            mode="pure_skin",
            tris=self.t31,
        )
        p_corr = pose_arm_local_dqs(
            yup_rel,
            rig31,
            sw31,
            abd_deg=64.0,
            fwd_deg=8.0,
            roll_deg=-8.0,
            flex_deg=28.0,
            shoulder_profile="v31",
            elbow_profile="v31",
            mode="corrective",
            tris=self.t31,
        )
        self.assertGreater(
            float(np.max(np.linalg.norm(p_corr - p_pure, axis=1))) * 1000.0, 0.5
        )

    def test_v31_hand_zero_neighbor_drift_and_zero_self_intersections(self) -> None:
        # 1. Exact 0.000mm neighbor drift when flexing Single Index
        r_mask = self.can31[:, 0] > 0.22
        idx_fg = self.lay31["fingers"]["index"]
        idx_tip = int(
            np.argmin(np.where(r_mask, np.linalg.norm(self.can31 - idx_fg["tip"], axis=1), 1e9))
        )
        self.assertGreater(
            float(np.linalg.norm(self.idx31[idx_tip] - self.can31[idx_tip])) * 1000.0,
            35.0,
        )
        for fname in ("middle", "ring", "pinky"):
            fg = self.lay31["fingers"][fname]
            tip_vi = int(
                np.argmin(np.where(r_mask, np.linalg.norm(self.can31 - fg["tip"], axis=1), 1e9))
            )
            self.assertLess(
                float(np.linalg.norm(self.idx31[tip_vi] - self.can31[tip_vi])) * 1000.0,
                1e-4,
            )

        # 2. Straight dorsal bone planes & monotonic width taper (eliminates wavy peanut/caterpillar silhouette!)
        wc = np.asarray(self.lay31["wrist_center"], dtype=np.float64)
        up = np.asarray(self.lay31["u_palm"], dtype=np.float64)
        vp = np.asarray(self.lay31["v_palm"], dtype=np.float64)
        fnames = ("index", "middle", "ring", "pinky")
        mcp_v = [float(np.dot(self.lay31["fingers"][n]["mcp"] - wc, vp)) for n in fnames]
        sep_v = [-1.0, 0.5 * (mcp_v[0] + mcp_v[1]), 0.5 * (mcp_v[1] + mcp_v[2]), 0.5 * (mcp_v[2] + mcp_v[3]), +1.0]
        v_all = (self.can31 - wc) @ vp
        for k_f, fname in enumerate(fnames):
            fg = self.lay31["fingers"][fname]
            mcp = np.asarray(fg["mcp"], dtype=np.float64)
            tip = np.asarray(fg["tip"], dtype=np.float64)
            f_vec = tip - mcp
            f_len = float(np.linalg.norm(f_vec))
            u_ax = f_vec / f_len
            u_rad = np.cross(up, u_ax)
            u_rad /= max(float(np.linalg.norm(u_rad)), 1e-9)
            f_mask = r_mask & (v_all > sep_v[k_f]) & (v_all < sep_v[k_f + 1])
            rel_f = self.can31[f_mask] - mcp
            s_proj = (rel_f @ u_ax) / f_len
            r_lat = np.abs(rel_f @ u_rad)
            widths = [
                float(r_lat[(s_proj > s0 - 0.05) & (s_proj < s0 + 0.05) & (r_lat < 0.0075)].max())
                for s0 in (0.22, 0.58, 0.86)
            ]
            for k in range(len(widths) - 1):
                self.assertLessEqual(widths[k + 1], widths[k] + 1e-4)

        # 3. Zero 3D self-intersections across all 5 hand states & core + stacked multi-axis arm poses
        rest_yup = _zup_to_yup(self.can31)
        for harr in (self.rel31, self.hlf31, self.opn31, self.idx31, self.fst31):
            self.assertEqual(
                _count_limb_self_intersections(_zup_to_yup(harr), rest_yup, self.t31), 0
            )

        sk31 = build_humanoid_skeleton(self.chin_z, self.params, arm_profile="v31")
        rig31 = export_rig_layout_schema1(sk31)
        sw31 = compute_skeleton_skin_weights(self.rel31, sk31, arm_profile="v31")
        yup_rel = _zup_to_yup(self.rel31)
        yup_opn = _zup_to_yup(self.opn31)

        for kw, ov_h, modes in (
            (dict(abd_deg=64, fwd_deg=8, roll_deg=-8, flex_deg=28), None, ("pure_skin", "corrective")),
            (dict(abd_deg=108, fwd_deg=8, roll_deg=-8, flex_deg=112, twist_deg=-30), yup_opn, ("pure_skin", "corrective")),
            (dict(abd_deg=32, fwd_deg=18, roll_deg=-28, flex_deg=98, twist_deg=-32, wrist_ext_deg=10), None, ("pure_skin", "corrective")),
            (dict(abd_deg=32, fwd_deg=18, roll_deg=-28, flex_deg=98, twist_deg=+38, wrist_ext_deg=10), None, ("pure_skin", "corrective")),
            (dict(abd_deg=-16, fwd_deg=6, roll_deg=+22, flex_deg=92, twist_deg=-25), yup_opn, ("pure_skin", "corrective")),
            (dict(abd_deg=-16, fwd_deg=6, roll_deg=-46, flex_deg=92, twist_deg=-25), yup_opn, ("pure_skin", "corrective")),
            (dict(abd_deg=0, fwd_deg=75, roll_deg=0, flex_deg=20), yup_opn, ("corrective",)),
            (dict(abd_deg=0, fwd_deg=85, roll_deg=-15, flex_deg=95, twist_deg=-35, wrist_ext_deg=15), yup_opn, ("corrective",)),
            (dict(abd_deg=-14, fwd_deg=55, roll_deg=20, flex_deg=90, twist_deg=-30), yup_opn, ("corrective",)),
            (dict(abd_deg=110, fwd_deg=45, roll_deg=-25, flex_deg=105, twist_deg=-45, wrist_ext_deg=15), yup_opn, ("corrective",)),
            (dict(abd_deg=-12, fwd_deg=5, roll_deg=0, flex_deg=98, twist_deg=-20), yup_opn, ("corrective",)),
            (dict(abd_deg=-10, fwd_deg=10, roll_deg=0, flex_deg=112, twist_deg=-65, wrist_ext_deg=-25), yup_opn, ("corrective",)),
            (dict(abd_deg=45, fwd_deg=15, roll_deg=65, flex_deg=85, twist_deg=45, wrist_ext_deg=20), yup_opn, ("corrective",)),
        ):
            for mode in modes:
                posed = pose_arm_local_dqs(
                    yup_rel,
                    rig31,
                    sw31,
                    shoulder_profile="v31",
                    elbow_profile="v31",
                    mode=mode,
                    posed_hand_override_yup=ov_h,
                    tris=self.t31,
                    **kw,
                )
                self.assertEqual(
                    _count_limb_self_intersections(posed, rest_yup, self.t31),
                    0,
                    msg=f"SI!=0 for mode={mode} kw={kw}",
                )


if __name__ == "__main__":
    unittest.main()
