"""Candidate `v30` articulated pure-quad shoulder-collar, axillary-accordion, and elbow-olecranon topology.

Follows Hippydrome (*The Art of Moving Points*) & commercial anime character rigging topology (HoYoverse / VRM):
1. **360° Concentric Deltoid-Scapular Collar Loop (`肩口同心ループ`)**: isolates chest/scapula 5-poles from the
   glenohumeral joint so shoulder elevation & adduction deform regular valence-4 collar rings instead of
   shearing giant scapular quads.
2. **Axillary Accordion 2:1 Joint Wedge (`脇の蛇腹ループ`)**: places 4 longitudinal spans across the stretching
   axillary vault (`k = 3..7`) vs 2 clean spans over the compressing acromion crown (`k = 9, 0, 1`), with
   5-quad diamond reducers tucked into the deltopectoral (`k = 2`) and posterior-deltoid (`k = 8`) grooves.
3. **Articulated Elbow 2:1 Joint Wedge (`肘の扇形・菱形トポロジー`)**: places 4 dense spans across the convex
   triceps-olecranon-ulna arc (`k = 6..9`, zero outer stretching at 112° flexion) vs 2 clean hinge spans on
   the concave cubital crease (`k = 1..4`, zero inner ring pile-up), with symmetric 5-quad epicondyle diamonds
   dead-center on the zero-strain flexion axis (`k = 0` lateral & `k = 5` medial epicondyles).
"""

from __future__ import annotations

import math
from typing import Callable

import numpy as np
from body_arm_v30_section import shape_arm_v30_uv
from body_cage_hand import connect_quad_ring
from body_hand_v30 import build_v30_hand_layout, extrude_hand_v30_extended


def append_joint_wedge_10(
    verts: list[np.ndarray],
    quads: list[tuple[int, int, int, int]],
    ring_a: list[int],
    ring_b: list[int],
    dense_indices: list[int],
    p_right_idx: int,
    sparse_indices: list[int],
    p_left_idx: int,
    u_up_pts: list[np.ndarray],
    m_dense_pts: list[np.ndarray],
    u_dn_pts: list[np.ndarray],
    m_sparse_pts: list[np.ndarray],
    p_right_pt: np.ndarray,
    p_left_pt: np.ndarray,
) -> None:
    """Connect 10-gon `ring_a` to 10-gon `ring_b` with 4 spans on `dense_indices` and 2 spans on `sparse_indices`.

    `len(dense_indices) + 1 + len(sparse_indices) + 1 == 10` in cyclic `+1 mod 10` order:
      `dense_indices[-1] -> p_right_idx -> sparse_indices[0] ... sparse_indices[-1] -> p_left_idx -> dense_indices[0]`.
    Emits 100% pure outward-oriented quads with zero non-manifold edges and zero holes.
    """
    nd = len(dense_indices)
    ns = len(sparse_indices)
    u_up = [len(verts) + i for i in range(nd)]
    verts.extend(u_up_pts)
    m_dn = [len(verts) + i for i in range(nd)]
    verts.extend(m_dense_pts)
    u_lo = [len(verts) + i for i in range(nd)]
    verts.extend(u_dn_pts)
    m_sp = [len(verts) + i for i in range(ns)]
    verts.extend(m_sparse_pts)
    piv_r = len(verts)
    verts.append(p_right_pt)
    piv_l = len(verts)
    verts.append(p_left_pt)

    def _q_out(a: int, b: int, c: int, d: int) -> tuple[int, int, int, int]:
        # Match `connect_quad_ring` outward winding `(prev[k], prev[k+1], cur[k+1], cur[k])`!
        return (a, d, c, b)

    # 1. Dense convex side (`nd - 1` cols x 4 longitudinal spans)
    for c in range(nd - 1):
        ka, kb = dense_indices[c], dense_indices[c + 1]
        quads.append(_q_out(ring_a[ka], u_up[c], u_up[c + 1], ring_a[kb]))
        quads.append(_q_out(u_up[c], m_dn[c], m_dn[c + 1], u_up[c + 1]))
        quads.append(_q_out(m_dn[c], u_lo[c], u_lo[c + 1], m_dn[c + 1]))
        quads.append(_q_out(u_lo[c], ring_b[ka], ring_b[kb], u_lo[c + 1]))

    # 2. Right neutral-axis 5-quad diamond (`dense[-1] -> p_right_idx -> sparse[0]`)
    kd_end = dense_indices[-1]
    ks_beg = sparse_indices[0]
    quads.append(_q_out(ring_a[kd_end], u_up[-1], piv_r, ring_a[p_right_idx]))
    quads.append(_q_out(u_lo[-1], ring_b[kd_end], ring_b[p_right_idx], piv_r))
    quads.append(_q_out(u_up[-1], m_dn[-1], u_lo[-1], piv_r))
    quads.append(_q_out(ring_a[p_right_idx], piv_r, m_sp[0], ring_a[ks_beg]))
    quads.append(_q_out(piv_r, ring_b[p_right_idx], ring_b[ks_beg], m_sp[0]))

    # 3. Sparse concave crease side (`ns - 1` cols x 2 longitudinal spans)
    for j in range(ns - 1):
        ka, kb = sparse_indices[j], sparse_indices[j + 1]
        quads.append(_q_out(ring_a[ka], m_sp[j], m_sp[j + 1], ring_a[kb]))
        quads.append(_q_out(m_sp[j], ring_b[ka], ring_b[kb], m_sp[j + 1]))

    # 4. Left neutral-axis 5-quad diamond (`sparse[-1] -> p_left_idx -> dense[0]`)
    ks_end = sparse_indices[-1]
    kd_beg = dense_indices[0]
    quads.append(_q_out(ring_a[ks_end], m_sp[-1], piv_l, ring_a[p_left_idx]))
    quads.append(_q_out(m_sp[-1], ring_b[ks_end], ring_b[p_left_idx], piv_l))
    quads.append(_q_out(ring_a[p_left_idx], piv_l, u_up[0], ring_a[kd_beg]))
    quads.append(_q_out(piv_l, ring_b[p_left_idx], ring_b[kd_beg], u_lo[0]))
    quads.append(_q_out(piv_l, u_lo[0], m_dn[0], u_up[0]))


