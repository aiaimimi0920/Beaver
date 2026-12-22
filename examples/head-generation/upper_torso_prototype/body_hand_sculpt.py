"""Post-SubD skeletal, palmar-arch, thenar/hypothenar & phalangeal sculpting for anime wrists & hands.

Separates wrist, palm, and fingers into distinct anatomical blocks, eliminates the ulnar wrist-to-palm
concave-then-bulge jump, and sculpts palmar arch, thenar ball, hypothenar pad, unequal MCP knuckles,
and PIP/DIP phalangeal bony planes + fingertip nail beds.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from body_arm_muscles import sculpt_anatomical_arm_muscles
from body_arm_v30_section import sculpt_arm_v30_landmarks
from body_arm_v31_section import sculpt_arm_v31_landmarks


def _g(val: np.ndarray, mu: float, sigma: float) -> np.ndarray:
    d = (val - mu) / max(sigma, 1e-6)
    return np.exp(-0.5 * d * d)


def _sstep(a: float, b: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - a) / max(abs(b - a), 1e-6), 0.0, 1.0)
    if b < a:
        t = 1.0 - np.clip((x - b) / max(abs(a - b), 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def sculpt_upper_limb_and_hand(
    out: np.ndarray,
    skel: dict[str, Any],
    sh_w: float,
    muscle_scale: float = 1.0,
    hand_pose: str = "relaxed",
) -> None:
    """Sculpt bilateral interlocking arm muscles, wrist bones, palm pads, MCP knuckles & phalanges."""
    if skel.get("arm_profile") == "v31":
        sculpt_arm_v31_landmarks(out, skel, sh_w, scale=muscle_scale)
        return
    if skel.get("arm_profile") == "v30":
        sculpt_arm_v30_landmarks(out, skel, sh_w, scale=muscle_scale)
        return
    sculpt_anatomical_arm_muscles(out, skel, sh_w, muscle_scale=muscle_scale)

    is_v28 = skel.get("arm_profile") == "v28"
    is_open = hand_pose == "open"
    lm = skel["landmarks"]
    wri_r = np.asarray(lm["wrist_r"], dtype=np.float64)
    t_rad = np.asarray(lm["t_forearm_r"], dtype=np.float64)
    pron_deg = float(lm.get("pronation_deg", 21.5 if is_v28 else 31.0))

    x = out[:, 0]
    y = out[:, 1]
    z = out[:, 2]
    ax = np.abs(x)
    sx = np.sign(x)
    p_mir = np.column_stack([ax, y, z])

    v_ap = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    v_ap -= float(np.dot(v_ap, t_rad)) * t_rad
    v_ap /= max(float(np.linalg.norm(v_ap)), 1e-9)
    u_fr = np.cross(v_ap, t_rad)
    u_fr /= max(float(np.linalg.norm(u_fr)), 1e-9)
    if u_fr[2] < 0.0:
        u_fr = -u_fr
    pr = math.radians(pron_deg)
    u_dors = u_fr * math.cos(pr) - v_ap * math.sin(pr)
    v_ulnr = u_fr * math.sin(pr) + v_ap * math.cos(pr)

    rel_w = p_mir - wri_r
    s_w = rel_w @ t_rad
    u_w = rel_w @ u_dors
    v_w = rel_w @ v_ulnr
    hand_gate = _sstep(0.18, 0.22, ax) * _sstep(-0.035, -0.020, s_w)

    if is_v28:
        ulnar_styloid = (
            _g(s_w, -0.003, 0.007)
            * _sstep(0.002, 0.010, u_w)
            * _sstep(0.006, 0.016, v_w)
            * hand_gate
        )
        radial_styloid = (
            _g(s_w, +0.001, 0.007)
            * _g(u_w, 0.001, 0.007)
            * _sstep(-0.008, -0.016, v_w)
            * hand_gate
        )
        wrist_crease = (
            _g(s_w, +0.001, 0.0045)
            * _sstep(-0.004, -0.010, u_w)
            * _g(v_w, 0.0, 0.016)
            * hand_gate
        )
        disp = (
            np.outer(0.0016 * ulnar_styloid, 0.65 * u_dors + 0.76 * v_ulnr)
            + np.outer(0.0011 * radial_styloid, -v_ulnr)
            + np.outer(0.0015 * wrist_crease, +u_dors)
        )
        palmar_mask = _sstep(-0.002, -0.008, u_w) * hand_gate
        dorsal_mask = _sstep(+0.002, +0.007, u_w) * hand_gate
        pad_ramp = _sstep(0.006, 0.018, s_w)
        palm_hollow = _g(s_w, 0.025, 0.010) * _g(v_w, +0.001, 0.0085) * palmar_mask
        thenar_pad = (
            _g(s_w, 0.022, 0.011) * _g(v_w, -0.013, 0.0085) * palmar_mask * pad_ramp
        )
        hypoth_pad = (
            _g(s_w, 0.025, 0.014) * _g(v_w, +0.0155, 0.0075) * palmar_mask * pad_ramp
        )
        distal_pad = _g(s_w, 0.039, 0.007) * _g(v_w, -0.001, 0.015) * palmar_mask
        disp += np.outer(
            0.0022 * palm_hollow
            - 0.0023 * thenar_pad
            - 0.0022 * hypoth_pad
            - 0.0013 * distal_pad,
            u_dors,
        )
        disp += np.outer(0.0016 * hypoth_pad, v_ulnr) - np.outer(
            0.0014 * thenar_pad, v_ulnr
        )
        knk_centers = [
            (-0.0170, 0.041),
            (-0.0052, 0.044),
            (+0.0062, 0.041),
            (+0.0172, 0.036),
        ]
        knk_relief = np.zeros_like(s_w)
        tendon_relief = np.zeros_like(s_w)
        for kv, ks in knk_centers:
            knk_relief += _g(v_w, kv, 0.0042) * _g(s_w, ks, 0.0055)
            t_prog = np.clip((s_w - 0.008) / max(ks - 0.008, 1e-4), 0.0, 1.0)
            v_line = kv * t_prog
            tendon_env = _sstep(0.008, 0.018, s_w) * _sstep(ks + 0.004, ks - 0.006, s_w)
            tendon_relief += _g(v_w - v_line, 0.0, 0.0026) * tendon_env
        disp += np.outer(
            (0.0015 * knk_relief + 0.0006 * tendon_relief) * dorsal_mask, u_dors
        )
    else:
        # ── v29 Distinct Wrist, Palm & Phalangeal Blocks (ZERO ulnar concave-then-bulge jump!) ──
        # (a) Subtle bony dorsal-ulnar styloid & radial styloid WITHOUT scooping the volar/ulnar wrist!
        ulnar_styloid = (
            _g(s_w, -0.003, 0.0065)
            * _sstep(0.003, 0.010, u_w)
            * _sstep(0.008, 0.016, v_w)
            * hand_gate
        )
        radial_styloid = (
            _g(s_w, +0.000, 0.0065)
            * _g(u_w, 0.001, 0.007)
            * _sstep(-0.009, -0.016, v_w)
            * hand_gate
        )
        wrist_crease = (
            _g(s_w, +0.001, 0.0035)
            * _sstep(-0.005, -0.010, u_w)
            * _g(v_w, -0.002, 0.012)
            * hand_gate
        )
        disp = (
            np.outer(0.0011 * ulnar_styloid, 0.72 * u_dors + 0.45 * v_ulnr)
            + np.outer(0.0009 * radial_styloid, -v_ulnr)
            + np.outer(0.0004 * wrist_crease, +u_dors)
        )

        # (b) Palmar Arch, Thenar Ball + Thenar Crease, and Palmar-Projecting Hypothenar Cushion
        palmar_mask = _sstep(-0.001, -0.007, u_w) * hand_gate
        dorsal_mask = _sstep(+0.001, +0.006, u_w) * hand_gate
        pad_ramp = _sstep(0.003, 0.016, s_w)
        open_flat = 0.65 if is_open else 1.00

        palm_hollow = (
            _g(s_w, 0.026, 0.0105) * _g(v_w, +0.001, 0.0082) * palmar_mask * open_flat
        )
        thenar_v_ctr = -0.0155 if is_open else -0.0132
        thenar_pad = (
            _g(s_w, 0.022, 0.0115)
            * _g(v_w, thenar_v_ctr, 0.0082)
            * palmar_mask
            * pad_ramp
        )
        thenar_crease = (
            _g(s_w, 0.023, 0.011)
            * _g(v_w - (-0.005 + 0.12 * (s_w - 0.022)), 0.0, 0.0024)
            * palmar_mask
        )
        hypoth_pad = (
            _g(s_w, 0.024, 0.0145) * _g(v_w, +0.0142, 0.0068) * palmar_mask * pad_ramp
        )
        distal_pad = _g(s_w, 0.040, 0.0068) * _g(v_w, -0.001, 0.015) * palmar_mask
        disp += np.outer(
            0.0028 * palm_hollow
            + 0.0008 * thenar_crease
            - 0.0028 * thenar_pad
            - 0.0024 * hypoth_pad * open_flat
            - 0.0015 * distal_pad,
            u_dors,
        )
        # Note: NO lateral `+v_ulnr` push on `hypoth_pad` — keeps ulnar silhouette sleek and monotonic!
        disp -= np.outer(0.0015 * thenar_pad, v_ulnr)

        # (c) Non-collinear, unequal-height Dorsal MCP Knuckle Arc + Extensor Tendons (firmer when Open!)
        knk_centers = [
            (-0.0162, 0.0420, 0.92),
            (-0.0050, 0.0452, 1.08),
            (+0.0060, 0.0414, 0.94),
            (+0.0164, 0.0350, 0.84),
        ]
        knk_relief = np.zeros_like(s_w)
        tendon_relief = np.zeros_like(s_w)
        knk_valley = np.zeros_like(s_w)
        for kv, ks, ksc in knk_centers:
            knk_relief += ksc * _g(v_w, kv, 0.0038) * _g(s_w, ks, 0.0048)
            t_prog = np.clip((s_w - 0.008) / max(ks - 0.008, 1e-4), 0.0, 1.0)
            v_line = kv * t_prog
            tendon_env = _sstep(0.008, 0.018, s_w) * _sstep(ks + 0.004, ks - 0.004, s_w)
            tendon_relief += _g(v_w - v_line, 0.0, 0.0022) * tendon_env
        for kv_mid, ks_mid in ((-0.0106, 0.044), (+0.0005, 0.044), (+0.0112, 0.039)):
            knk_valley += _g(v_w, kv_mid, 0.0025) * _g(s_w, ks_mid, 0.0048)
        tend_amp = 0.0010 if is_open else 0.0006
        disp += np.outer(
            (0.0019 * knk_relief + tend_amp * tendon_relief - 0.0008 * knk_valley)
            * dorsal_mask,
            u_dors,
        )

        # (d) Phalangeal PIP & DIP Bony Knuckles + Volar Joint Creases + Distal Nail-Bed Flats (`s_w > 0.050`)
        pip_band = np.zeros_like(s_w)
        dip_band = np.zeros_like(s_w)
        nail_flat = np.zeros_like(s_w)
        pip_specs = (
            [(-0.020, 0.068), (-0.006, 0.073), (+0.008, 0.068), (+0.020, 0.057)]
            if is_open
            else [(-0.017, 0.066), (-0.005, 0.071), (+0.007, 0.066), (+0.018, 0.055)]
        )
        dip_specs = (
            [(-0.023, 0.085), (-0.007, 0.092), (+0.010, 0.086), (+0.024, 0.071)]
            if is_open
            else [(-0.018, 0.081), (-0.005, 0.087), (+0.008, 0.080), (+0.019, 0.066)]
        )
        for pv, ps in pip_specs:
            pip_band += _g(v_w, pv, 0.0046) * _g(s_w, ps, 0.0038)
        for dv_p, ds_p in dip_specs:
            dip_band += _g(v_w, dv_p, 0.0042) * _g(s_w, ds_p, 0.0032)
            nail_flat += _g(v_w, dv_p, 0.0040) * _sstep(ds_p + 0.003, ds_p + 0.010, s_w)
        f_dors = _sstep(-0.006, +0.004, u_w) * _sstep(0.050, 0.058, s_w) * hand_gate
        f_palm = _sstep(-0.004, -0.016, u_w) * _sstep(0.050, 0.058, s_w) * hand_gate
        disp += np.outer(
            (0.0009 * pip_band + 0.0006 * dip_band - 0.0007 * nail_flat) * f_dors
            + (0.0008 * pip_band + 0.0005 * dip_band) * f_palm,
            u_dors,
        )

    out[:, 0] += sx * disp[:, 0]
    out[:, 1] += disp[:, 1]
    out[:, 2] += disp[:, 2]
