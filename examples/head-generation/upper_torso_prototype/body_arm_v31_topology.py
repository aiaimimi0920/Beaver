"""Candidate `v31` pure-quad shoulder-axilla fold-flow and elbow-olecranon topology.

Upgrades `v30` (`body_arm_v30_topology.py`) directly on the hotspots uncovered by principal-stretch
and pole auditing (`v30_hotspots_and_poles.json`):
1. **Pole Relocation Out of the Anterior/Posterior Axillary Crease**:
   In `v30`, `p_left_idx = 2` (`-68.4°`) placed the 5-quad diamond reducer (`valence 3 + valence 5`)
   directly on the high-strain anterior pectoralis major fold crest (`[131..148, 1374..1388, +18] mm`).
   In `v31`, `sh_dense = [2, 3, 4, 5, 6, 7, 8]` (`7` continuous valence-4 streams!) spans BOTH the
   entire **pectoralis major anterior fold (`k = 2, 3, 4`)**, the **axillary vault (`k = 5`)**, AND
   the **latissimus/teres posterior fold (`k = 6, 7, 8`)**, while the 5-quad reducers move up to
   `p_left_idx = 1` (`-32.4°`, superior clavipectoral groove) and `p_right_idx = 9` (`+32.4°`,
   superior infraspinatus groove), leaving only `sh_sparse = [0]` on the compressing acromion apex!
2. **Continuous Pectoral & Latissimus Fold Streamlines**:
   Guides `collar_ring -> cap_ring -> ax_u1..u2 -> ring_156` obliquely along the anatomical anterior
   pectoral tendon insertion (`s_h ~ 0.20`) and posterior teres/latissimus border, preserving two
   distinct axillary folds framing a concave axillary dome (`腋窝穹窿`) without a sudden chest step.
3. **Orthogonal Chain-Link Elbow 2:1 Olecranon Fan + Square Forearm Shaft**:
   4-span dense posterior-ulnar olecranon wrap (`[6, 7, 8, 9]`), 2-span clean cubital hinge (`[1, 2, 3, 4]`),
   epicondyle diamonds on the zero-strain flexion axis (`0` lateral, `5` medial), and 9 graduated forearm rings.
"""

from __future__ import annotations

import math
from typing import Callable

import numpy as np
from body_arm_v30_topology import append_joint_wedge_10
from body_arm_v31_section import shape_arm_v31_uv, v31_arm_stations
from body_cage_hand import connect_quad_ring
from body_hand_v31 import build_v31_hand_layout, extrude_hand_v31_extended


