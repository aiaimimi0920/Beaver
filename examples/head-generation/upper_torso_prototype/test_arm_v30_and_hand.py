"""Regression tests for Candidate `v30` whole-arm & anti-noodle 15-joint hand generator.

Verifies:
1. `v28` and `v29` remain untouched; default `arm_profile` stays `"v29"`; non-arm regions of `v30`
   (neck, bust, waist, pelvis, legs, feet) have exact `0.000 mm` deviation from `v28`/`v29`.
2. `v30` pure-quad cage is 100% manifold (zero non-manifold edges, 16 neck-rim boundary edges only).
3. `v30` eliminates `v29`'s distal-humerus thin-neck bottleneck and restores 4-MC palm width.
4. `v30` 15-joint articulated hand supports isolated single-finger flexion, staggered `Open=0/0.5/1`,
   and closed `Fist`, with `0` non-adjacent 3D triangle self-intersections across arm & hand poses.
"""

from __future__ import annotations

import inspect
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

from body_hand_rig_v30 import bind_hand_rig_v30, evaluate_hand_pose_v30
from body_pose_deform import pose_arm_local_dqs
from body_skeleton import (
    build_humanoid_skeleton,
    compute_skeleton_skin_weights,
    export_rig_layout_schema1,
)
from test_procedural_hair import _synthetic_face_points
from torso_mesh import (
    _v30_wrist_hand_layout,
    build_control_cage,
    build_upper_torso_geometry,
)
from torso_params import validate


def _zup_to_yup(pos_zup: np.ndarray) -> np.ndarray:
    return np.column_stack([pos_zup[:, 0], pos_zup[:, 2], -pos_zup[:, 1]]).astype(
        np.float64
    )


def _count_limb_self_intersections(
    pos_yup: np.ndarray, rest_yup: np.ndarray, tris: np.ndarray
) -> int:
    q = np.round(rest_yup * 20000.0).astype(np.int64)
    _, inv = np.unique(q, axis=0, return_inverse=True)
    wtris = inv.astype(np.int32)[tris]

    t0, t1, t2 = pos_yup[tris[:, 0]], pos_yup[tris[:, 1]], pos_yup[tris[:, 2]]
    cen = (t0 + t1 + t2) / 3.0
    in_zone = (
        (cen[:, 0] > 0.062)
        & (cen[:, 1] > 0.85)
        & (cen[:, 1] < 1.95)
        & ~((cen[:, 0] < 0.085) & (cen[:, 1] > 1.50))
    )
    sub = np.where(in_zone)[0]
    st0, st1, st2, sw = t0[sub], t1[sub], t2[sub], wtris[sub]
    bmin = np.minimum(np.minimum(st0, st1), st2)
    bmax = np.maximum(np.maximum(st0, st1), st2)
    cmin = np.floor(bmin / 0.012).astype(np.int32)
    cmax = np.floor(bmax / 0.012).astype(np.int32)
    buckets: dict[tuple[int, int, int], list[int]] = {}
    for li in range(len(sub)):
        for gx in range(cmin[li, 0], cmax[li, 0] + 1):
            for gy in range(cmin[li, 1], cmax[li, 1] + 1):
                for gz in range(cmin[li, 2], cmax[li, 2] + 1):
                    buckets.setdefault((gx, gy, gz), []).append(li)
    cand = {
        ((a, b) if a < b else (b, a))
        for lst in buckets.values()
        if len(lst) >= 2
        for i, a in enumerate(lst)
        for b in lst[i + 1 :]
    }
    if not cand:
        return 0
    pairs = np.array(list(cand), dtype=np.int32)
    pa, pb = pairs[:, 0], pairs[:, 1]
    ov = np.all((bmin[pa] <= bmax[pb]) & (bmin[pb] <= bmax[pa]), axis=1)
    pa, pb = pa[ov], pb[ov]
    if len(pa) == 0:
        return 0
    wa, wb = sw[pa], sw[pb]
    adj = np.zeros(len(pa), dtype=bool)
    for ia in range(3):
        for ib in range(3):
            adj |= wa[:, ia] == wb[:, ib]
    pa, pb = pa[~adj], pb[~adj]
    if len(pa) == 0:
        return 0

    def _pierce(p0, p1, v0, v1, v2):
        d = p1 - p0
        e1, e2 = v1 - v0, v2 - v0
        h = np.cross(d, e2)
        a = np.einsum("ij,ij->i", e1, h)
        valid = np.abs(a) > 1e-11
        inv_a = np.where(valid, 1.0 / np.where(valid, a, 1.0), 0.0)
        s = p0 - v0
        u = inv_a * np.einsum("ij,ij->i", s, h)
        qv = np.cross(s, e1)
        v = inv_a * np.einsum("ij,ij->i", d, qv)
        t = inv_a * np.einsum("ij,ij->i", e2, qv)
        m = 1e-4
        return (
            valid
            & (u > m)
            & (v > m)
            & (u + v < 1.0 - m)
            & (t > m)
            & (t < 1.0 - m)
        )

    va = [st0[pa], st1[pa], st2[pa]]
    vb = [st0[pb], st1[pb], st2[pb]]
    hit = np.zeros(len(pa), dtype=bool)
    for k in range(3):
        hit |= _pierce(va[k], va[(k + 1) % 3], vb[0], vb[1], vb[2])
        hit |= _pierce(vb[k], vb[(k + 1) % 3], va[0], va[1], va[2])
    return int(np.count_nonzero(hit))


