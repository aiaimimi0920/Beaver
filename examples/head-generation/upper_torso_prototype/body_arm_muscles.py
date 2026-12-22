"""Post-SubD 3D bone-frame anatomical muscle sculptor for stylized anime female arms.

Sculpts flowing, interlocking anatomical planes (continuous trapezius-acromion-deltoid ridge,
anterior pectoral & posterior latissimus axillary folds, AP-deep mid-humerus, ML-wide epicondyles
& bony olecranon, and asymmetric brachioradialis/flexor forearm tapering to a flat-oval wrist).
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np


def _g(
    val: np.ndarray, mu: float | np.ndarray, sigma: float | np.ndarray
) -> np.ndarray:
    d = (val - mu) / np.maximum(sigma, 1e-6)
    return np.exp(-0.5 * d * d)


def _sstep(a: float, b: float, x: np.ndarray) -> np.ndarray:
    if abs(b - a) < 1e-9:
        return np.zeros_like(x, dtype=np.float64)
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _ortho_arm_frame(t_axis: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return `(u_outer, v_back)` orthonormal to `t_axis` in Blender Z-up (+X right, +Y back, +Z up)."""
    v_back = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    v_back -= float(np.dot(v_back, t_axis)) * t_axis
    v_back /= max(float(np.linalg.norm(v_back)), 1e-9)
    u_out = np.cross(v_back, t_axis)
    u_out /= max(float(np.linalg.norm(u_out)), 1e-9)
    if u_out[2] < 0.0:
        u_out = -u_out
    return u_out, v_back