def extrude_v30_articulated_arm(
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
    distributed_elbow: bool = True,
) -> None:
    """Extrude `v30` arm with concentric shoulder collar, axillary accordion, and elbow olecranon wedge."""
    r_top = p["arm_radius_top_m"]
    r_mid = p["arm_radius_mid_m"]
    wr_sc = r_mid / 0.0308
    len_sc = p["arm_length_m"] / 0.416
    max_pron = math.radians(float(lm.get("pronation_deg", 29.5)))
    elb_f = 0.5375

    t_cap = np.array([0.68, 0.46 * float(t_upper[1]), -0.73], dtype=np.float64)
    t_cap /= float(np.linalg.norm(t_cap))
    u_cap, v_cap = frame_fn(t_cap, 0.0)
    cap_c = sock_c + np.array([0.0285, +0.0028, -0.0068], dtype=np.float64)

    # 1. Evaluate `st_155_pts` (`frac = 0.156`) first so `collar_ring -> cap_ring -> ax_u1..u2 -> ring_155`
    #    advances 100% monotonically outward without any axillary x-backtracking!
    def _eval_station_ring_pts(
        frac: float, r_u: float, r_v: float, u_off: float, v_off: float
    ) -> tuple[list[np.ndarray], np.ndarray, np.ndarray]:
        u_d = max(0.0, min(1.0, frac / 0.250))
        w_d = u_d * u_d * (3.0 - 2.0 * u_d)
        t_prox = t_cap * (1.0 - w_d) + t_upper * w_d
        t_prox /= float(np.linalg.norm(t_prox))

        u_b = max(0.0, min(1.0, (frac - 0.465) / 0.140))
        w_b = u_b * u_b * (3.0 - 2.0 * u_b)
        t_cur = t_prox * (1.0 - w_b) + t_fore * w_b
        t_cur /= float(np.linalg.norm(t_cur))

        t_p = max(0.0, min(1.0, (frac - 0.555) / 0.425))
        pron_f = max_pron * (t_p * t_p * (3.0 - 2.0 * t_p))
        u_cur, v_cur = frame_fn(t_cur, pron_f)
        if frac <= elb_f:
            s_u = frac / elb_f
            bone_pt = gh_r * (1.0 - s_u) + elbow_r * s_u
            w_cap = max(0.0, min(1.0, (0.310 - frac) / (0.310 - 0.036)))
            cap_pow = w_cap * w_cap * (2.0 - w_cap)
            c_pt = bone_pt + (cap_c - (gh_r + (elbow_r - gh_r) * (0.036 / elb_f))) * cap_pow
        else:
            s_f = (frac - elb_f) / (1.0 - elb_f)
            c_pt = elbow_r * (1.0 - s_f) + wrist_r * s_f

        c_use = c_pt + u_cur * u_off + v_cur * v_off
        pts: list[np.ndarray] = []
        for k in range(10):
            a = ring_angs[k]
            du, dv = shape_arm_v30_uv(
                frac,
                math.cos(a),
                math.sin(a),
                r_u,
                r_v,
            )
            pts.append(c_use + u_cur * du + v_cur * dv)
        return pts, u_cur, v_cur

    def _emit_ring(pts: list[np.ndarray]) -> list[int]:
        ids = [len(verts) + k for k in range(10)]
        verts.extend(pts)
        return ids

    st_155_pts, _, _ = _eval_station_ring_pts(0.156, r_mid * 0.918, r_mid * 1.005, +0.0004 * wr_sc, +0.0010 * wr_sc)
    st_194_pts, _, _ = _eval_station_ring_pts(0.194, r_mid * 0.906, r_mid * 0.996, +0.0000 * wr_sc, +0.0010 * wr_sc)

    cap_pts: list[np.ndarray] = []
    collar_pts: list[np.ndarray] = []
    for k in range(10):
        a = ring_angs[k]
        ca, sa = math.cos(a), math.sin(a)
        p_loop = verts[arm_loop[k]]
        p_155 = st_155_pts[k]
        if k == 5:
            r_u_k, r_v_k = r_top * 0.64, r_top * 0.90
        elif k in (4, 6):
            r_u_k, r_v_k = r_top * 0.80, r_top * 0.98
        elif sa > 0.25:
            r_u_k, r_v_k = r_top * 0.98, r_top * 1.01
        elif ca > 0.35:
            r_u_k, r_v_k = r_top * 0.98, r_top * 0.99
        else:
            r_u_k, r_v_k = r_top * 0.95, r_top * 1.00
        p_round = cap_c + u_cap * (r_u_k * ca) + v_cap * (r_v_k * sa)
        w_lp = 0.28 if k in (6, 7, 8, 9) else (0.24 if k in (0, 1) else 0.24)
        pt_cap = w_lp * p_loop + (1.0 - w_lp) * p_round
        x_lo = p_loop[0] + 0.011
        x_hi = max(x_lo + 0.002, p_155[0] - 0.009)
        pt_cap[0] = max(x_lo, min(x_hi, pt_cap[0]))
        if k == 5:
            pt_cap[2] = max(pt_cap[2], p_loop[2] - 0.0010)
        elif k in (4, 6):
            pt_cap[2] = 0.58 * pt_cap[2] + 0.42 * (p_loop[2] - 0.0042)

        pt_col = 0.54 * p_loop + 0.46 * pt_cap
        if ca > 0.20:
            pt_col[2] += 0.0018 * ca
        elif k == 5:
            pt_col[2] += 0.0010
        collar_pts.append(pt_col)
        cap_pts.append(pt_cap)

    collar_ring = _emit_ring(collar_pts)
    connect_quad_ring(quads, list(arm_loop), collar_ring)

    cap_ring = _emit_ring(cap_pts)
    connect_quad_ring(quads, collar_ring, cap_ring)

    # 2. Shoulder / Axilla Accordion 2:1 Joint Wedge (`cap_ring` -> `frac = 0.156`):
    #    C1 quadratic Bezier tangent-matched to `(st_194 - st_155)` eliminates any underarm step at `0.156`!
    def _ax_pt(k: int, t: float) -> np.ndarray:
        p0 = cap_pts[k]
        p2 = st_155_pts[k]
        d_shaft = st_194_pts[k] - p2
        p1 = p2 - d_shaft * (0.120 / (2.0 * 0.038))
        if k in (4, 5, 6):
            p1 = 0.65 * p1 + 0.35 * (0.5 * (p0 + p2) + np.array([0.0, 0.0, 0.0045]))
        om = 1.0 - t
        return (om * om) * p0 + (2.0 * om * t) * p1 + (t * t) * p2

    ax_u1 = [_ax_pt(k, 0.25) for k in range(10)]
    ax_md = [_ax_pt(k, 0.50) for k in range(10)]
    ax_u2 = [_ax_pt(k, 0.75) for k in range(10)]
    ring_155 = _emit_ring(st_155_pts)

    sh_dense = [3, 4, 5, 6, 7]
    sh_sparse = [9, 0, 1]
    append_joint_wedge_10(
        verts,
        quads,
        ring_a=cap_ring,
        ring_b=ring_155,
        dense_indices=sh_dense,
        p_right_idx=8,
        sparse_indices=sh_sparse,
        p_left_idx=2,
        u_up_pts=[ax_u1[k] for k in sh_dense],
        m_dense_pts=[ax_md[k] for k in sh_dense],
        u_dn_pts=[ax_u2[k] for k in sh_dense],
        m_sparse_pts=[ax_md[k] for k in sh_sparse],
        p_right_pt=ax_md[8],
        p_left_pt=ax_md[2],
    )
    prev_ring = ring_155

    # 3. Graduated Square-Aspect Upper-Arm Shaft (`0.194 -> 0.474`, smooth C2 spacing transition!)
    hum_specs = [
        (0.194, r_mid * 0.906, r_mid * 0.996, +0.0000 * wr_sc, +0.0010 * wr_sc),
        (0.242, r_mid * 0.902, r_mid * 0.990, -0.0003 * wr_sc, +0.0009 * wr_sc),
        (0.298, r_mid * 0.875, r_mid * 0.964, -0.0004 * wr_sc, +0.0006 * wr_sc),
        (0.358, r_mid * 0.855, r_mid * 0.935, -0.0002 * wr_sc, +0.0004 * wr_sc),
        (0.418, r_mid * 0.844, r_mid * 0.898, +0.0002 * wr_sc, +0.0006 * wr_sc),
        (0.474, r_mid * 0.840, r_mid * 0.870, +0.0006 * wr_sc, +0.0014 * wr_sc),
    ]
    for frac, ru, rv, uo, vo in hum_specs:
        pts, _, _ = _eval_station_ring_pts(frac, ru, rv, uo, vo)
        cur_ring = _emit_ring(pts)
        connect_quad_ring(quads, prev_ring, cur_ring)
        prev_ring = cur_ring

    # 4. Articulated Elbow 2:1 Joint Wedge (`0.474 -> 0.598`, centered on `elb_f = 0.5375`):
    #    Dense 4-span bony olecranon wrap on `D = [6, 7, 8, 9]` (centered on `7-8` olecranon),
    #    sparse 2-span hinge crease on `S = [1, 2, 3, 4]` (centered on `2-3` cubital fossa),
    #    5-quad epicondyle diamonds right on `0` (lateral epicondyle) and `5` (medial epicondyle)!
    el_u1, _, _ = _eval_station_ring_pts(0.506, r_mid * 0.842, r_mid * 0.845, +0.0008 * wr_sc, +0.0024 * wr_sc)
    el_md, _, _ = _eval_station_ring_pts(elb_f, r_mid * 0.850, r_mid * 0.832, +0.0008 * wr_sc, +0.0032 * wr_sc)
    el_u2, _, _ = _eval_station_ring_pts(0.568, r_mid * 0.850, r_mid * 0.840, +0.0012 * wr_sc, +0.0014 * wr_sc)
    st_600_pts, _, _ = _eval_station_ring_pts(0.598, r_mid * 0.828, r_mid * 0.838, +0.0011 * wr_sc, +0.0000 * wr_sc)
    ring_600 = _emit_ring(st_600_pts)

    el_dense = [6, 7, 8, 9]
    el_sparse = [1, 2, 3, 4]
    append_joint_wedge_10(
        verts,
        quads,
        ring_a=prev_ring,
        ring_b=ring_600,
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
    prev_ring = ring_600

    # 5. Graduated Square-Aspect Forearm Pronation Shaft (`0.636 -> 1.000`, 8 evenly spaced rings)
    fore_specs = [
        (0.636, r_mid * 0.788, r_mid * 0.812, +0.0008 * wr_sc, -0.0001 * wr_sc),
        (0.684, r_mid * 0.724, r_mid * 0.768, +0.0001 * wr_sc, +0.0000 * wr_sc),
        (0.738, r_mid * 0.650, r_mid * 0.720, -0.0001 * wr_sc, +0.0002 * wr_sc),
        (0.795, r_mid * 0.572, r_mid * 0.672, +0.0001 * wr_sc, +0.0004 * wr_sc),
        (0.854, r_mid * 0.502, r_mid * 0.628, +0.0002 * wr_sc, +0.0005 * wr_sc),
        (0.910, r_mid * 0.456, r_mid * 0.598, +0.0003 * wr_sc, +0.0005 * wr_sc),
        (0.958, r_mid * 0.435, r_mid * 0.584, +0.0002 * wr_sc, +0.0004 * wr_sc),
        (1.000, r_mid * 0.430, r_mid * 0.582, +0.0000 * wr_sc, +0.0004 * wr_sc),
    ]
    u_wrist = np.zeros(3, dtype=np.float64)
    v_wrist = np.zeros(3, dtype=np.float64)
    for frac, ru, rv, uo, vo in fore_specs:
        pts, u_cur, v_cur = _eval_station_ring_pts(frac, ru, rv, uo, vo)
        cur_ring = _emit_ring(pts)
        connect_quad_ring(quads, prev_ring, cur_ring)
        prev_ring = cur_ring
        u_wrist, v_wrist = u_cur, v_cur

    lay_v30 = build_v30_hand_layout(
        wrist_center=wrist_r + v_wrist * 0.0002,
        t_fore=t_fore,
        u_h=u_wrist,
        v_h=v_wrist,
        scale=wr_sc,
        len_scale=len_sc,
    )
    extrude_hand_v30_extended(verts, quads, list(prev_ring), lay_v30)
