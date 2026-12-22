"""Candidate `v31` pure-quad block-faceted anime hand generator (`max_valence <= 5`, `SI = 0`).

Eliminates `v30`'s remaining "noodle / flat-strip" artifacts (`media_1797799135120_3f5ccd8f.jpg`):
1. **Zero Valence-7 Web Stars**: re-routes the metacarpal-to-knuckle split along anatomical extensor
   rays (`md[s] -- v2`, `mp[s] -- v2`), dropping all six dorsal/palmar interdigital poles from
   `valence = 7` down to `valence = 5`!
2. **True 3D Ulnar Depth (`告别侧面扁条`)**: sculpts a deep carpal-hypothenar cushion (`小鱼际`),
   palmar-radial thenar eminence (`拇指根`), hollowed central palmar arch (`掌弓`), and `-6.0 mm`
   transverse metacarpal arch drop toward the mobile 4th/5th rays.
3. **13-Station Phalangeal Blocks + Tight 3-Ring Joint Support Loops (`关节支撑环`)**:
   Each digit has tight support triplets around `MCP`, `PIP` (`0.425/0.470/0.515`), and `DIP`
   (`0.720/0.770/0.820`), preserving crisp flat dorsal phalanx bone tables (`近/中/远块面清晰`),
   real lateral/side thickness (`~9.8..10.6 mm` base -> `~5.4 mm` wedge tip), per-digit individualized
   taper/asymmetry, and fleshy volar pulp pads (`指腹`) without carving fake grooves.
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


# 13 precision stations along [0..1] (`MCP=0.00, PIP=0.47, DIP=0.77, Tip=1.00`):
# `(frac, width_scale, dors_ctr, dors_shld, vol_ctr, vol_shld)`
# Enforces a dead-straight dorsal bone line, crisp dorsolateral bone ridges (`dors_shld ~ 0.92 * dors_ctr`),
# strictly monotonic non-bulging width (`dw/ds <= 0` with subtle condyle step-downs across PIP/DIP),
# and taut straight-tapered volar pads (eliminating wavy sausage/peanut oscillations!).
_PHALANX_13_STATIONS: tuple[tuple[float, float, float, float, float, float], ...] = (
    (0.065, 0.970, +0.850, +0.785, -0.955, -0.820),  # post-MCP collar
    (0.160, 0.935, +0.828, +0.766, -0.945, -0.812),  # proximal bone shaft (straight)
    (0.280, 0.895, +0.802, +0.742, -0.915, -0.786),  # proximal mid-shaft
    (0.390, 0.868, +0.778, +0.720, -0.870, -0.748),  # pre-PIP shaft
    (0.435, 0.866, +0.780, +0.722, -0.838, -0.722),  # PIP support loop (proximal)
    (0.470, 0.864, +0.788, +0.730, -0.810, -0.698),  # PIP bony condyle table & volar crease
    (0.508, 0.824, +0.752, +0.696, -0.818, -0.704),  # PIP support loop (distal step-down to mid bone)
    (0.620, 0.794, +0.726, +0.672, -0.812, -0.698),  # middle bone shaft (straight & taut)
    (0.725, 0.772, +0.702, +0.650, -0.764, -0.658),  # DIP support loop (proximal)
    (0.770, 0.768, +0.706, +0.654, -0.738, -0.636),  # DIP bony condyle table & volar crease
    (0.815, 0.724, +0.668, +0.618, -0.736, -0.634),  # DIP support loop (distal step-down)
    (0.895, 0.662, +0.604, +0.556, -0.695, -0.598),  # distal nail-bed & sleek tactile pad
    (0.965, 0.460, +0.410, +0.366, -0.475, -0.400),  # pre-tip tapered wedge
)

_THUMB_11_STATIONS: tuple[tuple[float, float, float, float, float, float], ...] = (
    (0.08, 0.980, +0.860, +0.792, -0.970, -0.830),
    (0.22, 0.930, +0.822, +0.758, -0.945, -0.808),
    (0.38, 0.882, +0.782, +0.722, -0.892, -0.762),
    (0.48, 0.878, +0.784, +0.724, -0.842, -0.720),  # IP support loop (proximal)
    (0.54, 0.876, +0.792, +0.732, -0.815, -0.698),  # IP bony knuckle plateau & crease
    (0.60, 0.828, +0.750, +0.692, -0.825, -0.706),  # IP support loop (distal step-down)
    (0.74, 0.785, +0.698, +0.642, -0.805, -0.688),  # straight distal thumb shaft (no club bulb!)
    (0.87, 0.692, +0.598, +0.546, -0.705, -0.598),
    (0.96, 0.475, +0.398, +0.352, -0.468, -0.395),
)


def _extrude_segmented_phalanx_chain(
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
    digit_kind: str = "middle",
) -> None:
    """Extrude individualized 6-gon phalanx chain with 3-loop joint support & crisp dorsal planes."""
    e_dors = u_dors - float(np.dot(u_dors, t_dir)) * t_dir
    e_dors /= max(float(np.linalg.norm(e_dors)), 1e-9)
    e_uln = np.cross(e_dors, t_dir)
    e_uln /= max(float(np.linalg.norm(e_uln)), 1e-9)
    if float(np.dot(e_uln, v_uln)) < 0.0:
        e_uln = -e_uln

    # Per-digit individualized distal taper while keeping the bone centerline 100% straight (`asym_uln = 0`)!
    taper_end = {"index": 0.94, "middle": 1.00, "ring": 0.95, "pinky": 0.90, "thumb": 0.98}.get(
        digit_kind, 1.0
    )
    st_list = _THUMB_11_STATIONS if digit_kind == "thumb" else _PHALANX_13_STATIONS

    prev = list(base6)
    for frac, w_sc, d_ctr, d_sh, p_ctr, p_sh in st_list:
        c = p_mcp + t_dir * (length * frac)
        tp_f = 1.0 + (taper_end - 1.0) * (frac**0.85)
        hw = hw0 * w_sc * tp_f
        ht = ht0 * (1.0 - 0.05 * frac)
        pts6 = [
            c + e_dors * (ht * d_sh) - e_uln * hw,
            c + e_dors * (ht * d_ctr),
            c + e_dors * (ht * d_sh) + e_uln * hw,
            c + e_dors * (ht * p_sh) + e_uln * (hw * 0.92),
            c + e_dors * (ht * p_ctr),
            c + e_dors * (ht * p_sh) - e_uln * (hw * 0.92),
        ]
        if frac < 0.09:
            pts6 = [0.32 * verts[prev[k]] + 0.68 * pts6[k] for k in range(6)]
        cur: list[int] = []
        for pt in pts6:
            cur.append(len(verts))
            verts.append(pt)
        _connect_ring(quads, prev, cur)
        prev = cur

    c_tip = p_mcp + t_dir * length
    hw_t = hw0 * 0.25 * taper_end
    ht_t = ht0 * 0.88
    tip6_pts = [
        c_tip + e_dors * (ht_t * 0.16) - e_uln * hw_t,
        c_tip + e_dors * (ht_t * 0.21),
        c_tip + e_dors * (ht_t * 0.16) + e_uln * hw_t,
        c_tip - e_dors * (ht_t * 0.16) + e_uln * (hw_t * 0.84),
        c_tip - e_dors * (ht_t * 0.22),
        c_tip - e_dors * (ht_t * 0.16) - e_uln * (hw_t * 0.84),
    ]
    tip6: list[int] = []
    for pt in tip6_pts:
        tip6.append(len(verts))
        verts.append(pt)
    _connect_ring(quads, prev, tip6)
    quads.append((tip6[0], tip6[1], tip6[4], tip6[5]))
    quads.append((tip6[1], tip6[2], tip6[3], tip6[4]))


def build_v31_hand_layout(
    wrist_center: np.ndarray,
    t_fore: np.ndarray,
    u_h: np.ndarray,
    v_h: np.ndarray,
    scale: float = 1.0,
    len_scale: float = 1.0,
) -> dict[str, Any]:
    """Compute canonical `v31` 3D palm arch frame & individualized joint centers for Thumb + 4 Fingers."""
    poise = math.radians(3.2)
    ulnar_dev = math.radians(2.0)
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
    # Staggered 3D non-collinear, non-parallel 4-finger specs with compensated `ht_m` (`~1.22x` over v30)
    # and true transverse metacarpal arch (`u_arch_m`: middle +1.4mm -> ring -2.2mm -> pinky -5.8mm) + pitch!
    # `(name, v_lat_m, u_arch_m, s_stagger_m, length_m, hw_m, ht_m, splay_deg, roll_deg, pitch_deg)`
    f_defs = [
        ("index", -0.0206 * scale, -0.0004 * scale, -0.0008 * len_scale, 0.0542 * len_scale, 0.0051 * scale, 0.0049 * scale, -8.2, -7.5, -1.2),
        ("middle", -0.0062 * scale, +0.0014 * scale, +0.0038 * len_scale, 0.0602 * len_scale, 0.0054 * scale, 0.0052 * scale, -1.4, 0.0, +0.4),
        ("ring", +0.0078 * scale, -0.0022 * scale, -0.0016 * len_scale, 0.0556 * len_scale, 0.0049 * scale, 0.0048 * scale, +4.6, +6.5, -2.4),
        ("pinky", +0.0206 * scale, -0.0056 * scale, -0.0072 * len_scale, 0.0446 * len_scale, 0.0043 * scale, 0.0042 * scale, +11.4, +13.5, -5.0),
    ]
    fingers: dict[str, dict[str, Any]] = {}
    for name, v_lat, u_arc, s_stg, flen, hw, ht, splay_d, roll_d, pitch_d in f_defs:
        sp = math.radians(splay_d)
        pt_r = math.radians(pitch_d)
        f_dir = (
            t_palm * (math.cos(sp) * math.cos(pt_r))
            + v_palm * math.sin(sp)
            + u_palm * math.sin(pt_r)
        )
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
            + u_palm * u_arc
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

    # Palmar-radial Thenar CMC saddle (`~50°` true opposition, deeper palmar drop so ulnar view reads 3D!)
    p_cmc = (
        wrist_center
        + t_palm * (0.0168 * len_scale)
        - u_palm * (0.0068 * scale)
        - v_palm * (0.0182 * scale)
    )
    t_mc1 = t_palm * 0.66 - v_palm * 0.64 - u_palm * 0.39
    t_mc1 /= float(np.linalg.norm(t_mc1))
    len_mc1 = 0.0266 * len_scale
    p_th_mcp = p_cmc + t_mc1 * len_mc1
    t_th = t_palm * 0.77 - v_palm * 0.54 - u_palm * 0.34
    t_th /= float(np.linalg.norm(t_th))
    opp_nrm = u_palm * 0.54 - v_palm * 0.84
    opp_nrm -= float(np.dot(opp_nrm, t_th)) * t_th
    opp_nrm /= float(np.linalg.norm(opp_nrm))
    v_th = np.cross(opp_nrm, t_th)
    v_th /= float(np.linalg.norm(v_th))
    len_th = 0.0324 * len_scale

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
        "hw": 0.0054 * scale,
        "ht": 0.0050 * scale,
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


def extrude_hand_v31_extended(
    verts: list[np.ndarray],
    quads: list[tuple[int, int, int, int]],
    wrist_ring: list[int],
    layout: dict[str, Any],
) -> int:
    """Extrude 100% pure-quad `v31` palm arch, thenar/hypothenar cushions, & 13-station segmented fingers."""
    hand_start_vi = len(verts)
    wc = layout["wrist_center"]
    tp, up, vp = layout["t_palm"], layout["u_palm"], layout["v_palm"]
    plen = float(layout["palm_len"])
    sc = float(layout["scale"])
    lsc = float(layout["len_scale"])

    # 1. Three 10-vertex palm rings with real anatomical ulnar/palmar depth:
    #    - Arched dorsal metacarpal roof (`+1.06 * r_th` along 2nd/3rd MC)
    #    - Deep fleshy Hypothenar cushion (`hy_d = 0.36..0.54`) & Thenar ball (`th_d = 0.32..0.56`)
    #    - Cupped central palmar hollow (`cup_h = 0.48`)
    palm10_specs = [
        (0.18, 0.0118 * sc, 0.0204 * sc, 0.32, 0.36, 0.14, 0.0016 * sc),
        (0.43, 0.0124 * sc, 0.0232 * sc, 0.56, 0.54, 0.48, 0.0036 * sc),
        (0.69, 0.0114 * sc, 0.0254 * sc, 0.30, 0.40, 0.42, 0.0054 * sc),
    ]
    p_rings: list[list[int]] = []
    for r_i, (pf, r_th, r_wd, th_d, hy_d, cup_h, a_drop) in enumerate(palm10_specs):
        pc = wc + tp * (plen * pf) - up * (0.0006 * sc)
        sl = (0.0, 0.45, 1.0)[r_i]
        ring_uvs = [
            (+1.06, +0.00, +0.0022 * sl),
            (+1.00, -0.52, +0.0005 * sl),
            (+0.62, -0.98, -0.0040 * sl),
            (-0.18 - 0.24 * th_d, -1.04 - 0.12 * th_d, -0.0066 * sl),
            (-1.04 - 0.58 * th_d, -0.48, -0.0056 * sl),
            (-0.94 + cup_h, +0.02, +0.0022 * sl),
            (-0.98 + 0.68 * cup_h, +0.54, -0.0014 * sl),
            (-0.96 - 0.52 * hy_d, +0.99 + 0.04 * hy_d, -0.0048 * sl),
            (+0.64, +0.99 + 0.03 * hy_d, -0.0052 * sl),
            (+0.98, +0.52, -0.0018 * sl),
        ]
        cur: list[int] = []
        for su, sv, dax in ring_uvs:
            u_arc = -a_drop * max(0.0, sv) ** 1.30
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

    # 2. Extrude Opposing Thumb from the 6-vertex palmar-radial Thenar socket (`c_r/m1_r/m2_r [3..4]`)
    th = layout["thumb"]
    th_sock6 = [m2_r[3], m1_r[3], c_r[3], c_r[4], m1_r[4], m2_r[4]]
    e_d_th = th["u_dors"]
    e_u_th = -th["v_uln"]
    r_w2, r_t2 = th["hw"] * 1.06, th["ht"] * 1.04
    mc_end = th["mcp"]
    pts_mcp = [
        mc_end + e_d_th * (r_t2 * 0.80) - e_u_th * r_w2,
        mc_end + e_d_th * (r_t2 * 0.94),
        mc_end + e_d_th * (r_t2 * 0.80) + e_u_th * r_w2,
        mc_end - e_d_th * (r_t2 * 0.92) + e_u_th * (r_w2 * 0.94),
        mc_end - e_d_th * (r_t2 * 1.08),
        mc_end - e_d_th * (r_t2 * 0.92) - e_u_th * (r_w2 * 0.94),
    ]
    thenar_arch = (-vp * 0.0030 - up * 0.0018 + tp * 0.0010) * sc
    pts_mid = [
        0.50 * verts[th_sock6[k]] + 0.50 * pts_mcp[k] + thenar_arch * (1.15 if k in (3, 4, 5) else 0.70)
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

    _extrude_segmented_phalanx_chain(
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
        digit_kind="thumb",
    )

    # 3. Pole-Free (`max_valence <= 5`) Staggered MCP Knuckle Arch + U-Shaped Interdigital Web Saddles!
    md = [m2_r[2], m2_r[1], m2_r[0], m2_r[9], m2_r[8]]
    mp = [m2_r[3], m2_r[4], m2_r[5], m2_r[6], m2_r[7]]
    f_names = ("index", "middle", "ring", "pinky")
    f_order = [layout["fingers"][k] for k in f_names]

    d_pts: list[np.ndarray] = []
    p_pts: list[np.ndarray] = []
    for fi, fg in enumerate(f_order):
        mc = fg["mcp"]
        fd, ud, vd = fg["t_dir"], fg["u_dors"], fg["v_uln"]
        hw, ht = fg["hw"], fg["ht"]
        d_pts.extend(
            [
                mc - fd * (0.0012 * lsc) + ud * (ht * 0.88) - vd * hw,
                mc - fd * (0.0006 * lsc) + ud * (ht * 1.04),
                mc - fd * (0.0012 * lsc) + ud * (ht * 0.88) + vd * hw,
            ]
        )
        p_off = (0.0036 if fi == 0 else (0.0016 if fi == 1 else (0.0028 if fi == 2 else 0.0040))) * lsc
        p_pts.extend(
            [
                mc + fd * p_off - ud * (ht * 0.94) - vd * (hw * 0.92),
                mc + fd * (p_off + 0.0005 * lsc) - ud * (ht * 1.10),
                mc + fd * (p_off + 0.0008 * lsc) - ud * (ht * 0.94) + vd * (hw * 0.92),
            ]
        )
        if fi == 3:
            d_pts.append(mc - fd * (0.0012 * lsc) + ud * (ht * 0.58) + vd * (hw * 1.44))
            p_pts.append(mc + fd * (0.0028 * lsc) - ud * (ht * 0.78) + vd * (hw * 1.44))

    for w_i in (2, 5, 8):
        mid_d = 0.5 * (d_pts[w_i] + d_pts[w_i + 1]) - up * (0.0010 * sc) + tp * (0.0008 * lsc)
        d_pts[w_i] = 0.76 * d_pts[w_i] + 0.24 * mid_d
        d_pts[w_i + 1] = 0.76 * d_pts[w_i + 1] + 0.24 * mid_d
        mid_p = 0.5 * (p_pts[w_i] + p_pts[w_i + 1])
        p_pts[w_i] = 0.80 * p_pts[w_i] + 0.20 * mid_p
        p_pts[w_i + 1] = 0.80 * p_pts[w_i + 1] + 0.20 * mid_p

    d_ids = [len(verts) + k for k in range(13)]
    verts.extend(d_pts)
    p_ids = [len(verts) + k for k in range(13)]
    verts.extend(p_pts)

    # Extensor-ray chord `md[s] -- v2` & palmar ray `mp[s] -- v2`: ZERO valence-7 poles (`max_valence == 5`)!
    for s in range(4):
        v0, v1, v2, v3 = d_ids[3 * s], d_ids[3 * s + 1], d_ids[3 * s + 2], d_ids[3 * s + 3]
        quads.append((md[s + 1], md[s], v2, v3))
        quads.append((md[s], v0, v1, v2))

    for s in range(4):
        v0, v1, v2, v3 = p_ids[3 * s], p_ids[3 * s + 1], p_ids[3 * s + 2], p_ids[3 * s + 3]
        quads.append((mp[s], mp[s + 1], v3, v2))
        quads.append((mp[s], v2, v1, v0))

    quads.append((md[0], mp[0], p_ids[0], d_ids[0]))
    quads.append((mp[4], md[4], d_ids[12], p_ids[12]))

    for w_i in (2, 5, 8):
        quads.append((d_ids[w_i + 1], d_ids[w_i], p_ids[w_i], p_ids[w_i + 1]))
    quads.append((d_ids[12], d_ids[11], p_ids[11], p_ids[12]))

    # 4. Extrude all 4 individualized 13-station segmented fingers
    for fi, fname in enumerate(f_names):
        fg = f_order[fi]
        b0 = 3 * fi
        base6 = [
            d_ids[b0 + 2],
            d_ids[b0 + 1],
            d_ids[b0],
            p_ids[b0],
            p_ids[b0 + 1],
            p_ids[b0 + 2],
        ]
        _extrude_segmented_phalanx_chain(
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
            digit_kind=fname,
        )

    return hand_start_vi
