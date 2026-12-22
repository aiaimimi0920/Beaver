"""Pure-quad anatomical limb extruders: chain-link A-pose arm + hand, and anime leg + foot."""

from __future__ import annotations

import math

import numpy as np
from body_arm_v30_section import v30_arm_stations
from body_arm_v30_topology import extrude_v30_articulated_arm
from body_arm_v31_topology import extrude_v31_articulated_arm
from body_cage_hand import connect_quad_ring, extrude_anime_hand
from body_hand_v30 import build_v30_hand_layout, extrude_hand_v30_extended
from body_skeleton import (
    build_humanoid_skeleton,
    shape_arm_skeletal_uv,
    shape_leg_skeletal_xy,
)


def _close_10ring_cap(
    verts: list[np.ndarray],
    quads: list[tuple[int, int, int, int]],
    ring: list[int],
    tip_dir: np.ndarray,
    bulge: float = 0.004,
) -> None:
    """Close any 10-vertex loop cleanly using an exact 2x3 pure-quad grid (6 quads, 0 poles)."""
    r = ring
    pts = np.array([verts[i] for i in r], dtype=np.float64)
    c = pts.mean(axis=0) + tip_dir * bulge
    m1_p = 0.35 * (pts[1] + pts[7]) + 0.15 * (pts[9] + c) + tip_dir * bulge
    m2_p = 0.35 * (pts[2] + pts[6]) + 0.15 * (pts[4] + c) + tip_dir * bulge
    m1 = len(verts)
    verts.append(m1_p)
    m2 = len(verts)
    verts.append(m2_p)
    quads.extend(
        [
            (r[0], r[1], m1, r[9]),
            (r[1], r[2], m2, m1),
            (r[2], r[3], r[4], m2),
            (r[9], m1, r[7], r[8]),
            (m1, m2, r[6], r[7]),
            (m2, r[4], r[5], r[6]),
        ]
    )


