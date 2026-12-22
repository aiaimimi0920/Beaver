"""Candidate `v30` pure-quad anti-noodle anime hand generator.

Builds a 100% manifold, zero-self-intersection (`SI = 0`) pure-quad hand in canonical extended
reference (`Open = 1.0`), ready for exact 15-joint phalangeal articulation (`body_hand_rig_v30.py`):
- Carpal heel (`掌根`) seats onto the `37.0 x 22.6 mm` wrist and flares gracefully to the `~50.6 mm`
  4-metacarpal knuckle arch (avoiding `v29`'s narrow `45.5 mm` palm AND avoiding a boxy paddle).
- Distinct Thenar ball (`拇指球`), Hypothenar cushion (`小指侧掌垫`), and cupped central palm arch (`掌弓`).
- Thumb extrudes smoothly outward from a 6-gon palmar-radial Thenar socket centered on `M1` in `~48°`
  true opposition (`单独做对掌方向`), forming a supple U-arched purlicue (`虎口`) with zero crease pinch.
- Index..Pinky sit on a staggered, non-collinear, non-parallel 3D MCP arch separated by dedicated
  4-vertex sloped interdigital web saddle quads (`指蹼`, preventing sharp V-tears when open).
- Every digit uses a 6-gon x 9-station phalangeal profile: flat-arched dorsal plane (`指背略平`),
  segmented volar pulp pads (`指腹有肉垫`), subtle MCP/PIP/DIP joint inflections, and a sleek
  flattened rounded-wedge fingertip (`略扁的圆楔`) — readable in pure untextured white clay.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np


def _connect_ring(
    quads: list[tuple[int, int, int, int]], prev_r: list[int], cur_r: list[int]
) -> None:
    m = len(prev_r)
    for k in range(m):
        nk = (k + 1) % m
        quads.append((prev_r[k], prev_r[nk], cur_r[nk], cur_r[k]))


def _extrude_6gon_phalanx_chain(
    verts: list[np.ndarray],
    quads: list[tuple[int, int, int, int]],
    base6: list[int],
    p_mcp: np.ndarray,
    t_dir: np.ndarray,
    u_dors: np.ndarray,
    v_uln: np.ndarray,
    length: float,
    hw0: float,
    ht0: float,
) -> None:
    """Extrude a 9-station 6-gon `[d0, d1, d2, p2, p1, p0]` finger with flat dorsum, volar pads & wedge tip."""
    e_dors = u_dors - float(np.dot(u_dors, t_dir)) * t_dir
    e_dors /= max(float(np.linalg.norm(e_dors)), 1e-9)
    e_uln = np.cross(e_dors, t_dir)
    e_uln /= max(float(np.linalg.norm(e_uln)), 1e-9)
    if float(np.dot(e_uln, v_uln)) < 0.0:
        e_uln = -e_uln

    # 9 stations along [0..1] (MCP=0.00, PIP=0.47, DIP=0.77, Tip=1.00):
    # `(frac, width_scale, dors_top, dors_shld, vol_pulp_ctr, vol_shld)`
    # - `dors_top` vs `dors_shld` has a low `0.06` crown -> clean flat-arched dorsal phalanx table (`指背略平`)
    # - Subtle breadth & dorsal inflection at PIP (`0.47`) and DIP (`0.77`) + tucked volar creases
    # - Three distinct fleshy volar pads (`0.24`, `0.64`, `0.88`) + sleek flattened rounded-wedge tip (`1.00`)
    stations = [
        (0.12, 0.98, +0.82, +0.74, -1.00, -0.80),  # post-web base neck (strictly distal to palmar rim on all 4 fingers!)
        (0.26, 0.90, +0.78, +0.71, -1.24, -0.92),  # proximal phalanx volar pulp pad
        (0.38, 0.85, +0.75, +0.68, -0.92, -0.76),  # pre-PIP shaft waist
        (0.47, 0.91, +0.85, +0.75, -0.82, -0.70),  # PIP joint (subtle breadth + dorsal inflection + volar tuck)
        (0.56, 0.81, +0.74, +0.67, -0.90, -0.74),  # post-PIP neck
        (0.65, 0.79, +0.72, +0.65, -1.16, -0.86),  # middle phalanx volar pulp pad
        (0.77, 0.81, +0.77, +0.68, -0.78, -0.66),  # DIP joint (subtle inflection + volar crease tuck)
        (0.88, 0.70, +0.62, +0.54, -1.04, -0.78),  # distal tactile fingertip pad
        (0.96, 0.50, +0.38, +0.32, -0.60, -0.46),  # pre-tip rounded wedge taper
    ]

    prev = list(base6)
    for frac, w_sc, d_ctr, d_sh, p_ctr, p_sh in stations:
        c = p_mcp + t_dir * (length * frac)
        hw = hw0 * w_sc
        pts6 = [
            c + e_dors * (ht0 * d_sh) - e_uln * hw,
            c + e_dors * (ht0 * d_ctr),
            c + e_dors * (ht0 * d_sh) + e_uln * hw,
            c + e_dors * (ht0 * p_sh) + e_uln * (hw * 0.90),
            c + e_dors * (ht0 * p_ctr),
            c + e_dors * (ht0 * p_sh) - e_uln * (hw * 0.90),
        ]
        if frac < 0.12:
            pts6 = [0.25 * verts[prev[k]] + 0.75 * pts6[k] for k in range(6)]
        cur: list[int] = []
        for pt in pts6:
            cur.append(len(verts))
            verts.append(pt)
        _connect_ring(quads, prev, cur)
        prev = cur

    # Sleek flattened rounded-wedge tip (`s = 1.00`, closed by 2 pure quads sharing sagittal edge `d1-p1`)
    c_tip = p_mcp + t_dir * length
    hw_t = hw0 * 0.28
    tip6_pts = [
        c_tip + e_dors * (ht0 * 0.13) - e_uln * hw_t,
        c_tip + e_dors * (ht0 * 0.18),
        c_tip + e_dors * (ht0 * 0.13) + e_uln * hw_t,
        c_tip - e_dors * (ht0 * 0.18) + e_uln * (hw_t * 0.84),
        c_tip - e_dors * (ht0 * 0.24),
        c_tip - e_dors * (ht0 * 0.18) - e_uln * (hw_t * 0.84),
    ]
    tip6: list[int] = []
    for pt in tip6_pts:
        tip6.append(len(verts))
        verts.append(pt)
    _connect_ring(quads, prev, tip6)
    quads.append((tip6[0], tip6[1], tip6[4], tip6[5]))
    quads.append((tip6[1], tip6[2], tip6[3], tip6[4]))


def build_v30_hand_layout(
    wrist_center: np.ndarray,
    t_fore: np.ndarray,
    u_h: np.ndarray,
    v_h: np.ndarray,
    scale: float = 1.0,
    len_scale: float = 1.0,
) -> dict[str, Any]:
    """Compute canonical `v30` palm frame & exact 3D joint centers/axes for Thumb + 4 Fingers."""
    poise = math.radians(2.8)
    ulnar_dev = math.radians(1.8)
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

    palm_len = 0.0468 * len_scale
    # Staggered 3D non-collinear, non-parallel 4-finger specs (in extended reference poise):
    # `(name, v_lat_m, u_arch_m, s_stagger_m, length_m, hw_m, ht_m, splay_deg, roll_deg)`
    f_defs = [
        ("index", -0.0204 * scale, -0.0010 * scale, -0.0008 * len_scale, 0.0542 * len_scale, 0.0050 * scale, 0.0045 * scale, -6.8, -6.5),
        ("middle", -0.0062 * scale, +0.0006 * scale, +0.0038 * len_scale, 0.0602 * len_scale, 0.0053 * scale, 0.0048 * scale, -1.2, 0.0),
        ("ring", +0.0076 * scale, -0.0016 * scale, -0.0014 * len_scale, 0.0556 * len_scale, 0.0049 * scale, 0.0044 * scale, +3.8, +5.5),
        ("pinky", +0.0202 * scale, -0.0044 * scale, -0.0068 * len_scale, 0.0446 * len_scale, 0.0042 * scale, 0.0038 * scale, +9.4, +11.5),
    ]
    fingers: dict[str, dict[str, Any]] = {}
    for name, v_lat, u_arc, s_stg, flen, hw, ht, splay_d, roll_d in f_defs:
        sp = math.radians(splay_d)
        f_dir = t_palm * math.cos(sp) + v_palm * math.sin(sp)
        f_dir /= float(np.linalg.norm(f_dir))
        rl = math.radians(roll_d)
        u_f = u_palm * math.cos(rl) + v_palm * math.sin(rl)
        u_f -= float(np.dot(u_f, f_dir)) * f_dir
        u_f /= float(np.linalg.norm(u_f))
        v_f = np.cross(u_f, f_dir)
        v_f /= float(np.linalg.norm(v_f))
        p_mcp = (
            wrist_center
            + t_palm * (palm_len + s_stg)
            + u_palm * (u_arc - 0.0008 * scale)
            + v_palm * v_lat
        )
        fingers[name] = {
            "mcp": p_mcp,
            "pip": p_mcp + f_dir * (flen * 0.47),
            "dip": p_mcp + f_dir * (flen * 0.77),
            "tip": p_mcp + f_dir * flen,
            "t_dir": f_dir,
            "u_dors": u_f,
            "v_uln": v_f,
            "length": flen,
            "hw": hw,
            "ht": ht,
        }

    # Thumb: seated at the palmar-radial Thenar socket (`s = 16.5 mm`) with `len_mc1 = 25.5 mm`,
    # stepping strictly outward & distally past `m2_r[3..4]` (`SI = 0`) in ~48° true opposition!
    p_cmc = (
        wrist_center
        + t_palm * (0.0170 * len_scale)
        - u_palm * (0.0058 * scale)
        - v_palm * (0.0178 * scale)
    )
    t_mc1 = t_palm * 0.67 - v_palm * 0.65 - u_palm * 0.36
    t_mc1 /= float(np.linalg.norm(t_mc1))
    len_mc1 = 0.0265 * len_scale
    p_th_mcp = p_cmc + t_mc1 * len_mc1
    t_th = t_palm * 0.78 - v_palm * 0.54 - u_palm * 0.31
    t_th /= float(np.linalg.norm(t_th))
    opp_nrm = u_palm * 0.56 - v_palm * 0.83
    opp_nrm -= float(np.dot(opp_nrm, t_th)) * t_th
    opp_nrm /= float(np.linalg.norm(opp_nrm))
    v_th = np.cross(opp_nrm, t_th)
    v_th /= float(np.linalg.norm(v_th))
    len_th = 0.0322 * len_scale

    thumb = {
        "cmc": p_cmc,
        "mcp": p_th_mcp,
        "ip": p_th_mcp + t_th * (len_th * 0.54),
        "tip": p_th_mcp + t_th * len_th,
        "t_mc1": t_mc1,
        "t_dir": t_th,
        "u_dors": opp_nrm,
        "v_uln": v_th,
        "len_mc1": len_mc1,
        "length": len_th,
        "hw": 0.0053 * scale,
        "ht": 0.0048 * scale,
    }
    return {
        "wrist_center": wrist_center,
        "t_palm": t_palm,
        "u_palm": u_palm,
        "v_palm": v_palm,
        "palm_len": palm_len,
        "scale": scale,
        "len_scale": len_scale,
        "fingers": fingers,
        "thumb": thumb,
    }


def extrude_hand_v30_extended(
    verts: list[np.ndarray],
    quads: list[tuple[int, int, int, int]],
    wrist_ring: list[int],
    layout: dict[str, Any],
) -> int:
    """Extrude the 100% pure-quad `v30` palm, opposing thumb, sloped webs, and 4 segmented 6-gon fingers."""
    hand_start_vi = len(verts)
    wc = layout["wrist_center"]
    tp, up, vp = layout["t_palm"], layout["u_palm"], layout["v_palm"]
    plen = float(layout["palm_len"])
    sc = float(layout["scale"])
    lsc = float(layout["len_scale"])

    # 1. Three 10-vertex palm rings flaring gracefully from Carpal Heel (`19.6 mm` half-w) to Distal Palm (`23.8 mm` half-w)
    palm10_specs = [
        # (pf, r_thick, r_wide, thenar_drop, hypoth_drop, cup_hollow, arch_drop)
        (0.19, 0.0108 * sc, 0.0202 * sc, 0.24, 0.20, 0.10, 0.0012 * sc),
        (0.43, 0.0108 * sc, 0.0228 * sc, 0.46, 0.32, 0.44, 0.0028 * sc),
        (0.68, 0.0098 * sc, 0.0252 * sc, 0.22, 0.24, 0.36, 0.0042 * sc),
    ]
    p_rings: list[list[int]] = []
    for r_i, (pf, r_th, r_wd, th_d, hy_d, cup_h, a_drop) in enumerate(palm10_specs):
        pc = wc + tp * (plen * pf) - up * (0.0008 * sc)
        sl = (0.0, 0.45, 1.0)[r_i]
        ring_uvs = [
            (+1.00, +0.00, +0.0020 * sl),
            (+0.96, -0.52, +0.0004 * sl),
            (+0.58, -0.98, -0.0042 * sl),
            (-0.16 - 0.22 * th_d, -1.04 - 0.12 * th_d, -0.0068 * sl),
            (-1.02 - 0.56 * th_d, -0.48, -0.0058 * sl),
            (-0.96 + cup_h, +0.02, +0.0022 * sl),
            (-0.98 + 0.70 * cup_h, +0.54, -0.0014 * sl),
            (-0.88 - 0.44 * hy_d, +0.98 + 0.04 * hy_d, -0.0046 * sl),
            (+0.62, +0.98 + 0.02 * hy_d, -0.0050 * sl),
            (+0.94, +0.52, -0.0018 * sl),
        ]
        cur: list[int] = []
        for su, sv, dax in ring_uvs:
            u_arc = -a_drop * max(0.0, sv) ** 1.35
            pt = pc + tp * (dax * lsc) + up * (r_th * su + u_arc) + vp * (r_wd * sv)
            cur.append(len(verts))
            verts.append(pt)
        p_rings.append(cur)

    c_r, m1_r, m2_r = p_rings
    _connect_ring(quads, wrist_ring, c_r)
    for ra, rb in ((c_r, m1_r), (m1_r, m2_r)):
        for k in range(10):
            if k == 3:
                continue
            nk = (k + 1) % 10
            quads.append((ra[k], ra[nk], rb[nk], rb[k]))

    # 2. Extrude Opposing Thumb from the 6-vertex palmar-radial Thenar socket (`SI = 0`, convex loft)!
    th = layout["thumb"]
    th_sock6 = [m2_r[3], m1_r[3], c_r[3], c_r[4], m1_r[4], m2_r[4]]
    e_d_th = th["u_dors"]
    e_u_th = -th["v_uln"]
    r_w2, r_t2 = th["hw"] * 1.04, th["ht"] * 1.02
    mc_end = th["mcp"]
    pts_mcp = [
        mc_end + e_d_th * (r_t2 * 0.78) - e_u_th * r_w2,
        mc_end + e_d_th * (r_t2 * 0.90),
        mc_end + e_d_th * (r_t2 * 0.78) + e_u_th * r_w2,
        mc_end - e_d_th * (r_t2 * 0.88) + e_u_th * (r_w2 * 0.94),
        mc_end - e_d_th * (r_t2 * 1.00),
        mc_end - e_d_th * (r_t2 * 0.88) - e_u_th * (r_w2 * 0.94),
    ]
    thenar_arch = (-vp * 0.0042 - up * 0.0018 + tp * 0.0014) * sc
    pts_mid = [
        0.50 * verts[th_sock6[k]] + 0.50 * pts_mcp[k] + thenar_arch * (1.25 if k in (0, 3, 4, 5) else 0.80)
        for k in range(6)
    ]
    prev_th = th_sock6
    for ring_pts in (pts_mid, pts_mcp):
        cur_mc: list[int] = []
        for pt in ring_pts:
            cur_mc.append(len(verts))
            verts.append(pt)
        _connect_ring(quads, prev_th, cur_mc)
        prev_th = cur_mc

    _extrude_6gon_phalanx_chain(
        verts,
        quads,
        prev_th,
        p_mcp=th["mcp"],
        t_dir=th["t_dir"],
        u_dors=e_d_th,
        v_uln=e_u_th,
        length=th["length"],
        hw0=th["hw"],
        ht0=th["ht"],
    )

    # 3. Expand `M2` (`10` verts) into the `26`-edge Staggered MCP + Sloped Interdigital Web Rim (`D[0..12]`, `P[0..12]`)
    md = [m2_r[2], m2_r[1], m2_r[0], m2_r[9], m2_r[8]]
    mp = [m2_r[3], m2_r[4], m2_r[5], m2_r[6], m2_r[7]]
    f_order = [layout["fingers"][k] for k in ("index", "middle", "ring", "pinky")]

    d_pts: list[np.ndarray] = []
    p_pts: list[np.ndarray] = []
    for fi, fg in enumerate(f_order):
        mc = fg["mcp"]
        fd, ud, vd = fg["t_dir"], fg["u_dors"], fg["v_uln"]
        hw, ht = fg["hw"], fg["ht"]
        d_pts.extend(
            [
                mc - fd * (0.0012 * lsc) + ud * (ht * 0.84) - vd * hw,
                mc - fd * (0.0008 * lsc) + ud * (ht * 0.98),
                mc - fd * (0.0012 * lsc) + ud * (ht * 0.84) + vd * hw,
            ]
        )
        # Keep palmar rim `[P[0..12]]` smooth in `s` (`~49.5..51.5 mm`) so every `1->3` quad `(v0,v3,v2,v1)` is 100% convex!
        p_off = (0.0038 if fi == 0 else (0.0016 if fi == 1 else (0.0028 if fi == 2 else 0.0042))) * lsc
        p_pts.extend(
            [
                mc + fd * p_off - ud * (ht * 0.92) - vd * (hw * 0.92),
                mc + fd * (p_off + 0.0005 * lsc) - ud * (ht * 1.04),
                mc + fd * (p_off + 0.0008 * lsc) - ud * (ht * 0.92) + vd * (hw * 0.92),
            ]
        )
        if fi == 3:
            # Convex 13th ulnar-shoulder border vertex (`D[12], P[12]`) aligned distally with pinky base (`SI = 0`!)
            d_pts.append(mc - fd * (0.0012 * lsc) + ud * (ht * 0.56) + vd * (hw * 1.48))
            p_pts.append(mc + fd * (0.0028 * lsc) - ud * (ht * 0.72) + vd * (hw * 1.48))

    # Relax web-adjacent vertices (`D[2],D[3]`, `D[5],D[6]`, `D[8],D[9]`) into soft U-shaped valleys (`指蹼不拉尖`)
    for w_i in (2, 5, 8):
        mid_d = 0.5 * (d_pts[w_i] + d_pts[w_i + 1]) - up * (0.0008 * sc) + tp * (0.0008 * lsc)
        d_pts[w_i] = 0.76 * d_pts[w_i] + 0.24 * mid_d
        d_pts[w_i + 1] = 0.76 * d_pts[w_i + 1] + 0.24 * mid_d
        mid_p = 0.5 * (p_pts[w_i] + p_pts[w_i + 1])
        p_pts[w_i] = 0.80 * p_pts[w_i] + 0.20 * mid_p
        p_pts[w_i + 1] = 0.80 * p_pts[w_i + 1] + 0.20 * mid_p

    d_ids = [len(verts) + k for k in range(13)]
    verts.extend(d_pts)
    p_ids = [len(verts) + k for k in range(13)]
    verts.extend(p_pts)

    for s in range(4):
        v0, v1, v2, v3 = d_ids[3 * s], d_ids[3 * s + 1], d_ids[3 * s + 2], d_ids[3 * s + 3]
        quads.append((md[s + 1], md[s], v0, v3))
        quads.append((v3, v0, v1, v2))

    for s in range(4):
        v0, v1, v2, v3 = p_ids[3 * s], p_ids[3 * s + 1], p_ids[3 * s + 2], p_ids[3 * s + 3]
        quads.append((mp[s], mp[s + 1], v3, v0))
        quads.append((v0, v3, v2, v1))

    quads.append((md[0], mp[0], p_ids[0], d_ids[0]))
    quads.append((mp[4], md[4], d_ids[12], p_ids[12]))

    for w_i in (2, 5, 8):
        quads.append((d_ids[w_i + 1], d_ids[w_i], p_ids[w_i], p_ids[w_i + 1]))
    quads.append((d_ids[12], d_ids[11], p_ids[11], p_ids[12]))

    # 4. Extrude all 4 Staggered 6-Gon Segmented Fingers (`Index, Middle, Ring, Pinky`)
    for fi, fg in enumerate(f_order):
        b0 = 3 * fi
        base6 = [
            d_ids[b0 + 2],
            d_ids[b0 + 1],
            d_ids[b0],
            p_ids[b0],
            p_ids[b0 + 1],
            p_ids[b0 + 2],
        ]
        _extrude_6gon_phalanx_chain(
            verts,
            quads,
            base6,
            p_mcp=fg["mcp"],
            t_dir=fg["t_dir"],
            u_dors=fg["u_dors"],
            v_uln=-fg["v_uln"],
            length=fg["length"],
            hw0=fg["hw"],
            ht0=fg["ht"],
        )

    return hand_start_vi
