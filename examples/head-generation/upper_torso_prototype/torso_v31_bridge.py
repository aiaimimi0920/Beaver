"""Surface-continuous non-arm freeze & articulated hand bridge for Candidate `v31`.

Eliminates `v30`'s discrete nearest-vertex (`ref_v28[nn]`) quantization bug inside the anterior
axillary fold (`[105..125, 1378..1388] mm`, which crushed `v30` axillary quads into `0.5 mm` slivers
with `8.33x..14.34x` pure-skin stretch!) while preserving `0.000 mm` exact parity on all non-arm
regions (`neck`, `breasts`, `lower torso`, `waist`, `hips`, `legs`, `feet`).
"""

from __future__ import annotations

import math

import numpy as np
from body_hand_rig_v31 import bind_hand_rig_v31, evaluate_hand_pose_v31
from body_hand_v31 import build_v31_hand_layout
from body_skeleton import build_humanoid_skeleton
from body_subdiv import triangulate_quads


def _sstep_vec(a: float, b: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - a) / max(abs(b - a), 1e-6), 0.0, 1.0)
    if b < a:
        t = 1.0 - np.clip((x - b) / max(abs(a - b), 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def v31_wrist_hand_layout(chin_z: float, params: dict[str, float]) -> dict:
    """Construct `v31` canonical wrist-to-hand layout from `build_humanoid_skeleton(..., 'v31')`."""
    skel = build_humanoid_skeleton(chin_z, params, arm_profile="v31")
    lm = skel["landmarks"]
    wrist_r = np.asarray(lm["wrist_r"], dtype=np.float64)
    t_fore = np.asarray(lm["t_forearm_r"], dtype=np.float64)
    v_ap = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    v_ap -= float(np.dot(v_ap, t_fore)) * t_fore
    v_ap /= max(float(np.linalg.norm(v_ap)), 1e-9)
    u_top = np.cross(v_ap, t_fore)
    u_top /= max(float(np.linalg.norm(u_top)), 1e-9)
    if u_top[2] < 0.0:
        u_top = -u_top
    pr = math.radians(float(lm["pronation_deg"]))
    u_wr = u_top * math.cos(pr) - v_ap * math.sin(pr)
    v_wr = u_top * math.sin(pr) + v_ap * math.cos(pr)
    wr_sc = params["arm_radius_mid_m"] / 0.0308
    len_sc = params["arm_length_m"] / 0.416
    return build_v31_hand_layout(
        wrist_center=wrist_r + v_wr * 0.0002,
        t_fore=t_fore,
        u_h=u_wr,
        v_h=v_wr,
        scale=wr_sc,
        len_scale=len_sc,
    )


def _v31_arm_freeze_mask(
    pos: np.ndarray, chin_z: float, params: dict[str, float]
) -> np.ndarray:
    """Return `0.0` on frozen non-arm regions and `1.0` across the ENTIRE shoulder/axilla/arm/hand."""
    ax = np.abs(pos[:, 0])
    y = pos[:, 1]
    z = pos[:, 2]
    notch_z = chin_z - params["neck_length_m"]
    ch_w = params["chest_half_width_m"]

    limb_lat = _sstep_vec(0.168, 0.182, ax) * _sstep_vec(0.82, 0.88, z)
    # Keep `sh_lat == 1.0` across `ax >= 0.082` above `chin_z - 0.185` so `0 < w < 1` NEVER enters the axilla!
    upper_z = _sstep_vec(chin_z - 0.208, chin_z - 0.172, z)
    sh_lat = _sstep_vec(0.056, 0.082, ax) * upper_z

    neck_keep = 1.0 - _sstep_vec(notch_z - 0.004, notch_z + 0.016, z) * _sstep_vec(0.068, 0.048, ax)
    # Protect medial breast domes (`ax <= ch_w * 0.90 = 0.099`) WITHOUT cutting into `row_ax[4]` (`ax >= 0.105`)!
    bust_keep = 1.0 - (
        _sstep_vec(-0.026, -0.048, y)
        * _sstep_vec(chin_z - 0.136, chin_z - 0.166, z)
        * _sstep_vec(ch_w * 0.91, ch_w * 0.78, ax)
    )
    upper_arm = _sstep_vec(0.116, 0.125, ax) * _sstep_vec(chin_z - 0.400, chin_z - 0.345, z)
    raw = np.maximum(np.maximum(limb_lat, upper_arm), sh_lat * neck_keep * bust_keep)
    return np.where(raw < 1e-4, 0.0, np.where(raw > 0.9999, 1.0, raw))


def _closest_pt_on_tri_batch(p: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Closest point from 3D point `p` onto `M` triangles `(a, b, c)`."""
    ab, ac = b - a, c - a
    ap, bp, cp = p[None, :] - a, p[None, :] - b, p[None, :] - c
    d1, d2 = np.sum(ab * ap, axis=1), np.sum(ac * ap, axis=1)
    d3, d4 = np.sum(ab * bp, axis=1), np.sum(ac * bp, axis=1)
    d5, d6 = np.sum(ab * cp, axis=1), np.sum(ac * cp, axis=1)
    vc = d1 * d4 - d3 * d2
    vb = d5 * d2 - d1 * d6
    va = d3 * d6 - d5 * d4
    den = np.maximum(va + vb + vc, 1e-15)
    bary = np.column_stack([1.0 - (vb + vc) / den, vb / den, vc / den])

    m_a = (d1 <= 0.0) & (d2 <= 0.0)
    bary[m_a] = [1.0, 0.0, 0.0]
    m_b = (~m_a) & (d3 >= 0.0) & (d4 <= d3)
    bary[m_b] = [0.0, 1.0, 0.0]
    m_c = (~m_a) & (~m_b) & (d6 >= 0.0) & (d5 <= d6)
    bary[m_c] = [0.0, 0.0, 1.0]
    m_ab = (~m_a) & (~m_b) & (~m_c) & (vc <= 0.0) & (d1 >= 0.0) & (d3 <= 0.0)
    v_ab = d1[m_ab] / np.maximum(d1[m_ab] - d3[m_ab], 1e-15)
    bary[m_ab] = np.column_stack([1.0 - v_ab, v_ab, np.zeros_like(v_ab)])
    m_ac = (~m_a) & (~m_b) & (~m_c) & (~m_ab) & (vb <= 0.0) & (d2 >= 0.0) & (d6 <= 0.0)
    w_ac = d2[m_ac] / np.maximum(d2[m_ac] - d6[m_ac], 1e-15)
    bary[m_ac] = np.column_stack([1.0 - w_ac, np.zeros_like(w_ac), w_ac])
    m_bc = (~m_a) & (~m_b) & (~m_c) & (~m_ab) & (~m_ac) & (va <= 0.0) & ((d4 - d3) >= 0.0) & ((d5 - d6) >= 0.0)
    w_bc = (d4[m_bc] - d3[m_bc]) / np.maximum((d4[m_bc] - d3[m_bc]) + (d5[m_bc] - d6[m_bc]), 1e-15)
    bary[m_bc] = np.column_stack([np.zeros_like(w_bc), 1.0 - w_bc, w_bc])

    pts = bary[:, 0:1] * a + bary[:, 1:2] * b + bary[:, 2:3] * c
    best = int(np.argmin(np.sum((pts - p[None, :]) ** 2, axis=1)))
    return pts[best]


def apply_v31_freeze_and_hand(
    sub_pos: np.ndarray,
    ref_v28: np.ndarray,
    ref_v28_quads: np.ndarray,
    chin_z: float,
    params: dict[str, float],
    hand_pose: str,
    hand_open_val: float | None,
    fist_val: float,
    single_finger: str,
    single_curl: float,
) -> np.ndarray:
    """Freeze non-arm vertices (`0.000mm` diff) with continuous triangle-surface transition + `v31` hand pose."""
    out = sub_pos.copy()
    w_arm = _v31_arm_freeze_mask(out, chin_z, params)

    # 1. O(N) spatial-hash exact 1-to-1 vertex twin snap where `w_arm == 0.0` (zero O(N^2) RAM allocation!)
    zero_ids = np.where(w_arm <= 0.0)[0]
    if len(zero_ids) > 0:
        cell = 0.015
        rc = np.floor(ref_v28 / cell).astype(np.int32)
        buckets: dict[tuple[int, int, int], list[int]] = {}
        for ri in range(len(ref_v28)):
            buckets.setdefault((int(rc[ri, 0]), int(rc[ri, 1]), int(rc[ri, 2])), []).append(ri)
        qc = np.floor(out[zero_ids] / cell).astype(np.int32)
        for k_i, vi in enumerate(zero_ids):
            gx, gy, gz = int(qc[k_i, 0]), int(qc[k_i, 1]), int(qc[k_i, 2])
            cands: list[int] = []
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        lst = buckets.get((gx + dx, gy + dy, gz + dz))
                        if lst:
                            cands.extend(lst)
            if cands:
                ca = np.array(cands, dtype=np.int32)
                best = ca[int(np.argmin(np.sum((ref_v28[ca] - out[vi]) ** 2, axis=1)))]
                out[vi] = ref_v28[best]

    # 2. Continuous closest-point-on-surface blend where `0 < w_arm < 1` (ZERO discrete sliver collapse!)
    blend_ids = np.where((w_arm > 0.0) & (w_arm < 0.9999))[0]
    if len(blend_ids) > 0:
        ref_tris = triangulate_quads(ref_v28, ref_v28_quads)
        ta, tb, tc = ref_v28[ref_tris[:, 0]], ref_v28[ref_tris[:, 1]], ref_v28[ref_tris[:, 2]]
        t_ctr = (ta + tb + tc) / 3.0
        for vi in blend_ids:
            p = out[vi]
            near = np.argsort(np.sum((t_ctr - p[None, :]) ** 2, axis=1))[:32]
            p_surf = _closest_pt_on_tri_batch(p, ta[near], tb[near], tc[near])
            wb = float(w_arm[vi])
            out[vi] = p_surf * (1.0 - wb) + p * wb

    out[np.abs(out[:, 0]) < 1e-6, 0] = 0.0

    if hand_pose != "canonical":
        lay31 = v31_wrist_hand_layout(chin_z, params)
        hbind31 = bind_hand_rig_v31(out, lay31)
        ho = (
            float(hand_open_val)
            if hand_open_val is not None
            else (1.0 if hand_pose == "open" else (0.5 if hand_pose == "half" else 0.0))
        )
        fs = 1.0 if hand_pose == "fist" else float(fist_val)
        out = evaluate_hand_pose_v31(
            out,
            hbind31,
            hand_open=ho,
            fist=fs,
            single_finger=single_finger,
            single_curl=single_curl,
            both_sides=True,
        )
    return out
