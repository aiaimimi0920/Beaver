"""Pure-quad commercial anime female hand sculptor: distinct wrist, arched palm, thenar/hypothenar
volumes, 3D non-collinear unequal-height MCP arch, articulated phalanges, and full-hand HandOpen.
"""

from __future__ import annotations

import math

import numpy as np


def connect_quad_ring(
    quads: list[tuple[int, int, int, int]], prev_ring: list[int], cur_ring: list[int]
) -> None:
    """Connect two equal-length vertex rings with consistent outward quad winding."""
    m = len(prev_ring)
    for k in range(m):
        nk = (k + 1) % m
        quads.append((prev_ring[k], prev_ring[nk], cur_ring[nk], cur_ring[k]))


def _rodrigues_rot(vec: np.ndarray, axis_unit: np.ndarray, rad: float) -> np.ndarray:
    """Rotate `vec` around unit `axis_unit` by `rad` radians (exact parallel transport)."""
    c, s = math.cos(rad), math.sin(rad)
    return (
        vec * c
        + np.cross(axis_unit, vec) * s
        + axis_unit * (float(np.dot(axis_unit, vec)) * (1.0 - c))
    )


def _extrude_articulated_finger(
    verts: list[np.ndarray],
    quads: list[tuple[int, int, int, int]],
    base_quad: tuple[int, int, int, int],
    axis: np.ndarray,
    e1_dors: np.ndarray,
    e2_lat: np.ndarray,
    curl_target_dir: np.ndarray,
    length: float,
    half_w: float,
    half_t: float,
    curl_angles_deg: tuple[float, float, float],
    splay_rad: float = 0.0,
    pad_roll_rad: float = 0.0,
    is_v28: bool = False,
) -> None:
    """Extrude a 5-station articulated phalangeal finger (PIP/DIP bony joints + volar pulps + oval tip)."""
    prev = list(base_quad)
    p_base = np.mean([verts[i] for i in prev], axis=0)

    cur_dir = axis + e2_lat * splay_rad
    cur_dir /= max(float(np.linalg.norm(cur_dir)), 1e-9)

    e1 = e1_dors - float(np.dot(e1_dors, cur_dir)) * cur_dir
    e1 /= max(float(np.linalg.norm(e1)), 1e-9)
    if abs(pad_roll_rad) > 1e-6:
        e1 = _rodrigues_rot(e1, cur_dir, pad_roll_rad)
    e2 = np.cross(cur_dir, e1)
    e2 /= max(float(np.linalg.norm(e2)), 1e-9)
    if float(np.dot(e2, e2_lat)) < 0.0:
        e2 = -e2

    hinge = np.cross(cur_dir, curl_target_dir)
    h_norm = float(np.linalg.norm(hinge))
    hinge = (hinge / h_norm) if h_norm > 1e-8 else e2.copy()

    corner_signs = ((+1.0, -1.0), (-1.0, -1.0), (-1.0, +1.0), (+1.0, +1.0))
    mcp_deg, pip_deg, dip_deg = curl_angles_deg
    if is_v28:
        stations = [
            (0.22, mcp_deg * 0.82, 0.91, 0.95, -0.02),
            (0.46, mcp_deg * 0.18 + pip_deg * 0.28, 0.93, 0.87, +0.04),
            (0.67, pip_deg * 0.72, 0.79, 0.76, -0.02),
            (0.84, dip_deg * 0.78, 0.71, 0.67, +0.02),
            (1.00, dip_deg * 0.22, 0.47, 0.43, -0.07),
        ]
    else:
        # Distinct proximal pulp -> bony PIP joint (`0.45`) -> waisted middle shaft -> bony DIP (`0.78`) -> rounded-oval tapered tip (`1.00`, zero needle claw!)
        stations = [
            (0.22, mcp_deg * 0.84, 0.92, 0.99, -0.09),
            (0.45, mcp_deg * 0.16 + pip_deg * 0.32, 0.98, 0.91, +0.12),
            (0.63, pip_deg * 0.68, 0.80, 0.78, -0.07),
            (0.79, dip_deg * 0.74, 0.81, 0.73, +0.09),
            (1.00, dip_deg * 0.26, 0.62, 0.54, -0.06),
        ]

    c_pt = p_base.copy()
    prev_f = 0.0
    for frac, bend_deg, w_sc, t_sc, dors_bias in stations:
        df = frac - prev_f
        prev_f = frac
        rad = math.radians(bend_deg)
        cur_dir = _rodrigues_rot(cur_dir, hinge, rad)
        cur_dir /= max(float(np.linalg.norm(cur_dir)), 1e-9)
        e1 = _rodrigues_rot(e1, hinge, rad)
        e2 = _rodrigues_rot(e2, hinge, rad)

        c_pt = c_pt + cur_dir * (length * df)
        hw = half_w * w_sc
        ht = half_t * t_sc
        cur: list[int] = []
        for s1, s2 in corner_signs:
            if is_v28:
                d_off = (
                    ht * (0.90 * s1 + dors_bias)
                    if s1 > 0.0
                    else ht * (1.06 * s1 + dors_bias)
                )
            else:
                # Flat-arched dorsal bone plane (`s1 > 0`) vs fuller rounded palmar finger pad (`s1 < 0`)
                d_off = (
                    ht * (0.86 * s1 + dors_bias)
                    if s1 > 0.0
                    else ht * (1.12 * s1 + dors_bias)
                )
            pt = c_pt + e1 * d_off + e2 * (hw * s2)
            cur.append(len(verts))
            verts.append(pt)
        connect_quad_ring(quads, prev, cur)
        prev = cur

    tip_ring: list[int] = []
    tip_c = c_pt + cur_dir * (half_w * (0.38 if is_v28 else 0.52)) - e1 * (
        half_t * (0.05 if is_v28 else 0.06)
    )
    for s1, s2 in corner_signs:
        pt = tip_c + e1 * (half_t * (0.29 if is_v28 else 0.36) * s1) + e2 * (
            half_w * (0.33 if is_v28 else 0.42) * s2
        )
        tip_ring.append(len(verts))
        verts.append(pt)
    connect_quad_ring(quads, prev, tip_ring)
    quads.append((tip_ring[0], tip_ring[1], tip_ring[2], tip_ring[3]))