class CandidateV30ArmAndHandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.face = _synthetic_face_points()
        cls.chin_z = float(cls.face[:, 2].min())
        cls.params = validate(preset="anime_standard")
        cls.p29, _, _, cls.t29 = build_upper_torso_geometry(
            cls.face, cls.params, arm_profile="v29"
        )
        cls.can30, _, _, cls.t30 = build_upper_torso_geometry(
            cls.face, cls.params, arm_profile="v30", hand_pose="canonical"
        )
        cls.lay30 = _v30_wrist_hand_layout(cls.chin_z, cls.params)
        cls.hbind30 = bind_hand_rig_v30(cls.can30, cls.lay30)
        cls.rel30 = evaluate_hand_pose_v30(cls.can30, cls.hbind30, hand_open=0.0)
        cls.hlf30 = evaluate_hand_pose_v30(cls.can30, cls.hbind30, hand_open=0.5)
        cls.opn30 = evaluate_hand_pose_v30(cls.can30, cls.hbind30, hand_open=1.0)
        cls.fst30 = evaluate_hand_pose_v30(cls.can30, cls.hbind30, fist=1.0)
        cls.idx30 = evaluate_hand_pose_v30(
            cls.can30, cls.hbind30, single_finger="index", single_curl=1.0
        )

    def test_default_stays_v29_and_v30_cage_is_pure_quad_manifold(self) -> None:
        sig = inspect.signature(build_upper_torso_geometry)
        self.assertEqual(sig.parameters["arm_profile"].default, "v29")

        cage_pos, cage_quads = build_control_cage(
            self.face, self.params, arm_profile="v30"
        )
        self.assertEqual(cage_quads.shape[1], 4)
        edge_counts: dict[tuple[int, int], int] = {}
        directed_edges: set[tuple[int, int]] = set()
        winding_conflicts = 0
        for q in cage_quads.tolist():
            for k in range(4):
                u, v = q[k], q[(k + 1) % 4]
                if (u, v) in directed_edges:
                    winding_conflicts += 1
                directed_edges.add((u, v))
                key = (u, v) if u < v else (v, u)
                edge_counts[key] = edge_counts.get(key, 0) + 1
        non_manifold = sum(1 for c in edge_counts.values() if c > 2)
        boundary = sum(1 for c in edge_counts.values() if c == 1)
        self.assertEqual(winding_conflicts, 0)
        self.assertEqual(non_manifold, 0)
        self.assertEqual(boundary, 16)
        self.assertGreater(len(cage_pos), 1850)

    def test_v30_non_arm_regions_strictly_frozen_and_elbow_palm_widths_restored(
        self,
    ) -> None:
        p30 = self.rel30
        ax = np.abs(p30[:, 0])
        z = p30[:, 2]
        non_arm = (
            ((ax < 0.048) & (z > self.chin_z - self.params["neck_length_m"] + 0.016))
            | ((ax < 0.120) & (z < self.chin_z - 0.23) & (z > self.chin_z - 0.40))
            | ((ax < 0.168) & (z <= self.chin_z - 0.40))
        )
        na_pts = p30[non_arm]
        d2 = np.min(
            np.sum((na_pts[:, None, :] - self.p29[None, :, :]) ** 2, axis=2), axis=1
        )
        self.assertLess(float(np.sqrt(d2.max())) * 1000.0, 1e-4)

        # Distal humerus minor diameter at -22mm is >= 46.5mm (eliminating v29's 42.6mm thin neck!)
        sk30 = build_humanoid_skeleton(self.chin_z, self.params, arm_profile="v30")
        lm = sk30["landmarks"]
        elb = np.asarray(lm["elbow_r"])
        th = np.asarray(lm["t_humerus_r"])
        tf = np.asarray(lm["t_forearm_r"])
        wri = np.asarray(lm["wrist_r"])
        r_pts = self.opn30[self.opn30[:, 0] > 0.16]
        s_h22 = (r_pts - elb) @ th
        sl22 = r_pts[np.abs(s_h22 + 0.022) < 0.004] - (elb - th * 0.022)
        sl22 -= np.outer(sl22 @ th, th)
        _, ev = np.linalg.eigh(np.cov(sl22.T))
        mnr22_mm = float((sl22 @ ev[:, 1]).max() - (sl22 @ ev[:, 1]).min()) * 1000.0
        self.assertGreater(mnr22_mm, 46.5)

        # 4-MC palm width is restored to >= 48.0mm (vs v29's narrow 45.5mm)
        vp = self.lay30["v_palm"]
        tp = self.lay30["t_palm"]
        up = self.lay30["u_palm"]
        rw = r_pts - wri
        sw_c, uw_c, vw_c = rw @ tp, rw @ up, rw @ vp
        m_kn = (sw_c > 0.038) & (sw_c < 0.046) & (vw_c > -0.024) & (uw_c > -0.014)
        w_4mc_mm = float(vw_c[m_kn].max() - vw_c[m_kn].min()) * 1000.0
        self.assertGreater(w_4mc_mm, 48.0)
        self.assertLess(w_4mc_mm, 54.0)
        # Segment lengths remain un-shortened
        self.assertAlmostEqual(float(np.linalg.norm(wri - elb)) * 1000.0, 192.4, places=0)

    def test_articulated_hand_single_finger_open_fist_and_zero_self_intersections(
        self,
    ) -> None:
        # 1. Single-finger isolation: bending Index moves Index tip > 35mm while Ring & Pinky stay fixed
        idx_fg = self.lay30["fingers"]["index"]
        pnk_fg = self.lay30["fingers"]["pinky"]
        r_mask = self.can30[:, 0] > 0.20
        d_idx = np.linalg.norm(self.can30 - idx_fg["tip"], axis=1)
        d_pnk = np.linalg.norm(self.can30 - pnk_fg["tip"], axis=1)
        idx_tip_vi = int(np.argmin(np.where(r_mask, d_idx, 1e9)))
        pnk_tip_vi = int(np.argmin(np.where(r_mask, d_pnk, 1e9)))
        self.assertGreater(
            float(np.linalg.norm(self.idx30[idx_tip_vi] - self.can30[idx_tip_vi])) * 1000.0,
            35.0,
        )
        self.assertLess(
            float(np.linalg.norm(self.idx30[pnk_tip_vi] - self.can30[pnk_tip_vi])) * 1000.0,
            0.2,
        )

        # 2. Zero 3D self-intersections across Open 0/0.5/1, Single-Finger, Fist, and Arm Poses!
        rest_yup = _zup_to_yup(self.can30)
        for harr in (self.rel30, self.hlf30, self.opn30, self.idx30, self.fst30):
            self.assertEqual(
                _count_limb_self_intersections(_zup_to_yup(harr), rest_yup, self.t30), 0
            )

        sk30 = build_humanoid_skeleton(self.chin_z, self.params, arm_profile="v30")
        rig30 = export_rig_layout_schema1(sk30)
        sw30 = compute_skeleton_skin_weights(self.rel30, sk30, arm_profile="v30")
        yup_rel = _zup_to_yup(self.rel30)
        yup_opn = _zup_to_yup(self.opn30)
        # Guard against medial-epicondyle freeze-mask snapping creating <1mm sliver edges
        e01 = np.linalg.norm(rest_yup[self.t30[:, 0]] - rest_yup[self.t30[:, 1]], axis=1)
        elb_mask = (rest_yup[self.t30[:, 0], 0] > 0.165) & (rest_yup[self.t30[:, 0], 1] > 1.15) & (rest_yup[self.t30[:, 0], 1] < 1.26)
        self.assertGreater(float(e01[elb_mask].min()) * 1000.0, 1.2)

        for kw, ov_h, tr_arg in (
            (dict(abd_deg=28, fwd_deg=14, roll_deg=-24, flex_deg=37, twist_deg=-28), None, self.t30),
            (dict(abd_deg=40, fwd_deg=22, roll_deg=-46, flex_deg=96, twist_deg=-38, wrist_ext_deg=14), yup_opn, self.t30),
            (dict(abd_deg=40, fwd_deg=22, roll_deg=-46, flex_deg=104, twist_deg=-55, wrist_ext_deg=14), yup_opn, None),
            (dict(abd_deg=102, fwd_deg=0, roll_deg=0, flex_deg=0), None, self.t30),
            (dict(abd_deg=108, fwd_deg=8, roll_deg=-8, flex_deg=112, twist_deg=-30), yup_opn, self.t30),
            (dict(abd_deg=-16, fwd_deg=6, roll_deg=22, flex_deg=92, twist_deg=-25), yup_opn, self.t30),
            (dict(abd_deg=-16, fwd_deg=6, roll_deg=-46, flex_deg=92, twist_deg=-25), yup_opn, self.t30),
        ):
            for mode in ("skin_only", "corrective"):
                posed = pose_arm_local_dqs(
                    yup_rel,
                    rig30,
                    sw30,
                    shoulder_profile="v30",
                    elbow_profile="v30",
                    mode=mode,
                    posed_hand_override_yup=ov_h,
                    tris=tr_arg,
                    **kw,
                )
                self.assertEqual(
                    _count_limb_self_intersections(posed, rest_yup, self.t30), 0
                )


if __name__ == "__main__":
    unittest.main()