def extrude_apose_arm_and_hand(
    verts: list[np.ndarray],
    quads: list[tuple[int, int, int, int]],
    arm_loop: list[int],
    p: dict[str, float],
    chin_z: float = 1.525,
    distributed_elbow: bool = True,
    hand_pose: str = "relaxed",
    arm_profile: str = "v29",
) -> None:
    """Extrude a commercial anime A-pose arm (chain-link sections + carrying angle + pronation) & hand."""
    is_v28 = arm_profile == "v28"
    ring0 = np.array([verts[i] for i in arm_loop], dtype=np.float64)
    sock_c = ring0.mean(axis=0)

    skel = build_humanoid_skeleton(chin_z, p, arm_profile=arm_profile)
    lm = skel["landmarks"]
    gh_r = np.asarray(lm["glenohumeral_r"], dtype=np.float64)
    elbow_r = np.asarray(lm["elbow_r"], dtype=np.float64)
    wrist_r = np.asarray(lm["wrist_r"], dtype=np.float64)
    t_upper = np.asarray(lm["t_humerus_r"], dtype=np.float64)
    t_fore = np.asarray(lm["t_forearm_r"], dtype=np.float64)

    def _frame(
        t_vec: np.ndarray, pron_rad: float = 0.0
    ) -> tuple[np.ndarray, np.ndarray]:
        v_ap = np.array([0.0, 1.0, 0.0], dtype=np.float64)
        v_ap -= float(np.dot(v_ap, t_vec)) * t_vec
        v_ap /= max(float(np.linalg.norm(v_ap)), 1e-9)
        u_top = np.cross(v_ap, t_vec)
        u_top /= max(float(np.linalg.norm(u_top)), 1e-9)
        if u_top[2] < 0.0:
            u_top = -u_top
        if abs(pron_rad) > 1e-7:
            cp, sp = math.cos(pron_rad), math.sin(pron_rad)
            return u_top * cp - v_ap * sp, u_top * sp + v_ap * cp
        return u_top, v_ap

    ring_angs = [
        0.0,
        -0.18 * math.pi,
        -0.38 * math.pi,
        -0.62 * math.pi,
        -0.82 * math.pi,
        math.pi,
        +0.82 * math.pi,
        +0.62 * math.pi,
        +0.38 * math.pi,
        +0.18 * math.pi,
    ]
    if arm_profile == "v31":
        extrude_v31_articulated_arm(
            verts,
            quads,
            arm_loop=list(arm_loop),
            sock_c=sock_c,
            gh_r=gh_r,
            elbow_r=elbow_r,
            wrist_r=wrist_r,
            t_upper=t_upper,
            t_fore=t_fore,
            ring_angs=ring_angs,
            frame_fn=_frame,
            p=p,
            lm=lm,
        )
        return
    if arm_profile == "v30":
        extrude_v30_articulated_arm(
            verts,
            quads,
            arm_loop=list(arm_loop),
            sock_c=sock_c,
            gh_r=gh_r,
            elbow_r=elbow_r,
            wrist_r=wrist_r,
            t_upper=t_upper,
            t_fore=t_fore,
            ring_angs=ring_angs,
            frame_fn=_frame,
            p=p,
            lm=lm,
            distributed_elbow=distributed_elbow,
        )
        return

    r_top = p["arm_radius_top_m"]
    r_mid = p["arm_radius_mid_m"]
    wr_sc = r_mid / 0.0308
    len_sc = p["arm_length_m"] / 0.416
    max_pron = math.radians(float(lm.get("pronation_deg", 21.5 if is_v28 else 31.0)))

    prev_ring = list(arm_loop)
    t_cap = np.array(
        [0.71, 0.48 * float(t_upper[1]), -0.70]
        if is_v28
        else [0.68, 0.46 * float(t_upper[1]), -0.73],
        dtype=np.float64,
    )
    t_cap /= float(np.linalg.norm(t_cap))
    u_cap, v_cap = _frame(t_cap)
    cap_c = (
        sock_c + np.array([0.0178, +0.0032, -0.0070])
        if arm_profile == "v30"
        else (
            sock_c
            + (
                np.array([0.0172, +0.0038, -0.0076])
                if is_v28
                else np.array([0.0182, +0.0034, -0.0068])
            )
        )
    )
    cap_ring: list[int] = []
    for k in range(10):
        a = ring_angs[k]
        ca, sa = math.cos(a), math.sin(a)
        if is_v28:
            if k == 5:
                r_u_k, r_v_k = r_top * 0.66, r_top * 0.90
            elif k in (4, 6):
                r_u_k, r_v_k = r_top * 0.84, r_top * 1.00
            elif sa > 0.25:
                r_u_k, r_v_k = r_top * 0.95, r_top * 1.02
            elif ca > 0.35:
                r_u_k, r_v_k = r_top * 0.95, r_top * 0.98
            else:
                r_u_k, r_v_k = r_top * 0.93, r_top * 0.98
        elif arm_profile == "v30":
            if k == 5:
                r_u_k, r_v_k = r_top * 0.64, r_top * 0.90
            elif k in (4, 6):
                r_u_k, r_v_k = r_top * 0.85, r_top * 1.02
            elif sa > 0.25:
                r_u_k, r_v_k = r_top * 0.98, r_top * 1.02
            elif ca > 0.35:
                r_u_k, r_v_k = r_top * 0.98, r_top * 0.99
            else:
                r_u_k, r_v_k = r_top * 0.95, r_top * 1.00
        else:
            if k == 5:
                r_u_k, r_v_k = r_top * 0.60, r_top * 0.88
            elif k in (4, 6):
                r_u_k, r_v_k = r_top * 0.85, r_top * 1.05
            elif sa > 0.25:
                r_u_k, r_v_k = r_top * 0.99, r_top * 1.04
            elif ca > 0.35:
                r_u_k, r_v_k = r_top * 1.00, r_top * 1.00
            else:
                r_u_k, r_v_k = r_top * 0.96, r_top * 1.02
        p_round = cap_c + u_cap * (r_u_k * ca) + v_cap * (r_v_k * sa)
        p_loop = verts[arm_loop[k]]
        w_lp = 0.44 if k in (6, 7, 8, 9) else (0.38 if k in (0, 1) else 0.34)
        pt = w_lp * p_loop + (1.0 - w_lp) * p_round
        dx_min = 0.0135 if k in (4, 5, 6, 7) else 0.0130
        if pt[0] < p_loop[0] + dx_min:
            pt[0] = 0.38 * pt[0] + 0.62 * (p_loop[0] + dx_min)
        if k == 5:
            pt[2] = max(pt[2], p_loop[2] - (0.0014 if is_v28 else 0.0006))
        elif k in (4, 6):
            pt[2] = 0.58 * pt[2] + 0.42 * (
                p_loop[2] - (0.0030 if is_v28 else 0.0046)
            )
        cap_ring.append(len(verts))
        verts.append(pt)
    connect_quad_ring(quads, prev_ring, cap_ring)
    prev_ring = cap_ring

    elb_f = 0.5375
    if is_v28:
        stations = [
            (0.082, 0, r_top * 0.91, r_top * 0.96, +0.0018 * wr_sc, +0.0014 * wr_sc),
            (0.160, 0, r_top * 0.89, r_top * 0.97, +0.0010 * wr_sc, +0.0016 * wr_sc),
            (0.248, 0, r_mid * 0.91, r_mid * 1.05, -0.0016 * wr_sc, +0.0024 * wr_sc),
            (0.335, 0, r_mid * 0.85, r_mid * 1.01, -0.0016 * wr_sc, -0.0012 * wr_sc),
            (0.412, 0, r_mid * 0.78, r_mid * 0.89, -0.0005 * wr_sc, -0.0020 * wr_sc),
            (0.474, 0, r_mid * 0.71, r_mid * 0.78, +0.0004 * wr_sc, -0.0018 * wr_sc),
            (0.510, 1, r_mid * 0.672, r_mid * 0.728, +0.0004 * wr_sc, -0.0015 * wr_sc),
            (elb_f, 1, r_mid * 0.658, r_mid * 0.718, +0.0005 * wr_sc, -0.0014 * wr_sc),
            (0.572, 1, r_mid * 0.692, r_mid * 0.752, +0.0013 * wr_sc, -0.0014 * wr_sc),
            (0.620, 2, r_mid * 0.742, r_mid * 0.798, +0.0021 * wr_sc, -0.0016 * wr_sc),
            (0.685, 2, r_mid * 0.695, r_mid * 0.745, -0.0012 * wr_sc, -0.0010 * wr_sc),
            (0.762, 2, r_mid * 0.580, r_mid * 0.662, -0.0005 * wr_sc, +0.0007 * wr_sc),
            (0.842, 2, r_mid * 0.466, r_mid * 0.572, +0.0007 * wr_sc, +0.0016 * wr_sc),
            (0.918, 2, r_mid * 0.398, r_mid * 0.510, +0.0006 * wr_sc, +0.0012 * wr_sc),
            (0.966, 2, r_mid * 0.378, r_mid * 0.494, -0.0001 * wr_sc, -0.0003 * wr_sc),
            (1.000, 2, r_mid * 0.378, r_mid * 0.512, -0.0004 * wr_sc, -0.0007 * wr_sc),
        ]
    elif arm_profile == "v30":
        stations = v30_arm_stations(r_top, r_mid, wr_sc, elb_f)
    else:
        # v29: Orthogonal chain-link section ratios + continuous section-center & pronation trajectory:
        # - Mid-humerus (`0.248..0.335`): AP-deep (`r_v > r_u`), shifted posterior-then-anterior
        # - Elbow (`0.474..0.572`): ML-wide epicondylar paddle (`r_u > r_v`) + posterior olecranon offset (`+v_off`)
        # - Proximal forearm (`0.620..0.685`): thick asymmetric brachioradialis/flexor volume -> flat-oval wrist (`1.000`),
        #   with monotonic ulnar border alignment (`v_off >= +0.0004`, zero pre-wrist ulnar concavity!).
        stations = [
            (0.082, 0, r_top * 0.94, r_top * 0.97, +0.0024 * wr_sc, +0.0014 * wr_sc),
            (0.160, 0, r_top * 0.90, r_top * 0.98, +0.0014 * wr_sc, +0.0018 * wr_sc),
            (0.248, 0, r_mid * 0.89, r_mid * 1.07, -0.0014 * wr_sc, +0.0026 * wr_sc),
            (0.335, 0, r_mid * 0.84, r_mid * 1.02, -0.0015 * wr_sc, -0.0014 * wr_sc),
            (0.412, 0, r_mid * 0.79, r_mid * 0.88, -0.0003 * wr_sc, -0.0010 * wr_sc),
            (0.474, 0, r_mid * 0.77, r_mid * 0.78, +0.0002 * wr_sc, +0.0008 * wr_sc),
            (0.510, 1, r_mid * 0.768, r_mid * 0.755, +0.0002 * wr_sc, +0.0022 * wr_sc),
            (elb_f, 1, r_mid * 0.772, r_mid * 0.752, -0.0002 * wr_sc, +0.0030 * wr_sc),
            (0.572, 1, r_mid * 0.768, r_mid * 0.780, +0.0016 * wr_sc, +0.0014 * wr_sc),
            (0.620, 2, r_mid * 0.780, r_mid * 0.825, +0.0028 * wr_sc, -0.0026 * wr_sc),
            (0.685, 2, r_mid * 0.718, r_mid * 0.768, -0.0014 * wr_sc, -0.0006 * wr_sc),
            (0.762, 2, r_mid * 0.585, r_mid * 0.685, -0.0004 * wr_sc, +0.0010 * wr_sc),
            (0.842, 2, r_mid * 0.465, r_mid * 0.592, +0.0005 * wr_sc, +0.0012 * wr_sc),
            (0.918, 2, r_mid * 0.408, r_mid * 0.536, +0.0004 * wr_sc, +0.0009 * wr_sc),
            (0.966, 2, r_mid * 0.390, r_mid * 0.522, +0.0002 * wr_sc, +0.0006 * wr_sc),
            (1.000, 2, r_mid * 0.386, r_mid * 0.524, +0.0000 * wr_sc, +0.0004 * wr_sc),
        ]

    u_wrist = np.zeros(3, dtype=np.float64)
    v_wrist = np.zeros(3, dtype=np.float64)
    for frac, _seg_mode, r_u, r_v, u_off, v_off in stations:
        u_d = max(0.0, min(1.0, frac / 0.250))
        w_d = u_d * u_d * (3.0 - 2.0 * u_d)
        t_prox = t_cap * (1.0 - w_d) + t_upper * w_d
        t_prox /= float(np.linalg.norm(t_prox))

        u_b = max(0.0, min(1.0, (frac - 0.465) / 0.140))
        w_b = u_b * u_b * (3.0 - 2.0 * u_b)
        t_cur = t_prox * (1.0 - w_b) + t_fore * w_b
        t_cur /= float(np.linalg.norm(t_cur))

        t_p = max(
            0.0, min(1.0, (frac - (0.565 if is_v28 else 0.548)) / (0.405 if is_v28 else 0.432))
        )
        pron_f = max_pron * (t_p * t_p * (3.0 - 2.0 * t_p))
        u_cur, v_cur = _frame(t_cur, pron_f)
        if frac <= elb_f:
            s_u = frac / elb_f
            bone_pt = gh_r * (1.0 - s_u) + elbow_r * s_u
            cap_fade_end = 0.310 if arm_profile == "v30" else 0.24
            w_cap = max(0.0, min(1.0, (cap_fade_end - frac) / (cap_fade_end - 0.036)))
            cap_pow = (w_cap * w_cap * (2.0 - w_cap)) if arm_profile == "v30" else (w_cap * w_cap)
            c_pt = bone_pt + (cap_c - (gh_r + (elbow_r - gh_r) * (0.036 / elb_f))) * cap_pow
        else:
            s_f = (frac - elb_f) / (1.0 - elb_f)
            c_pt = elbow_r * (1.0 - s_f) + wrist_r * s_f
        if is_v28 and 0.47 < frac < 0.61:
            wf = math.sin(math.pi * (frac - 0.47) / 0.14) ** 2
            p_pre = gh_r + (elbow_r - gh_r) * (0.47 / elb_f)
            p_pst = elbow_r + (wrist_r - elbow_r) * ((0.61 - elb_f) / (1.0 - elb_f))
            c_pt = (1.0 - 0.05 * wf) * c_pt + (0.05 * wf) * (0.5 * (p_pre + p_pst))
        c_use = c_pt + u_cur * u_off + v_cur * v_off
        cur_ring: list[int] = []
        for k in range(10):
            a = ring_angs[k]
            du, dv = shape_arm_skeletal_uv(
                frac,
                math.cos(a),
                math.sin(a),
                r_u,
                r_v,
                distributed_elbow=distributed_elbow,
                arm_profile=arm_profile,
            )
            pt = c_use + u_cur * du + v_cur * dv
            cur_ring.append(len(verts))
            verts.append(pt)
        connect_quad_ring(quads, prev_ring, cur_ring)
        prev_ring = cur_ring
        u_wrist, v_wrist = u_cur, v_cur

    if arm_profile == "v30":
        lay_v30 = build_v30_hand_layout(
            wrist_center=wrist_r + v_wrist * 0.0002,
            t_fore=t_fore,
            u_h=u_wrist,
            v_h=v_wrist,
            scale=wr_sc,
            len_scale=len_sc,
        )
        extrude_hand_v30_extended(verts, quads, list(prev_ring), lay_v30)
    else:
        extrude_anime_hand(
            verts,
            quads,
            wrist_ring=list(prev_ring),
            wrist_center=wrist_r + v_wrist * (-0.0008 if is_v28 else +0.0002),
            t_fore=t_fore,
            u_h=u_wrist,
            v_h=v_wrist,
            scale=wr_sc,
            len_scale=len_sc,
            hand_pose=hand_pose,
            arm_profile=arm_profile,
        )