def extrude_anime_hand(
    verts: list[np.ndarray],
    quads: list[tuple[int, int, int, int]],
    wrist_ring: list[int],
    wrist_center: np.ndarray,
    t_fore: np.ndarray,
    u_h: np.ndarray,
    v_h: np.ndarray,
    scale: float = 1.0,
    len_scale: float = 1.0,
    hand_pose: str = "relaxed",
    arm_profile: str = "v29",
) -> None:
    """Extrude distinct carpal/palm/thumb/finger blocks with smooth ulnar transition and whole-hand HandOpen."""
    is_v28 = arm_profile == "v28"
    is_open = hand_pose == "open"
    if is_v28:
        poise = math.radians(9.5)
        ulnar_dev = math.radians(3.8)
    else:
        # Whole-hand carpal poise participates in HandOpen (+3.2° dorsal extension & gentle ulnar spread when open),
        # while avoiding the excessive static ulnar kink that caused the ulnar concave-then-bulge step!
        poise = math.radians(9.8 if is_open else 6.6)
        ulnar_dev = math.radians(2.2 if is_open else 1.4)

    t_palm = (
        t_fore * math.cos(poise) * math.cos(ulnar_dev)
        + u_h * math.sin(poise)
        + v_h * math.sin(ulnar_dev)
    )
    t_palm /= max(float(np.linalg.norm(t_palm)), 1e-9)
    u_palm = u_h - float(np.dot(u_h, t_palm)) * t_palm
    u_palm /= max(float(np.linalg.norm(u_palm)), 1e-9)
    v_palm = np.cross(u_palm, t_palm)
    v_palm /= max(float(np.linalg.norm(v_palm)), 1e-9)
    if float(np.dot(v_palm, v_h)) < 0.0:
        v_palm = -v_palm

    palm_len = (0.0445 if is_v28 else 0.0452) * len_scale
    if is_v28:
        palm_specs = [
            (0.23, 0.0110 * scale, 0.0192 * scale, 0.0014 * scale, -0.0014 * scale),
            (0.54, 0.0109 * scale, 0.0234 * scale, 0.0034 * scale, -0.0017 * scale),
            (0.82, 0.0099 * scale, 0.0244 * scale, 0.0046 * scale, -0.0012 * scale),
            (1.00, 0.0088 * scale, 0.0240 * scale, 0.0052 * scale, -0.0006 * scale),
        ]
    else:
        # v29 Trapezoidal Wedge Palm:
        # - Flat-arched bony dorsal metacarpal roof (`p_shift` shifts muscular fullness to PALMAR side, eliminating curved banana dorsal wrist!)
        # - Monotonic ulnar border (`pf=0.22` compact `17.5mm` -> `5th MC` `21.4mm`, zero concave-then-bulge step!)
        open_w = 1.048 if is_open else 1.000
        palm_specs = [
            (0.22, 0.0102 * scale, 0.0175 * scale, 0.0012 * scale, -0.0014 * scale),
            (0.54, 0.0108 * scale, 0.0206 * scale * (1.018 if is_open else 1.0), 0.0040 * scale, -0.0026 * scale),
            (0.82, 0.0098 * scale, 0.0226 * scale * open_w, 0.0058 * scale, -0.0024 * scale),
            (1.00, 0.0088 * scale, 0.0228 * scale * open_w, 0.0066 * scale, -0.0018 * scale),
        ]

    palm_rings: list[list[int]] = []
    for ring_idx, (pf, r_thick, r_wide, arch_drop, p_shift) in enumerate(palm_specs):
        p_c = wrist_center + t_palm * (palm_len * pf) + u_palm * p_shift
        if is_v28:
            thenar = (0.22, 0.38, 0.16, 0.08)[ring_idx]
            hypoth = (0.20, 0.34, 0.26, 0.15)[ring_idx]
            palmar_cup = (0.06, 0.36, 0.22, 0.10)[ring_idx]
            sl = (0.00, 0.32, 0.78, 1.00)[ring_idx]
            web_lift = 0.14 if ring_idx == 3 else (0.06 if ring_idx == 2 else 0.0)
            pal_ext = 0.0015 * sl if not is_open else 0.0009 * sl
            coords = [
                (+1.06 + web_lift, +0.02, +0.0056 * sl),
                (+1.02 + web_lift, -0.49, +0.0014 * sl),
                (+0.68, -1.03, -0.0044 * sl),
                (-0.84 - thenar, -1.04 - 0.22 * thenar, -0.0032 * sl + pal_ext),
                (-0.98 + palmar_cup, -0.47, +0.0028 * sl + pal_ext),
                (-0.96 + palmar_cup, +0.02, +0.0060 * sl + pal_ext),
                (-0.98 + palmar_cup, +0.53, -0.0038 * sl + pal_ext),
                (-0.86 - hypoth, +1.03 + 0.20 * hypoth, -0.0108 * sl + pal_ext),
                (+0.67, +1.03 + 0.15 * hypoth, -0.0118 * sl),
                (+0.98 + web_lift, +0.53, -0.0050 * sl),
            ]
            arch_sc = 0.72 if is_open else 1.00
        else:
            # Distinct Thenar ball, palmar-projecting Hypothenar cushion (minimal lateral ballooning!),
            # genuine cupped central palm hollow (`palmar_cup`), and pronounced 3D parabolic MCP arch!
            cup_sc = 0.55 if is_open else 1.00
            thenar = (0.20, 0.46, 0.18, 0.08)[ring_idx]
            hypoth = (0.14, 0.40, 0.30, 0.15)[ring_idx]
            palmar_cup = (0.08, 0.48 * cup_sc, 0.32 * cup_sc, 0.12 * cup_sc)[ring_idx]
            sl = (0.00, 0.30, 0.78, 1.00)[ring_idx]
            # Keep dorsal metacarpal roof taut-planar (`web_lift` minimal) so wrist -> dorsal hand -> fingers read as 3 distinct blocks!
            web_lift = 0.06 if ring_idx == 3 else (0.02 if ring_idx == 2 else 0.0)
            pal_ext = 0.0020 * sl if not is_open else 0.0010 * sl
            coords = [
                (+1.02 + web_lift, +0.01, +0.0068 * sl),
                (+0.98 + web_lift, -0.50, +0.0016 * sl),
                (+0.70, -1.03, -0.0040 * sl),
                (-0.88 - thenar, -1.04 - 0.24 * thenar, -0.0030 * sl + pal_ext),
                (-0.98 + palmar_cup, -0.48, +0.0018 * sl + pal_ext),
                (-0.96 + palmar_cup, +0.01, +0.0068 * sl + pal_ext),
                (-0.98 + palmar_cup, +0.52, -0.0048 * sl + pal_ext),
                (-0.90 - hypoth, +1.00 + 0.06 * hypoth, -0.0128 * sl + pal_ext),
                (+0.66, +1.00 + 0.04 * hypoth, -0.0142 * sl),
                (+0.95 + web_lift, +0.52, -0.0054 * sl),
            ]
            arch_sc = 0.40 if is_open else 1.00

        cur_p: list[int] = []
        for su, sv, d_ax in coords:
            u_arch = arch_sc * (
                -arch_drop * max(0.0, sv) ** 1.35
                - (0.55 if is_v28 else 0.42) * arch_drop * max(0.0, -sv - 0.30) ** 1.35
            )
            pt = (
                p_c
                + t_palm * (d_ax * len_scale)
                + u_palm * (r_thick * su + u_arch)
                + v_palm * (r_wide * sv)
            )
            cur_p.append(len(verts))
            verts.append(pt)
        palm_rings.append(cur_p)

    carpal_p, mid_p, knk_p, web_p = palm_rings
    connect_quad_ring(quads, wrist_ring, carpal_p)
    for k in range(10):
        if k == 2:
            continue
        nk = (k + 1) % 10
        quads.append((carpal_p[k], carpal_p[nk], mid_p[nk], mid_p[k]))
    connect_quad_ring(quads, mid_p, knk_p)
    connect_quad_ring(quads, knk_p, web_p)

    # Thumb + Thenar CMC articulation (in v29, 1st metacarpal + thenar abducts & extends when HandOpen=1!)
    thumb_sock = (carpal_p[2], carpal_p[3], mid_p[3], mid_p[2])
    th_c0 = np.mean([verts[vi] for vi in thumb_sock], axis=0)
    if is_v28 or not is_open:
        t_mc = t_palm * 0.77 - v_palm * (0.44 if is_v28 else 0.46) - u_palm * (
            0.45 if is_v28 else 0.43
        )
    else:
        t_mc = t_palm * 0.72 - v_palm * 0.63 - u_palm * 0.22
    t_mc /= max(float(np.linalg.norm(t_mc)), 1e-9)

    e1_mc = u_palm - float(np.dot(u_palm, t_mc)) * t_mc
    e1_mc /= max(float(np.linalg.norm(e1_mc)), 1e-9)
    e2_mc = t_palm - float(np.dot(t_palm, t_mc)) * t_mc
    e2_mc -= float(np.dot(e2_mc, e1_mc)) * e1_mc
    e2_mc /= max(float(np.linalg.norm(e2_mc)), 1e-9)

    th_signs = ((+1.0, -1.0), (-1.0, -1.0), (-1.0, +1.0), (+1.0, +1.0))
    mc_b_c = (
        th_c0
        + t_mc * (0.0150 * len_scale)
        - v_palm * ((0.0022 if (not is_v28 and is_open) else 0.0014) * scale)
        - u_palm * ((0.0002 if (not is_v28 and is_open) else 0.0008) * scale)
    )
    mc_belly: list[int] = []
    for vi, (s1, s2) in zip(thumb_sock, th_signs, strict=True):
        p_ell = mc_b_c + e1_mc * (0.0068 * scale * s1) + e2_mc * (0.0074 * scale * s2)
        pt = (
            0.30 * (verts[vi] - v_palm * (0.0010 * scale) + t_mc * (0.0085 * len_scale))
            + 0.70 * p_ell
        )
        mc_belly.append(len(verts))
        verts.append(pt)
    connect_quad_ring(quads, list(thumb_sock), mc_belly)

    mc_k_c = th_c0 + t_mc * (0.0245 * len_scale) - v_palm * (
        (0.0016 if (not is_v28 and is_open) else 0.0008) * scale
    )
    mc_knk: list[int] = []
    for s1, s2 in th_signs:
        pt = mc_k_c + e1_mc * (0.0058 * scale * s1) + e2_mc * (0.0063 * scale * s2)
        mc_knk.append(len(verts))
        verts.append(pt)
    connect_quad_ring(quads, mc_belly, mc_knk)

    if is_v28:
        t_thumb = (
            t_palm * 0.90 - v_palm * 0.36 - u_palm * 0.16
            if is_open
            else t_palm * 0.94 - v_palm * 0.21 - u_palm * 0.25
        )
    else:
        t_thumb = (
            t_palm * 0.84 - v_palm * 0.52 - u_palm * 0.10
            if is_open
            else t_palm * 0.92 - v_palm * 0.22 - u_palm * 0.31
        )
    t_thumb /= max(float(np.linalg.norm(t_thumb)), 1e-9)
    e1_th = u_palm - float(np.dot(u_palm, t_thumb)) * t_thumb
    e1_th /= max(float(np.linalg.norm(e1_th)), 1e-9)
    e2_th = t_palm - float(np.dot(t_palm, t_thumb)) * t_thumb
    e2_th -= float(np.dot(e2_th, e1_th)) * e1_th
    e2_th /= max(float(np.linalg.norm(e2_th)), 1e-9)

    th_curl_target = v_palm * 0.80 - u_palm * 0.60
    th_curl_target /= max(float(np.linalg.norm(th_curl_target)), 1e-9)
    _extrude_articulated_finger(
        verts,
        quads,
        (mc_knk[0], mc_knk[1], mc_knk[2], mc_knk[3]),
        axis=t_thumb,
        e1_dors=e1_th,
        e2_lat=e2_th,
        curl_target_dir=th_curl_target,
        length=0.0320 * len_scale,
        half_w=0.0056 * scale,
        half_t=0.0051 * scale,
        curl_angles_deg=(
            ((2.0, 2.5, -2.0) if is_open else (7.5, 6.0, -2.5))
            if is_v28
            else ((1.5, 2.0, -3.5) if is_open else (11.0, 14.0, -2.0))
        ),
        splay_rad=0.0,
        pad_roll_rad=math.radians(22.0 if is_open else 30.0),
        is_v28=is_v28,
    )

    # 4 Fingers along non-collinear, unequal-height MCP arch
    if is_v28:
        splay_sc = 1.48 if is_open else 1.00
        curl_sc = 0.22 if is_open else 1.00
        finger_specs = [
            (
                (web_p[2], web_p[3], web_p[4], web_p[1]),
                0.0520 * len_scale,
                0.0052 * scale,
                0.0048 * scale,
                (9.5 * curl_sc, 15.5 * curl_sc, 8.5 * curl_sc),
                -0.126 * splay_sc,
                +0.0004,
                math.radians(-5.0),
            ),
            (
                (web_p[1], web_p[4], web_p[5], web_p[0]),
                0.0580 * len_scale,
                0.0055 * scale,
                0.0051 * scale,
                (12.0 * curl_sc, 19.0 * curl_sc, 10.5 * curl_sc),
                -0.022 * splay_sc,
                +0.0042,
                0.0,
            ),
            (
                (web_p[0], web_p[5], web_p[6], web_p[9]),
                0.0540 * len_scale,
                0.0051 * scale,
                0.0047 * scale,
                (14.5 * curl_sc, 23.0 * curl_sc, 12.5 * curl_sc),
                +0.064 * splay_sc,
                -0.0014,
                math.radians(+4.0),
            ),
            (
                (web_p[9], web_p[6], web_p[7], web_p[8]),
                0.0430 * len_scale,
                0.0044 * scale,
                0.0040 * scale,
                (17.0 * curl_sc, 26.5 * curl_sc, 14.5 * curl_sc),
                +0.160 * splay_sc,
                -0.0032,
                math.radians(+8.0),
            ),
        ]
    else:
        curl_sc = 0.14 if is_open else 1.00
        splays = (
            (-0.180, -0.036, +0.092, +0.218)
            if is_open
            else (-0.048, -0.008, +0.028, +0.072)
        )
        finger_specs = [
            (
                (web_p[2], web_p[3], web_p[4], web_p[1]),
                0.0525 * len_scale,
                0.0051 * scale,
                0.0047 * scale,
                (13.0 * curl_sc, 22.0 * curl_sc, 11.0 * curl_sc),
                splays[0],
                +0.0006,
                math.radians(-6.0),
            ),
            (
                (web_p[1], web_p[4], web_p[5], web_p[0]),
                0.0585 * len_scale,
                0.0054 * scale,
                0.0050 * scale,
                (16.0 * curl_sc, 26.0 * curl_sc, 13.0 * curl_sc),
                splays[1],
                +0.0046,
                0.0,
            ),
            (
                (web_p[0], web_p[5], web_p[6], web_p[9]),
                0.0545 * len_scale,
                0.0050 * scale,
                0.0046 * scale,
                (19.0 * curl_sc, 30.0 * curl_sc, 15.0 * curl_sc),
                splays[2],
                -0.0018,
                math.radians(+5.0),
            ),
            (
                (web_p[9], web_p[6], web_p[7], web_p[8]),
                0.0435 * len_scale,
                0.0043 * scale,
                0.0039 * scale,
                (22.5 * curl_sc, 34.0 * curl_sc, 17.5 * curl_sc),
                splays[3],
                -0.0040,
                math.radians(+10.0),
            ),
        ]

    for slot, flen, hw, ht, curls, splay, mcp_stagger, roll_r in finger_specs:
        fc = np.mean([verts[vi] for vi in slot], axis=0)
        f_dir = t_palm + v_palm * splay
        f_dir /= max(float(np.linalg.norm(f_dir)), 1e-9)
        root_ring: list[int] = []
        for k_s, vi in enumerate(slot):
            is_dors = k_s in (0, 3)
            d_step = max(
                0.0022 if is_dors else 0.0034,
                (0.0030 if is_dors else 0.0044) + mcp_stagger,
            )
            blend = 0.84 if is_v28 else 0.81
            pt = verts[vi] * blend + fc * (1.0 - blend) + f_dir * (d_step * len_scale)
            root_ring.append(len(verts))
            verts.append(pt)
        connect_quad_ring(quads, list(slot), root_ring)

        _extrude_articulated_finger(
            verts,
            quads,
            (root_ring[0], root_ring[1], root_ring[2], root_ring[3]),
            axis=t_palm,
            e1_dors=u_palm,
            e2_lat=v_palm,
            curl_target_dir=-u_palm,
            length=flen,
            half_w=hw,
            half_t=ht,
            curl_angles_deg=curls,
            splay_rad=splay,
            pad_roll_rad=roll_r,
            is_v28=is_v28,
        )