def extrude_v31_articulated_arm(
    verts: list[np.ndarray],
    quads: list[tuple[int, int, int, int]],
    arm_loop: list[int],
    sock_c: np.ndarray,
    gh_r: np.ndarray,
    elbow_r: np.ndarray,
    wrist_r: np.ndarray,
    t_upper: np.ndarray,
    t_fore: np.ndarray,
    ring_angs: list[float],
    frame_fn: Callable[[np.ndarray, float], tuple[np.ndarray, np.ndarray]],
    p: dict[str, float],
    lm: dict[str, object],
) -> None:
    """Extrude `v31` arm with pole-isolated axillary fold streams, chain-link elbow, and `v31` hand."""
    r_top = p["arm_radius_top_m"]
    r_mid = p["arm_radius_mid_m"]
    wr_sc = r_mid / 0.0308
    len_sc = p["arm_length_m"] / 0.416
    max_pron = math.radians(float(lm.get("pronation_deg", 29.5)))
    elb_f = 0.5375

    t_cap = np.array([0.69, 0.46 * float(t_upper[1]), -0.72], dtype=np.float64)
    t_cap /= float(np.linalg.norm(t_cap))
    u_cap, v_cap = frame_fn(t_cap, 0.0)
    cap_c = sock_c + np.array([0.0290, +0.0026, -0.0062], dtype=np.float64)

    stations = v31_arm_stations(r_top, r_mid, wr_sc, elb_f)
    st_map = {round(s[0], 4): s for s in stations}

    def _eval_station_ring_pts(
        frac: float, r_u: float, r_v: float, u_off: float, v_off: float
    ) -> tuple[list[np.ndarray], np.ndarray, np.ndarray]:
        u_d = max(0.0, min(1.0, frac / 0.265))
        w_d = u_d * u_d * (3.0 - 2.0 * u_d)
        t_prox = t_cap * (1.0 - w_d) + t_upper * w_d
        t_prox /= float(np.linalg.norm(t_prox))

        u_b = max(0.0, min(1.0, (frac - 0.468) / 0.135))
        w_b = u_b * u_b * (3.0 - 2.0 * u_b)
        t_cur = t_prox * (1.0 - w_b) + t_fore * w_b
        t_cur /= float(np.linalg.norm(t_cur))

        # Pronation starts distal to the proximal radioulnar/olecranon lock (`frac > 0.575`)!
        t_p = max(0.0, min(1.0, (frac - 0.575) / 0.405))
        pron_f = max_pron * (t_p * t_p * (3.0 - 2.0 * t_p))
        u_cur, v_cur = frame_fn(t_cur, pron_f)
        if frac <= elb_f:
            s_u = frac / elb_f
            bone_pt = gh_r * (1.0 - s_u) + elbow_r * s_u
            w_cap = max(0.0, min(1.0, (0.325 - frac) / (0.325 - 0.036)))
            cap_pow = w_cap * w_cap * (2.0 - w_cap)
            c_pt = bone_pt + (cap_c - (gh_r + (elbow_r - gh_r) * (0.036 / elb_f))) * cap_pow
        else:
            s_f = (frac - elb_f) / (1.0 - elb_f)
            c_pt = elbow_r * (1.0 - s_f) + wrist_r * s_f

        c_use = c_pt + u_cur * u_off + v_cur * v_off
        pts: list[np.ndarray] = []
        for k in range(10):
            a = ring_angs[k]
            du, dv = shape_arm_v31_uv(frac, math.cos(a), math.sin(a), r_u, r_v)
            pts.append(c_use + u_cur * du + v_cur * dv)
        return pts, u_cur, v_cur

    def _emit_ring(pts: list[np.ndarray]) -> list[int]:
        ids = [len(verts) + k for k in range(10)]
        verts.extend(pts)
        return ids

    s172 = st_map[0.172]
    s214 = st_map[0.214]
    st_172_pts, _, _ = _eval_station_ring_pts(s172[0], s172[2], s172[3], s172[4], s172[5])
    st_214_pts, _, _ = _eval_station_ring_pts(s214[0], s214[2], s214[3], s214[4], s214[5])

    # 1. Concentric Deltoid Collar (`collar_ring`) + Acromial/Fold Bridge (`cap_ring`):
    cap_pts: list[np.ndarray] = []
    collar_pts: list[np.ndarray] = []
    for k in range(10):
        a = ring_angs[k]
        ca, sa = math.cos(a), math.sin(a)
        p_loop = verts[arm_loop[k]]
        p_end = st_172_pts[k]
        if k == 5:
            r_u_k, r_v_k = r_top * 0.67, r_top * 0.88
        elif k in (4, 6):
            r_u_k, r_v_k = r_top * 0.85, r_top * 0.99
        elif k in (0, 1, 9):
            r_u_k, r_v_k = r_top * 1.00, r_top * 1.00
        else:
            r_u_k, r_v_k = r_top * 0.96, r_top * 1.01
        p_round = cap_c + u_cap * (r_u_k * ca) + v_cap * (r_v_k * sa)
        w_lp = 0.29 if k in (6, 7, 8, 9) else (0.25 if k in (0, 1) else 0.27)
        pt_cap = w_lp * p_loop + (1.0 - w_lp) * p_round
        x_lo = p_loop[0] + 0.0110
        x_hi = max(x_lo + 0.0025, p_end[0] - 0.0105)
        pt_cap[0] = max(x_lo, min(x_hi, pt_cap[0]))

        if k == 5:
            pt_cap[2] = max(pt_cap[2], p_loop[2] - 0.0010) + 0.0012
        elif k == 4:
            pt_cap[1] -= 0.0016
            pt_cap[2] = 0.56 * pt_cap[2] + 0.44 * (p_loop[2] - 0.0038)
        elif k == 6:
            pt_cap[1] += 0.0016
            pt_cap[2] = 0.56 * pt_cap[2] + 0.44 * (p_loop[2] - 0.0042)
        elif k == 0:
            pt_cap[2] += 0.0018

        pt_col = 0.52 * p_loop + 0.48 * pt_cap
        if ca > 0.18:
            pt_col[2] += 0.0022 * ca
        elif k == 5:
            pt_col[2] += 0.0014
        elif k == 3:
            pt_col[1] -= 0.0012
        elif k == 7:
            pt_col[1] += 0.0012
        collar_pts.append(pt_col)
        cap_pts.append(pt_cap)

    collar_ring = _emit_ring(collar_pts)
    connect_quad_ring(quads, list(arm_loop), collar_ring)
    cap_ring = _emit_ring(cap_pts)
    connect_quad_ring(quads, collar_ring, cap_ring)

    def _ax_pt(k: int, t: float) -> np.ndarray:
        p0 = cap_pts[k]
        p2 = st_172_pts[k]
        d_shaft = st_214_pts[k] - p2
        p1 = p2 - d_shaft * (0.125 / (2.0 * 0.042))
        if k == 5:
            p1 = 0.60 * p1 + 0.40 * (0.5 * (p0 + p2) + np.array([0.0, 0.0, 0.0052]))
        elif k in (3, 4):
            p1 = 0.68 * p1 + 0.32 * (0.5 * (p0 + p2) + np.array([0.0, -0.0020, 0.0018]))
        elif k in (6, 7):
            p1 = 0.68 * p1 + 0.32 * (0.5 * (p0 + p2) + np.array([0.0, +0.0022, 0.0014]))
        om = 1.0 - t
        return (om * om) * p0 + (2.0 * om * t) * p1 + (t * t) * p2

    ax_u1 = [_ax_pt(k, 0.25) for k in range(10)]
    ax_md = [_ax_pt(k, 0.50) for k in range(10)]
    ax_u2 = [_ax_pt(k, 0.75) for k in range(10)]
    ring_172 = _emit_ring(st_172_pts)

    sh_dense = [2, 3, 4, 5, 6, 7, 8]
    sh_sparse = [0]
    append_joint_wedge_10(
        verts,
        quads,
        ring_a=cap_ring,
        ring_b=ring_172,
        dense_indices=sh_dense,
        p_right_idx=9,
        sparse_indices=sh_sparse,
        p_left_idx=1,
        u_up_pts=[ax_u1[k] for k in sh_dense],
        m_dense_pts=[ax_md[k] for k in sh_dense],
        u_dn_pts=[ax_u2[k] for k in sh_dense],
        m_sparse_pts=[ax_md[k] for k in sh_sparse],
        p_right_pt=ax_md[9],
        p_left_pt=ax_md[1],
    )
    prev_ring = ring_172

    # 3. Upper-Arm Chain-Link Shaft (`0.214 -> 0.476`, 6 graduated valence-4 rings)
    for frac in (0.214, 0.264, 0.316, 0.372, 0.426, 0.476):
        st = st_map[frac]
        pts, _, _ = _eval_station_ring_pts(st[0], st[2], st[3], st[4], st[5])
        cur_ring = _emit_ring(pts)
        connect_quad_ring(quads, prev_ring, cur_ring)
        prev_ring = cur_ring

    # 4. Articulated Elbow 2:1 Olecranon Wedge (`0.476 -> 0.602`, centered on `elb_f = 0.5375`)
    s508, s_el, s568, s602 = st_map[0.508], st_map[round(elb_f, 4)], st_map[0.568], st_map[0.602]
    el_u1, _, _ = _eval_station_ring_pts(s508[0], s508[2], s508[3], s508[4], s508[5])
    el_md, _, _ = _eval_station_ring_pts(s_el[0], s_el[2], s_el[3], s_el[4], s_el[5])
    el_u2, _, _ = _eval_station_ring_pts(s568[0], s568[2], s568[3], s568[4], s568[5])
    st_602_pts, _, _ = _eval_station_ring_pts(s602[0], s602[2], s602[3], s602[4], s602[5])
    ring_602 = _emit_ring(st_602_pts)

    el_dense = [6, 7, 8, 9]
    el_sparse = [1, 2, 3, 4]
    append_joint_wedge_10(
        verts,
        quads,
        ring_a=prev_ring,
        ring_b=ring_602,
        dense_indices=el_dense,
        p_right_idx=0,
        sparse_indices=el_sparse,
        p_left_idx=5,
        u_up_pts=[el_u1[k] for k in el_dense],
        m_dense_pts=[el_md[k] for k in el_dense],
        u_dn_pts=[el_u2[k] for k in el_dense],
        m_sparse_pts=[el_md[k] for k in el_sparse],
        p_right_pt=el_md[0],
        p_left_pt=el_md[5],
    )
    prev_ring = ring_602

    # 5. Forearm Pronation & Aspect-Transition Shaft (`0.644 -> 1.000`, 8 graduated rings)
    u_wrist = np.zeros(3, dtype=np.float64)
    v_wrist = np.zeros(3, dtype=np.float64)
    for frac in (0.644, 0.694, 0.750, 0.808, 0.866, 0.918, 0.962, 1.000):
        st = st_map[frac]
        pts, u_cur, v_cur = _eval_station_ring_pts(st[0], st[2], st[3], st[4], st[5])
        cur_ring = _emit_ring(pts)
        connect_quad_ring(quads, prev_ring, cur_ring)
        prev_ring = cur_ring
        u_wrist, v_wrist = u_cur, v_cur

    lay_v31 = build_v31_hand_layout(
        wrist_center=wrist_r + v_wrist * 0.0002,
        t_fore=t_fore,
        u_h=u_wrist,
        v_h=v_wrist,
        scale=wr_sc,
        len_scale=len_sc,
    )
    extrude_hand_v31_extended(verts, quads, list(prev_ring), lay_v31)