def sculpt_anatomical_arm_muscles(
    out: np.ndarray,
    skel: dict[str, Any],
    sh_w: float,
    muscle_scale: float = 1.0,
) -> None:
    """Sculpt graceful, flowing anime female shoulder, upper-arm, elbow, and forearm muscle volumes."""
    is_v28 = skel.get("arm_profile") == "v28"
    lm = skel["landmarks"]
    gh_r = np.asarray(lm["glenohumeral_r"], dtype=np.float64)
    elb_r = np.asarray(lm["elbow_r"], dtype=np.float64)
    wri_r = np.asarray(lm["wrist_r"], dtype=np.float64)
    t_hum = np.asarray(lm["t_humerus_r"], dtype=np.float64)
    t_rad = np.asarray(lm["t_forearm_r"], dtype=np.float64)
    pron_deg = float(lm.get("pronation_deg", 21.5 if is_v28 else 31.0))
    len_h = max(float(np.linalg.norm(elb_r - gh_r)), 1e-6)
    len_f = max(float(np.linalg.norm(wri_r - elb_r)), 1e-6)

    u_h, v_h = _ortho_arm_frame(t_hum)
    u_f0, v_f0 = _ortho_arm_frame(t_rad)

    ax = np.abs(out[:, 0])
    sx = np.sign(out[:, 0])
    p_mir = np.column_stack([ax, out[:, 1], out[:, 2]])

    rel_h = p_mir - gh_r
    s_h = (rel_h @ t_hum) / len_h
    hu = rel_h @ u_h
    hv = rel_h @ v_h
    hr = np.sqrt(hu * hu + hv * hv)
    hr_safe = np.maximum(hr, 1e-5)
    ch = hu / hr_safe
    sh = hv / hr_safe

    rel_f = p_mir - elb_r
    s_f = (rel_f @ t_rad) / len_f
    fu0 = rel_f @ u_f0
    fv0 = rel_f @ v_f0
    pr_rad = math.radians(pron_deg) * _sstep(0.04 if not is_v28 else 0.06, 0.94, s_f)
    cp = np.cos(pr_rad)
    sp = np.sin(pr_rad)
    fu = fu0 * cp - fv0 * sp
    fv = fu0 * sp + fv0 * cp
    fr = np.sqrt(fu * fu + fv * fv)
    fr_safe = np.maximum(fr, 1e-5)
    cf = fu / fr_safe
    sf = fv / fr_safe

    arm_gate = _sstep(sh_w * 0.72, sh_w * 0.94, ax) * _sstep(0.78, 0.88, out[:, 2])
    hum_mask = (
        arm_gate
        * _sstep(-0.18, 0.02, s_h)
        * _sstep(1.16, 0.96, s_h)
        * _sstep(0.068, 0.040, hr)
    )
    hip_clear = np.where(out[:, 2] < 1.18, _sstep(0.172, 0.198, ax), 1.0)
    fore_mask = (
        _sstep(sh_w * 0.95, sh_w * 1.18, ax)
        * hip_clear
        * _sstep(-0.16, 0.06, s_f)
        * _sstep(1.02, 0.90, s_f)
        * _sstep(0.058, 0.034, fr)
    )

    du_h = np.zeros_like(s_h)
    dv_h = np.zeros_like(s_h)

    # 1. Deltoid teardrop hood + acromial continuity + deltoid V-insertion
    delt_half_w = 0.95 * np.clip(1.0 - _sstep(0.06, 0.44, s_h), 0.22, 1.0)
    delt_lat_cap = (
        _g(s_h, 0.11, 0.185)
        * _sstep(-0.10, 0.55, ch)
        * _g(sh, 0.02, delt_half_w)
        * _sstep(sh_w * 0.80, sh_w * 1.02, ax)
        * _sstep(0.068, 0.042, hr)
    )
    delt_ant = (
        _g(s_h, 0.13, 0.160)
        * _sstep(-0.15, 0.45, ch)
        * _sstep(-0.10, -0.78, sh)
        * hum_mask
    )
    delt_post = (
        _g(s_h, 0.11, 0.165)
        * _sstep(-0.15, 0.45, ch)
        * _sstep(+0.10, +0.78, sh)
        * hum_mask
    )
    delt_v_tip = (
        _g(s_h, 0.28, 0.115) * _sstep(0.45, 0.92, ch) * _g(sh, 0.0, 0.45) * hum_mask
    )
    delt_v_groove = (
        _g(s_h, 0.40, 0.095)
        * _sstep(0.25, 0.85, ch)
        * _g(np.abs(sh), 0.34, 0.30)
        * hum_mask
    )
    du_h += muscle_scale * (
        (0.0020 if is_v28 else 0.0027) * delt_lat_cap
        + 0.0014 * delt_v_tip
        - (0.0010 if is_v28 else 0.0015) * delt_v_groove
    )
    dv_h += muscle_scale * (
        -(0.0018 if is_v28 else 0.0022) * delt_ant
        + (0.0020 if is_v28 else 0.0025) * delt_post
    )

    # 2. Anterior pectoralis & posterior latissimus/teres axillary fold bridges + central pit tuck
    pec_strap = (
        _g(s_h, 0.14, 0.135)
        * _sstep(0.15, -0.68, ch)
        * _sstep(-0.18, -0.82, sh)
        * arm_gate
        * _sstep(0.070, 0.040, hr)
    )
    lat_strap = (
        _g(s_h, 0.13, 0.145)
        * _sstep(0.15, -0.68, ch)
        * _sstep(+0.18, +0.84, sh)
        * arm_gate
        * _sstep(0.070, 0.040, hr)
    )
    dv_h += muscle_scale * (
        -(0.0022 if is_v28 else 0.0036) * pec_strap
        + (0.0024 if is_v28 else 0.0038) * lat_strap
    )
    if not is_v28:
        ax_pit_hollow = (
            _g(s_h, 0.05, 0.085)
            * _sstep(-0.35, -0.92, ch)
            * _g(sh, 0.02, 0.30)
            * arm_gate
            * _sstep(0.068, 0.038, hr)
        )
        du_h += muscle_scale * 0.0022 * ax_pit_hollow

    # 3. Upper-arm biceps/triceps interlocking planes -> flat distal triceps tendon sheet
    biceps = (
        _g(s_h, 0.52, 0.240) * _sstep(-0.15, -0.80, sh) * _g(ch, -0.04, 0.76) * hum_mask
    )
    brachialis = (
        _g(s_h, 0.58, 0.185) * _sstep(0.45, 0.90, ch) * _g(sh, -0.10, 0.44) * hum_mask
    )
    triceps_lat = (
        _g(s_h, 0.35, 0.200)
        * _sstep(0.20, 0.85, sh)
        * _sstep(-0.10, 0.62, ch)
        * hum_mask
    )
    triceps_long = (
        _g(s_h, 0.42, 0.210)
        * _sstep(0.22, 0.86, sh)
        * _sstep(0.15, -0.58, ch)
        * hum_mask
    )
    triceps_flat = (
        _g(s_h, 0.80, 0.130) * _sstep(0.42, 0.92, sh) * _g(ch, 0.0, 0.58) * hum_mask
    )
    lat_sulcus = (
        _g(s_h, 0.54, 0.24) * _sstep(0.48, 0.92, ch) * _g(sh, +0.16, 0.28) * hum_mask
    )
    med_sulcus = (
        _g(s_h, 0.52, 0.24) * _sstep(-0.42, -0.90, ch) * _g(sh, -0.04, 0.34) * hum_mask
    )
    dv_h += muscle_scale * (
        -(0.0028 if is_v28 else 0.0032) * biceps
        + (0.0026 if is_v28 else 0.0030) * triceps_lat
        + (0.0022 if is_v28 else 0.0025) * triceps_long
        - (0.0016 if is_v28 else 0.0026) * triceps_flat
    )
    du_h += muscle_scale * (
        0.0012 * brachialis - 0.0012 * lat_sulcus + 0.0012 * med_sulcus
    )

    # 4. Crisp Bony Elbow: olecranon process + medial/lateral epicondylar masses + cubital fossa
    olecranon = (
        _g(s_h, 1.005, 0.075)
        * _sstep(0.50, 0.94, sh)
        * _g(ch, 0.0, 0.36 if not is_v28 else 0.42)
        * hum_mask
    )
    cubital_pit = (
        _g(s_h, 0.985, 0.078)
        * _sstep(-0.45, -0.90, sh)
        * _g(ch, -0.04, 0.46)
        * hum_mask
    )
    lat_epi = (
        _g(s_h, 0.955, 0.078) * _sstep(0.52, 0.95, ch) * _g(sh, 0.06, 0.42) * hum_mask
    )
    med_epi = (
        _g(s_h, 1.000, 0.078) * _sstep(-0.52, -0.95, ch) * _g(sh, 0.08, 0.42) * hum_mask
    )
    dv_h += muscle_scale * (
        (0.0017 if is_v28 else 0.0032) * olecranon
        + (0.0013 if is_v28 else 0.0018) * cubital_pit
    )
    du_h += muscle_scale * (
        (0.0009 if is_v28 else 0.0024) * lat_epi
        - (0.0011 if is_v28 else 0.0028) * med_epi
    )

    brachio_orig = (
        _g(s_h, 0.92, 0.145) * _sstep(0.35, 0.88, ch) * _g(sh, -0.32, 0.48) * hum_mask
    )
    du_h += muscle_scale * (0.0014 if is_v28 else 0.0021) * brachio_orig
    dv_h -= muscle_scale * (0.0009 if is_v28 else 0.0013) * brachio_orig

    disp = np.outer(du_h, u_h) + np.outer(dv_h, v_h)

    # 5. Asymmetric Forearm Teardrop -> Flat-Oval Tendon Wrist
    br_u_tgt = 0.76 - 0.46 * _sstep(-0.04, 0.60, s_f)
    br_v_tgt = -np.sqrt(np.maximum(1.0 - br_u_tgt * br_u_tgt, 0.04))
    br_align = np.maximum(0.0, cf * br_u_tgt + sf * br_v_tgt) ** 2.0
    brachio_belly = (
        _g(s_f, 0.23 if not is_v28 else 0.25, 0.245)
        * _sstep(-0.08, 0.08, s_f)
        * br_align
        * fore_mask
    )
    ext_groove_align = np.maximum(0.0, cf * 0.90 + sf * (-0.18)) ** 2.8
    ext_groove = _g(s_f, 0.30, 0.22) * ext_groove_align * fore_mask

    extensor_belly = (
        _g(s_f, 0.25, 0.235) * _sstep(0.28, 0.88, cf) * _g(sf, +0.28, 0.52) * fore_mask
    )
    flexor_belly = (
        _g(s_f, 0.32, 0.245)
        * _sstep(-0.20, -0.85, cf)
        * _g(sf, +0.16, 0.60)
        * fore_mask
    )
    ulnar_crest = (
        _sstep(0.01, 0.12, s_f)
        * _sstep(1.01, 0.94, s_f)
        * _sstep(0.56, 0.94, sf)
        * _g(cf, +0.12, 0.34)
        * fore_mask
    )
    dist_taper = _sstep(0.56, 0.82, s_f) * _sstep(1.01, 0.94, s_f) * fore_mask
    dorsal_flat = dist_taper * _sstep(0.35, 0.88, cf)
    volar_flat = dist_taper * _sstep(-0.35, -0.88, cf)

    du_f = muscle_scale * (
        (0.0014 if is_v28 else 0.0022) * brachio_belly * br_u_tgt
        + (0.0020 if is_v28 else 0.0025) * extensor_belly
        - (0.0023 if is_v28 else 0.0030) * flexor_belly
        - 0.0009 * ext_groove
        - (0.0012 if is_v28 else 0.0018) * dorsal_flat
        + (0.0011 if is_v28 else 0.0016) * volar_flat
    )
    dv_f = muscle_scale * (
        (0.0028 if is_v28 else 0.0036) * brachio_belly * br_v_tgt
        + 0.0009 * extensor_belly
        + 0.0010 * flexor_belly
        + (0.0013 if is_v28 else 0.0018) * ulnar_crest
    )

    du_f0 = du_f * cp + dv_f * sp
    dv_f0 = -du_f * sp + dv_f * cp
    disp += np.outer(du_f0, u_f0) + np.outer(dv_f0, v_f0)

    out[:, 0] += sx * disp[:, 0]
    out[:, 1] += disp[:, 1]
    out[:, 2] += disp[:, 2]