def extrude_anime_leg_and_foot(
    verts: list[np.ndarray],
    quads: list[tuple[int, int, int, int]],
    leg_loop: list[int],
    p: dict[str, float],
) -> None:
    """Extrude a slender 6-head anime leg (thigh -> knee -> calf -> ankle -> flat foot at Z=0)."""
    leg_angs = [
        +0.68 * math.pi,
        +0.50 * math.pi,
        +0.26 * math.pi,
        0.00,
        -0.26 * math.pi,
        -0.50 * math.pi,
        -0.68 * math.pi,
        -0.84 * math.pi,
        math.pi,
        +0.84 * math.pi,
    ]

    r_th = p["leg_thigh_radius_m"]
    r_cf = p["leg_calf_radius_m"]
    stations = [
        (0.918, 0.080, +0.004, r_th * 1.02, r_th * 0.88, r_th * 1.03, r_th * 1.20),
        (0.862, 0.078, +0.001, r_th * 1.00, r_th * 0.90, r_th * 1.04, r_th * 1.10),
        (0.775, 0.074, -0.008, r_th * 0.92, r_th * 0.82, r_th * 1.04, r_th * 0.95),
        (0.660, 0.069, -0.011, r_th * 0.77, r_th * 0.69, r_th * 0.88, r_th * 0.77),
        (0.565, 0.065, -0.011, r_th * 0.61, r_th * 0.61, r_th * 0.69, r_th * 0.60),
        (0.520, 0.063, -0.011, 0.044, 0.043, 0.052, 0.042),
        (0.490, 0.063, -0.011, 0.043, 0.042, 0.051, 0.040),
        (0.460, 0.064, -0.005, 0.042, 0.040, 0.046, 0.044),
        (0.415, 0.065, +0.005, 0.043, 0.040, 0.044, 0.050),
        (0.365, 0.067, +0.016, r_cf * 1.12, r_cf * 0.90, r_cf * 0.85, r_cf * 1.38),
        (0.305, 0.066, +0.015, r_cf * 0.94, r_cf * 1.02, r_cf * 0.81, r_cf * 1.24),
        (0.215, 0.065, +0.008, r_cf * 0.71, r_cf * 0.71, r_cf * 0.73, r_cf * 0.87),
        (0.116, 0.064, +0.007, 0.030, 0.030, 0.033, 0.038),
        (0.088, 0.064, +0.008, 0.028, 0.028, 0.032, 0.034),
        (0.056, 0.066, +0.006, 0.032, 0.031, 0.047, 0.043),
    ]

    prev_ring = list(leg_loop)
    for z, cx, cy, rx_out, rx_in, ryf, ryb in stations:
        cur: list[int] = []
        for k in range(10):
            a = leg_angs[k]
            x, y = shape_leg_skeletal_xy(
                z, cx, cy, math.cos(a), math.sin(a), rx_out, rx_in, ryf, ryb
            )
            cur.append(len(verts))
            verts.append(np.array([x, y, z], dtype=np.float64))
        connect_quad_ring(quads, prev_ring, cur)
        prev_ring = cur

    foot_cx = 0.068
    foot_rings = [
        (0.040, -0.096, +0.056, 0.036, 0.06),
        (0.022, -0.166, +0.058, 0.043, 0.10),
        (0.000, -0.174, +0.052, 0.041, 0.00),
    ]
    for fz, y_toe, y_heel, fw, toe_drop in foot_rings:
        cur_f: list[int] = []
        for k in range(10):
            a = leg_angs[k]
            ca, sa = math.cos(a), math.sin(a)
            if sa < 0.0:
                big_toe_ext = 1.0 + 0.06 * max(0.0, -ca) - 0.12 * max(0.0, ca)
                y = 0.002 + (y_toe - 0.002) * ((-sa) ** 0.52) * big_toe_ext
                w_sc = 1.18 if abs(ca) > 0.3 else 1.05
            else:
                y = 0.002 + (y_heel - 0.002) * (sa**0.76)
                w_sc = 0.80
            arch_in = 0.006 if (ca < -0.4 and abs(sa) < 0.50 and fz > 0.005) else 0.0
            toe_out = 0.015 * max(0.0, -sa)
            x = max(0.010, foot_cx + toe_out + arch_in + fw * w_sc * ca)
            z_k = fz * (1.0 - toe_drop * max(0.0, -sa)) if fz > 0.0 else 0.0
            cur_f.append(len(verts))
            verts.append(np.array([x, y, z_k], dtype=np.float64))
        connect_quad_ring(quads, prev_ring, cur_f)
        prev_ring = cur_f

    _close_10ring_cap(verts, quads, prev_ring, np.array([0.0, 0.0, -1.0]), bulge=0.0)
