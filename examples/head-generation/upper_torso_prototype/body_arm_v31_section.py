"""Candidate `v31` orthogonal chain-link arm cross-sections, deltoid spindle, and bony landmarks.

Preserves `v28`, `v29`, and `v30` 100% untouched. Fixes three dynamic & silhouette root causes found
in the `v30` audit (`step1_v30_baseline_audit.json`):
1. **Deltoid Spindle & Proximal Root Volume (`s_h = 0.04..0.38`)**: maintains balanced coronal height
   (`r_u >= 0.96 * r_v`) from the acromial hood into the deltoid tuberosity (`frac ~ 0.21`), preventing
   both mid-raise (`64°`) top-shoulder flattening and high-raise (`108°`) front upper-arm root narrowing.
2. **Orthogonal Chain-Link Elbow (`frac = 0.36..0.60`)**: replaces `v30`'s `~1.01:1` round pipes with
   an AP-full mid-humerus -> ML-wider, posterior-flatter supracondylar paddle -> crisp posterior-ulnar
   olecranon continuing straight along the subcutaneous ulnar border (`尺骨边连续`).
3. **Asymmetric Forearm -> Flat-Oval Wrist (`frac = 0.58..1.00`)**: places proximal brachioradialis /
   pronator-flexor fullness at `+20..24 mm` distal to elbow (`frac ~ 0.60`), then progressively flattens
   and rotates section orientation into a `~37.4 x 22.0 mm` (`1.70:1`) bony wrist without ulnar steps.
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


def v31_gh_coords(sh_w: float, acrom_z: float) -> tuple[float, float, float]:
    """Seat GH at the true glenoid center (`25.5 mm` below acromion roof; preserves 223.6mm humerus)."""
    return (sh_w * 0.952, +0.005, acrom_z - 0.0255)


def v31_arm_stations(
    r_top: float, r_mid: float, wr_sc: float, elb_f: float = 0.5375
) -> list[tuple[float, int, float, float, float, float]]:
    """Return `(frac, seg_mode, r_u, r_v, u_off, v_off)` for `v31` orthogonal chain-link lofting.

    Note how `(r_u, r_v)` changes aspect ratio along the limb (`chain-link` interlocking):
    - Proximal deltoid spindle (`0.08..0.21`): full coronal `r_u` (`0.96..0.99 r_mid`) + full `r_v`
    - Mid-humerus (`0.26..0.36`): AP-deeper (`r_v = 0.98 r_mid > r_u = 0.87 r_mid`)
    - Distal supracondylar paddle (`0.44..0.52`): ML-broader / AP-controlled (`r_u = 0.86, r_v = 0.81`)
    - Olecranon (`elb_f = 0.5375`): crisp posterior-ulnar offset (`v_off = +3.6 mm`)
    - Proximal forearm (`0.595..0.645`): widest at `+21 mm` (`r_u = 0.88, r_v = 0.84`), tapering &
      flattening monotonically into a `1.70:1` flat-oval wrist (`r_u = 0.415, r_v = 0.592`).
    """
    _ = r_top
    return [
        (0.172, 0, r_mid * 0.960, r_mid * 1.002, +0.0010 * wr_sc, +0.0006 * wr_sc),
        (0.214, 0, r_mid * 0.934, r_mid * 0.992, +0.0006 * wr_sc, +0.0006 * wr_sc),
        (0.264, 0, r_mid * 0.902, r_mid * 0.976, +0.0002 * wr_sc, +0.0005 * wr_sc),
        (0.316, 0, r_mid * 0.870, r_mid * 0.946, -0.0001 * wr_sc, +0.0003 * wr_sc),
        (0.372, 0, r_mid * 0.844, r_mid * 0.892, -0.0001 * wr_sc, +0.0002 * wr_sc),
        (0.426, 0, r_mid * 0.832, r_mid * 0.828, +0.0002 * wr_sc, +0.0003 * wr_sc),
        (0.476, 0, r_mid * 0.828, r_mid * 0.730, +0.0005 * wr_sc, -0.0002 * wr_sc),
        (0.508, 1, r_mid * 0.826, r_mid * 0.696, +0.0007 * wr_sc, -0.0004 * wr_sc),
        (elb_f, 1, r_mid * 0.824, r_mid * 0.680, +0.0007 * wr_sc, -0.0005 * wr_sc),
        (0.568, 1, r_mid * 0.842, r_mid * 0.722, +0.0012 * wr_sc, -0.0008 * wr_sc),
        (0.602, 2, r_mid * 0.854, r_mid * 0.758, +0.0016 * wr_sc, -0.0009 * wr_sc),
        (0.644, 2, r_mid * 0.812, r_mid * 0.750, +0.0010 * wr_sc, -0.0006 * wr_sc),
        (0.694, 2, r_mid * 0.734, r_mid * 0.724, +0.0003 * wr_sc, -0.0003 * wr_sc),
        (0.750, 2, r_mid * 0.644, r_mid * 0.688, +0.0000 * wr_sc, +0.0000 * wr_sc),
        (0.808, 2, r_mid * 0.558, r_mid * 0.650, +0.0001 * wr_sc, +0.0002 * wr_sc),
        (0.866, 2, r_mid * 0.486, r_mid * 0.620, +0.0002 * wr_sc, +0.0005 * wr_sc),
        (0.918, 2, r_mid * 0.440, r_mid * 0.598, +0.0002 * wr_sc, +0.0004 * wr_sc),
        (0.962, 2, r_mid * 0.420, r_mid * 0.590, +0.0001 * wr_sc, +0.0004 * wr_sc),
        (1.000, 2, r_mid * 0.415, r_mid * 0.588, +0.0000 * wr_sc, +0.0003 * wr_sc),
    ]


def shape_arm_v31_uv(
    frac: float, ca: float, sa: float, r_u: float, r_v: float
) -> tuple[float, float]:
    """Non-cylindrical anime-clean skeletal cross-sections from deltoid spindle to flat-oval wrist."""
    du = r_u * ca
    dv = r_v * sa

    # 1. Lateral deltoid spindle (`0.00..0.28` -> deltoid tuberosity at `frac = 0.21`) + tucked underarm wall
    if frac < 0.30:
        w_spindle = math.exp(-0.5 * ((frac - 0.135) / 0.095) ** 2)
        w_hood = max(0.0, 1.0 - frac / 0.28)
        if ca > -0.10:
            du += (0.0024 * w_hood + 0.0014 * w_spindle) * (max(0.0, ca + 0.10) / 1.10) ** 0.85
        elif ca < -0.32:
            if abs(sa) < 0.48:
                du *= 1.0 - 0.068 * w_hood * (1.0 - abs(sa) / 0.48)
            else:
                dv += math.copysign(0.0015 * w_hood * ((abs(sa) - 0.48) / 0.52), sa)

    # 2. Distal triceps aponeurosis flat plane (`0.40..0.52`) leading tautly into a compact olecranon
    w_tri_flat = math.exp(-0.5 * ((frac - 0.476) / 0.050) ** 2)
    if w_tri_flat > 0.01 and sa > 0.22:
        dv -= 0.0020 * w_tri_flat * ((sa - 0.22) / 0.78) * max(0.0, 1.0 - 0.55 * ca * ca)

    # 3. High-lateral brachioradialis & anterior flexor-pronator belly (`0.49..0.68`, `+22 mm` past elbow)
    w_br = math.exp(-0.5 * ((frac - 0.594) / 0.074) ** 2)
    if w_br > 0.01:
        br_dir = max(0.0, 0.74 * ca - 0.67 * sa)
        du += 0.0023 * w_br * (br_dir**1.20)
        dv -= 0.0023 * w_br * (br_dir**1.18)

    # 4. Sleek bony olecranon (`0.52..0.57`) flush with the subcutaneous ulnar border (no swollen drumstick!)
    w_olec = math.exp(-0.5 * ((frac - 0.542) / 0.026) ** 2)
    w_epi = math.exp(-0.5 * ((frac - 0.530) / 0.034) ** 2)
    if w_olec > 0.005 or w_epi > 0.005:
        if ca > 0.28:
            du += 0.0019 * w_epi * ((ca - 0.28) / 0.72) ** 1.25
        elif ca < -0.28:
            du -= 0.0020 * w_epi * ((-ca - 0.28) / 0.72) ** 1.25
        if sa > 0.28:
            olec_cone = max(0.0, 1.0 - ((ca + 0.08) / 0.54) ** 2) ** 1.35
            dv += 0.0021 * w_olec * ((sa - 0.28) / 0.72) * olec_cone
        elif sa < -0.32:
            dv -= 0.0006 * w_epi * ((-sa - 0.32) / 0.68) ** 1.2

    # 5. Subcutaneous ulnar border (`0.55..0.90`) aligned straight from olecranon to wrist
    w_ulna = _sstep01(0.540, 0.580, frac) * (1.0 - _sstep01(0.84, 0.95, frac))
    if w_ulna > 0.01 and sa > 0.38:
        uln_dir = max(0.0, 0.90 * sa - 0.34 * abs(ca + 0.16))
        dv += 0.0011 * w_ulna * (uln_dir**1.4)

    w_flex = math.exp(-0.5 * ((frac - 0.628) / 0.076) ** 2)
    if w_flex > 0.01 and ca < -0.04 and sa < 0.36:
        fl_dir = max(0.0, -0.84 * ca - 0.28 * sa)
        du -= 0.0020 * w_flex * (fl_dir**1.22)

    # 6. Progressive section flattening & styloid flare into flat-oval wrist (`0.70..1.00`)
    if frac >= 0.70:
        w_blade = _sstep01(0.70, 0.96, frac)
        du *= 1.0 - 0.095 * w_blade * (0.42 + 0.58 * ca * ca)
        if abs(sa) > 0.38:
            dv += math.copysign(0.0018 * w_blade * ((abs(sa) - 0.38) / 0.62), sa)
    if frac >= 0.92:
        w_wr = (frac - 0.92) / 0.08
        if sa > 0.26 and ca > -0.10:
            dv += 0.0011 * w_wr * sa * max(0.0, ca + 0.10)
            du += 0.0005 * w_wr * sa * max(0.0, ca)
    return du, dv


def sculpt_arm_v31_landmarks(
    out: np.ndarray, skel: dict[str, Any], sh_w: float, scale: float = 1.0
) -> None:
    """Post-SubD bony definition for `v31`: acromion-deltoid flow, axillary fold ridges, olecranon & ulna."""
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
        _sstep_vec(sh_w * 0.74, sh_w * 0.95, ax)
        * _sstep_vec(0.82, 0.90, out[:, 2])
        * _sstep_vec(0.072, 0.040, hr)
    )
    # Distinct anterior pectoralis & posterior latissimus axillary fold ridges + recessed vault hollow
    pec_fold = _g(s_h, 0.12, 0.13) * _sstep_vec(0.08, -0.70, ch) * _sstep_vec(-0.24, -0.84, sh) * arm_gate
    lat_fold = _g(s_h, 0.13, 0.14) * _sstep_vec(0.08, -0.70, ch) * _sstep_vec(+0.24, +0.84, sh) * arm_gate
    delt_spindle = _g(s_h, 0.22, 0.13) * _sstep_vec(0.25, 0.88, ch) * _g(sh, 0.02, 0.55) * arm_gate

    elb_gate = (
        _sstep_vec(0.16, 0.20, ax)
        * _sstep_vec(1.10, 1.15, out[:, 2])
        * _sstep_vec(0.060, 0.034, hr)
    )
    olec = _g(s_f, 0.018, 0.062) * _sstep_vec(0.42, 0.92, sh) * _g(ch, -0.06, 0.42) * elb_gate
    ulna_line = (
        _sstep_vec(0.01, 0.08, s_f)
        * (1.0 - _sstep_vec(0.58, 0.82, s_f))
        * _sstep_vec(0.48, 0.90, sh)
        * _g(ch, -0.12, 0.40)
        * _sstep_vec(0.18, 0.22, ax)
    )
    lat_epi = _g(s_h, 0.972, 0.068) * _sstep_vec(0.60, 0.96, ch) * _g(sh, 0.06, 0.42) * elb_gate
    med_epi = _g(s_h, 0.990, 0.068) * _sstep_vec(-0.60, -0.96, ch) * _g(sh, 0.08, 0.42) * elb_gate

    du = scale * (0.0012 * delt_spindle + 0.0011 * lat_epi - 0.0012 * med_epi)
    dv = scale * (-0.0014 * pec_fold + 0.0014 * lat_fold + 0.0012 * olec + 0.0007 * ulna_line)
    disp = np.outer(du, u_oh) + np.outer(dv, v_bh)
    out[:, 0] += sx * disp[:, 0]
    out[:, 1] += disp[:, 1]
    out[:, 2] += disp[:, 2]
