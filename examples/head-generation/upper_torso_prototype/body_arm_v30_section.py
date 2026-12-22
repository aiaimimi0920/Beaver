"""Candidate `v30` skeletal landmarks, continuous limb cross-sections, and clean bone-point relief.

Goals (preserving `v28` & `v29` untouched):
1. Eliminate `v29`'s distal-humerus bottleneck ("上臂收成细颈") and detached forearm lump ("前臂再鼓一块")
   by bridging the supracondylar brachioradialis ridge continuously across the trochlear axis (`elb_f`)
   and placing the widest forearm section right at `+16..20 mm` distal to the elbow (`s_f ~ 0.09`).
2. Seat `gh_r` cleanly beneath the lateral acromion (`acrom_z - 21 mm`) and keep the medial axillary vault
   monotonically faired so `102°` abduction unfurls cleanly without horizontal creases (`横折`) even in `skin_only`.
3. Widen the distal flat-oval wrist to `~37.0 x 22.6 mm` so the carpal heel seats onto a solid bony wrist.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np


def _sstep01(a: float, b: float, x: float) -> float:
    if abs(b - a) < 1e-9:
        return 0.0
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3.0 - 2.0 * t)


def _sstep_vec(a: float, b: float, x: np.ndarray) -> np.ndarray:
    if abs(b - a) < 1e-9:
        return np.zeros_like(x, dtype=np.float64)
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _g(val: np.ndarray, mu: float, sigma: float) -> np.ndarray:
    d = (val - mu) / max(sigma, 1e-6)
    return np.exp(-0.5 * d * d)


def v30_gh_coords(sh_w: float, acrom_z: float) -> tuple[float, float, float]:
    """Seat GH cleanly at the glenoid-deltoid center (`26 mm` below acromion roof)."""
    return (sh_w * 0.952, +0.005, acrom_z - 0.026)


def v30_arm_stations(
    r_top: float, r_mid: float, wr_sc: float, elb_f: float
) -> list[tuple[float, int, float, float, float, float]]:
    """Return `(frac, seg_mode, r_u, r_v, u_off, v_off)` for `v30` arm & forearm lofting.

    Blends `r_top -> r_mid` smoothly across `0.082..0.335` (eliminating the `-7.7 mm` single-ring
    radius cliff that caused a horizontal band when viewing `102°` abduction from Pure Side!).
    """
    return [
        (0.082, 0, r_top * 0.88, r_top * 0.93, +0.0014 * wr_sc, +0.0010 * wr_sc),
        (0.160, 0, r_top * 0.79, r_top * 0.86, +0.0006 * wr_sc, +0.0010 * wr_sc),
        (0.248, 0, r_mid * 0.90, r_mid * 0.99, -0.0004 * wr_sc, +0.0010 * wr_sc),
        (0.335, 0, r_mid * 0.86, r_mid * 0.95, -0.0004 * wr_sc, +0.0003 * wr_sc),
        # Continuous supracondylar taper (`0.412..0.510`): solid AP depth (`r_v >= 0.84`, zero thin neck!)
        (0.412, 0, r_mid * 0.845, r_mid * 0.90, +0.0001 * wr_sc, +0.0005 * wr_sc),
        (0.474, 0, r_mid * 0.84, r_mid * 0.87, +0.0006 * wr_sc, +0.0014 * wr_sc),
        (0.510, 1, r_mid * 0.84, r_mid * 0.84, +0.0008 * wr_sc, +0.0024 * wr_sc),
        (elb_f, 1, r_mid * 0.85, r_mid * 0.83, +0.0008 * wr_sc, +0.0032 * wr_sc),
        # Proximal forearm (`0.566..0.648`): widest right at `+16 mm` (`0.574`), smooth center trajectory to wrist!
        (0.566, 1, r_mid * 0.85, r_mid * 0.84, +0.0012 * wr_sc, +0.0014 * wr_sc),
        (0.596, 2, r_mid * 0.83, r_mid * 0.84, +0.0012 * wr_sc, +0.0000 * wr_sc),
        (0.648, 2, r_mid * 0.77, r_mid * 0.80, +0.0006 * wr_sc, -0.0002 * wr_sc),
        (0.720, 2, r_mid * 0.675, r_mid * 0.735, -0.0002 * wr_sc, +0.0002 * wr_sc),
        (0.802, 2, r_mid * 0.560, r_mid * 0.668, +0.0002 * wr_sc, +0.0005 * wr_sc),
        (0.886, 2, r_mid * 0.472, r_mid * 0.608, +0.0003 * wr_sc, +0.0005 * wr_sc),
        (0.955, 2, r_mid * 0.436, r_mid * 0.584, +0.0002 * wr_sc, +0.0004 * wr_sc),
        (1.000, 2, r_mid * 0.430, r_mid * 0.582, +0.0000 * wr_sc, +0.0004 * wr_sc),
    ]


def shape_arm_v30_uv(
    frac: float, ca: float, sa: float, r_u: float, r_v: float
) -> tuple[float, float]:
    """Clean anime bone-backed cross-sections without distal-humerus waisting or para-olecranon troughs."""
    du = r_u * ca
    dv = r_v * sa

    # 1. Clean concentric anime shoulder-to-humerus cone (no Popeye proximal lump, gentle underarm flatten)
    if frac < 0.25:
        w_hood = 1.0 - frac / 0.25
        if ca > 0.0:
            du += 0.0020 * w_hood * (ca**0.88)
        elif ca < -0.35:
            if abs(sa) < 0.45:
                du *= 1.0 - 0.075 * w_hood * (1.0 - abs(sa) / 0.45)
            else:
                dv += math.copysign(0.0012 * w_hood * ((abs(sa) - 0.45) / 0.55), sa)

    # 2. Continuous lateral supracondylar -> brachioradialis bridge (`0.42..0.63` ACROSS the elbow!)
    w_bridge = math.exp(-0.5 * ((frac - 0.555) / 0.088) ** 2)
    if w_bridge > 0.01:
        br_dir = max(0.0, 0.78 * ca - 0.62 * sa)
        du += 0.0019 * w_bridge * (br_dir**1.3)
        dv -= 0.0013 * w_bridge * (br_dir**1.3)

    # 3. Unified rounded-trapezoidal bony elbow (`0.50..0.58`): NO artificial para-olecranon ditch between
    #    epicondyles and olecranon (eliminates the `-46°` rolled bottom-silhouette dimple at `96°` & `104°`!)
    w_elb = math.exp(-0.5 * ((frac - 0.544) / 0.038) ** 2)
    w_epi = math.exp(-0.5 * ((frac - 0.534) / 0.038) ** 2)
    if w_elb > 0.005 or w_epi > 0.005:
        if ca > 0.32:
            du += 0.0018 * w_epi * ((ca - 0.32) / 0.68) ** 1.3
        elif ca < -0.32:
            du -= 0.0020 * w_epi * ((-ca - 0.32) / 0.68) ** 1.3
        if sa > 0.22:
            olec_arc = max(0.0, 1.0 - (ca / 0.68) ** 2)
            dv += 0.0034 * w_elb * ((sa - 0.22) / 0.78) * olec_arc
        elif sa < -0.34:
            dv += 0.0008 * w_elb * ((-sa - 0.34) / 0.66) ** 1.3

    # 4. Subtle ulnar-flexor fullness & straight subcutaneous ulnar border (`0.57..0.92`)
    w_flex = math.exp(-0.5 * ((frac - 0.625) / 0.085) ** 2)
    if w_flex > 0.01 and ca < -0.05 and sa < 0.35:
        fl_dir = max(0.0, -0.82 * ca - 0.25 * sa)
        du -= 0.0015 * w_flex * (fl_dir**1.25)

    # 5. Flat-oval bony wrist (`0.72..1.00`, ~37.0 x 22.6 mm)
    if frac >= 0.72:
        w_blade = _sstep01(0.72, 0.96, frac)
        du *= 1.0 - 0.082 * w_blade * (0.40 + 0.60 * ca * ca)
        if abs(sa) > 0.40:
            dv += math.copysign(0.0015 * w_blade * ((abs(sa) - 0.40) / 0.60), sa)
    if frac >= 0.93:
        w_wr = (frac - 0.93) / 0.07
        if sa > 0.28 and ca > -0.08:
            dv += 0.0010 * w_wr * sa * max(0.0, ca + 0.08)
            du += 0.0006 * w_wr * sa * max(0.0, ca)
    return du, dv


def sculpt_arm_v30_landmarks(
    out: np.ndarray, skel: dict[str, Any], sh_w: float, scale: float = 1.0
) -> None:
    """Subtle post-SubD bony landmarks ONLY (olecranon, epicondyles, gentle axillary straps)."""
    lm = skel["landmarks"]
    gh_r = np.asarray(lm["glenohumeral_r"], dtype=np.float64)
    elb_r = np.asarray(lm["elbow_r"], dtype=np.float64)
    wri_r = np.asarray(lm["wrist_r"], dtype=np.float64)
    t_hum = np.asarray(lm["t_humerus_r"], dtype=np.float64)
    t_rad = np.asarray(lm["t_forearm_r"], dtype=np.float64)
    len_h = max(float(np.linalg.norm(elb_r - gh_r)), 1e-6)
    len_f = max(float(np.linalg.norm(wri_r - elb_r)), 1e-6)

    v_bh = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    v_bh -= float(np.dot(v_bh, t_hum)) * t_hum
    v_bh /= max(float(np.linalg.norm(v_bh)), 1e-9)
    u_oh = np.cross(v_bh, t_hum)
    u_oh /= max(float(np.linalg.norm(u_oh)), 1e-9)
    if u_oh[2] < 0.0:
        u_oh = -u_oh

    ax = np.abs(out[:, 0])
    sx = np.sign(out[:, 0])
    p_mir = np.column_stack([ax, out[:, 1], out[:, 2]])
    rel_h = p_mir - gh_r
    s_h = (rel_h @ t_hum) / len_h
    hu = rel_h @ u_oh
    hv = rel_h @ v_bh
    hr = np.maximum(np.sqrt(hu * hu + hv * hv), 1e-5)
    ch, sh = hu / hr, hv / hr

    rel_f = p_mir - elb_r
    s_f = (rel_f @ t_rad) / len_f

    arm_gate = (
        _sstep_vec(sh_w * 0.76, sh_w * 0.96, ax)
        * _sstep_vec(0.82, 0.90, out[:, 2])
        * _sstep_vec(0.068, 0.040, hr)
    )
    pec_fold = (
        _g(s_h, 0.11, 0.14)
        * _sstep_vec(0.05, -0.72, ch)
        * _sstep_vec(-0.28, -0.86, sh)
        * arm_gate
    )
    lat_fold = (
        _g(s_h, 0.11, 0.15)
        * _sstep_vec(0.05, -0.72, ch)
        * _sstep_vec(+0.28, +0.86, sh)
        * arm_gate
    )

    elb_gate = (
        _sstep_vec(0.16, 0.20, ax)
        * _sstep_vec(1.12, 1.16, out[:, 2])
        * _sstep_vec(0.058, 0.034, hr)
    )
    olec = (
        _g(s_f, 0.016, 0.068)
        * _sstep_vec(0.45, 0.92, sh)
        * _g(ch, 0.0, 0.46)
        * elb_gate
    )
    lat_epi = (
        _g(s_h, 0.975, 0.072) * _sstep_vec(0.62, 0.96, ch) * _g(sh, 0.08, 0.42) * elb_gate
    )
    med_epi = (
        _g(s_h, 0.992, 0.072)
        * _sstep_vec(-0.62, -0.96, ch)
        * _g(sh, 0.10, 0.42)
        * elb_gate
    )

    du = scale * (0.0011 * lat_epi - 0.0012 * med_epi)
    dv = scale * (-0.0010 * pec_fold + 0.0011 * lat_fold + 0.0020 * olec)
    disp = np.outer(du, u_oh) + np.outer(dv, v_bh)
    out[:, 0] += sx * disp[:, 0]
    out[:, 1] += disp[:, 1]
    out[:, 2] += disp[:, 2]
