"""Pose-space corrective helpers for shoulder-girdle elevation and progressive cubital flexion."""

from __future__ import annotations

import math

import numpy as np


def sstep_scalar(a: float, b: float, x: float) -> float:
    """Scalar C1 smoothstep supporting both ascending and descending bounds."""
    if abs(b - a) < 1e-9:
        return 0.0
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3.0 - 2.0 * t)


def apply_elbow_and_shoulder_correctives(
    p_orig: np.ndarray,
    p_mir: np.ndarray,
    p_dqs: np.ndarray,
    eval_dqs_fn,
    dqs: list[np.ndarray],
    hb_pair: tuple[int, int, float],
    fb_pair: tuple[int, int, float],
    w_limb: float,
    w_girdle: float,
    is_left: bool,
    profile: str,
    gh: np.ndarray,
    s_h: float,
    s_elb: float,
    ant_v: float,
    lat_e: float,
    th_flx: float,
    abd_deg: float,
    t_h: np.ndarray,
    t_f: np.ndarray,
    t_h_posed_r: np.ndarray,
    u_out_posed_r: np.ndarray,
    post_tuck_r: np.ndarray,
    bic_ant_r: np.ndarray,
    br_ant_r: np.ndarray,
    hi_sup_r: np.ndarray,
    lat_dir_r: np.ndarray,
) -> np.ndarray:
    """Apply profile-specific (`v28` baseline vs `v29` anatomical) elbow & shoulder correctives."""
    sx = -1.0 if is_left else 1.0

    def _mir(v: np.ndarray) -> np.ndarray:
        return np.array([sx * v[0], v[1], v[2]], dtype=np.float64)

    tan_half = math.tan(0.5 * max(0.0, min(th_flx, math.radians(114.0))))
    sin_half = math.sin(0.5 * max(0.0, min(th_flx, math.pi)))
    sin_flx = math.sin(max(0.0, min(th_flx, math.pi * 0.75)))
    hb0, hb1, hw0 = hb_pair
    fb0, fb1, fw0 = fb_pair
    out = p_dqs

    if w_limb > 1e-4 and th_flx > 0.01:
        tuck_dir = _mir(post_tuck_r)
        th_v = _mir(t_h)
        tf_v = _mir(t_f)
        b_dir = _mir(bic_ant_r)
        f_dir = _mir(br_ant_r)
        th_posed = _mir(t_h_posed_r)

        if profile == "v28":
            if w_limb > 0.85 and ant_v > 0.003:
                ant_w = sstep_scalar(0.003, 0.018, ant_v)
                if -0.185 < s_elb < -0.032:
                    bic_b = math.exp(-0.5 * ((s_elb + 0.102) / 0.052) ** 2) * ant_w
                    out = out + b_dir * (0.0022 * sin_flx * bic_b)
                elif 0.024 < s_elb < 0.135:
                    br_b = math.exp(-0.5 * ((s_elb - 0.056) / 0.042) ** 2) * ant_w
                    out = out + f_dir * (0.0010 * sin_flx * br_b)
            if abs(s_elb) < 0.098:
                r_ant = 0.5 * (ant_v + math.sqrt(ant_v * ant_v + 0.0038 * 0.0038))
                s_star = (1.11 * r_ant + 0.0028) * tan_half
                w_win = sstep_scalar(0.096, 0.034, abs(s_elb))
                ds = (math.sqrt(s_elb * s_elb + s_star * s_star) - abs(s_elb)) * w_win
                if ds > 1e-5 and w_limb > 0.85:
                    p_h = eval_dqs_fn(p_orig - th_v * ds, dqs, [(hb0, hw0), (hb1, 1.0 - hw0)])
                    p_f = eval_dqs_fn(p_orig + tf_v * ds, dqs, [(fb0, fw0), (fb1, 1.0 - fw0)])
                    wb_h = 0.0155 + (0.0210 - 0.0155) * sstep_scalar(
                        math.radians(80.0), math.radians(112.0), th_flx
                    )
                    wb_e = sstep_scalar(-wb_h, +wb_h, s_elb)
                    p_cr = p_h * (1.0 - wb_e) + p_f * wb_e
                    w_a = sstep_scalar(-0.005, +0.006, ant_v)
                    out = out * (1.0 - w_a) + p_cr * w_a
                    bulge_b = math.exp(-0.5 * ((abs(s_elb) - 0.036) / 0.018) ** 2) * sstep_scalar(
                        0.004, 0.016, ant_v
                    )
                    out = out + tuck_dir * (0.0018 * sin_flx * bulge_b)
                elif ant_v < -0.002:
                    olec_crest = math.exp(-0.5 * (lat_e / 0.012) ** 2)
                    olec_arc = math.exp(-0.5 * ((s_elb - 0.002) / 0.015) ** 2) * sstep_scalar(
                        -0.003, -0.014, ant_v
                    )
                    out = out - tuck_dir * (0.0022 * sin_half * olec_arc * olec_crest)
        else:
            # v29 Progressive Inner Soft-Tissue Compression + Crisp Olecranon-Ulna Outer Turn (eliminates 尖V对圆盖!):
            # 1. Progressive biceps + brachioradialis muscular compression bellies (`37° subtle -> 60° medium -> 96°/110° full`)
            comp_prog = sstep_scalar(math.radians(24.0), math.radians(102.0), th_flx)
            if w_limb > 0.85 and ant_v > 0.001:
                ant_w = sstep_scalar(0.001, 0.016, ant_v)
                if -0.195 < s_elb < -0.018:
                    bic_b = math.exp(-0.5 * ((s_elb + 0.088) / 0.052) ** 2) * ant_w
                    out = out + b_dir * ((0.0020 * sin_flx + 0.0034 * comp_prog) * bic_b)
                if 0.014 < s_elb < 0.150:
                    br_b = math.exp(-0.5 * ((s_elb - 0.054) / 0.042) ** 2) * ant_w
                    out = out + f_dir * ((0.0018 * sin_flx + 0.0038 * comp_prog) * br_b)

            if abs(s_elb) < 0.106:
                slide_prog = 0.58 + 0.34 * sstep_scalar(
                    math.radians(24.0), math.radians(92.0), th_flx
                )
                r_ant = 0.5 * (ant_v + math.sqrt(ant_v * ant_v + 0.0046 * 0.0046))
                s_star = slide_prog * (0.96 * r_ant + 0.0024) * tan_half
                w_win = sstep_scalar(0.104, 0.036, abs(s_elb))
                ds = (math.sqrt(s_elb * s_elb + s_star * s_star) - abs(s_elb)) * w_win
                if ds > 1e-5 and w_limb > 0.85:
                    p_h = eval_dqs_fn(p_orig - th_v * ds, dqs, [(hb0, hw0), (hb1, 1.0 - hw0)])
                    p_f = eval_dqs_fn(p_orig + tf_v * ds, dqs, [(fb0, fw0), (fb1, 1.0 - fw0)])
                    wb_h = 0.0240 + (0.0300 - 0.0240) * comp_prog
                    wb_e = sstep_scalar(-wb_h, +wb_h, s_elb)
                    p_cr = p_h * (1.0 - wb_e) + p_f * wb_e
                    w_a = sstep_scalar(-0.004, +0.006, ant_v)
                    out = out * (1.0 - w_a) + p_cr * w_a
                    # Rounded cubital crease fillet right in the fold + flanking soft-tissue cushions (replaces sharp V!)
                    fold_fillet = math.exp(-0.5 * (s_elb / 0.016) ** 2) * sstep_scalar(
                        0.003, 0.015, ant_v
                    )
                    cushion = math.exp(-0.5 * ((abs(s_elb) - 0.034) / 0.019) ** 2) * sstep_scalar(
                        0.004, 0.016, ant_v
                    )
                    out = out + tuck_dir * (
                        (0.0024 * fold_fillet + 0.0022 * cushion) * comp_prog
                    )
                if ant_v < -0.002:
                    # Crisp bony olecranon corner projecting along humerus axis into straight ulna (replaces round cap!)
                    olec_crest = math.exp(-0.5 * (lat_e / 0.016) ** 2)
                    olec_tip = math.exp(-0.5 * ((s_elb - 0.004) / 0.015) ** 2) * sstep_scalar(
                        -0.003, -0.014, ant_v
                    )
                    tri_flat = math.exp(-0.5 * ((s_elb + 0.028) / 0.020) ** 2) * sstep_scalar(
                        -0.004, -0.016, ant_v
                    )
                    uln_flat = math.exp(-0.5 * ((s_elb - 0.032) / 0.020) ** 2) * sstep_scalar(
                        -0.004, -0.016, ant_v
                    )
                    out = out + th_posed * (0.0034 * sin_flx * olec_tip * olec_crest)
                    out = out - tuck_dir * (
                        (0.0018 * olec_tip - 0.0018 * tri_flat - 0.0016 * uln_flat)
                        * sin_half
                        * olec_crest
                    )

    if profile == "v28":
        hi_abd = sstep_scalar(62.0, 102.0, abd_deg)
        hi_lat = sstep_scalar(48.0, 104.0, abd_deg)
        if w_limb > 1e-4 and hi_abd > 1e-4:
            dx = (p_mir[0] - (gh[0] + 0.002)) / 0.038
            dy = (p_mir[1] - (gh[1] + 0.024)) / 0.022
            dz = (p_mir[2] - (gh[2] - 0.004)) / 0.038
            sup_h = math.exp(-0.5 * (dx * dx + dy * dy + dz * dz))
            if sup_h > 0.02:
                out = out + _mir(hi_sup_r) * (0.0055 * hi_abd * sup_h)
        if hi_lat > 1e-4:
            lx = (p_mir[0] - (gh[0] - 0.022)) / 0.032
            ly = (p_mir[1] - (gh[1] - 0.048)) / 0.030
            lz = (p_mir[2] - (gh[2] - 0.038)) / 0.024
            lat_g = math.exp(-0.5 * (lx * lx + ly * ly + lz * lz)) * sstep_scalar(
                -0.004, -0.026, p_mir[2]
            )
            if lat_g > 0.02:
                out = out + _mir(lat_dir_r) * (0.0034 * hi_lat * lat_g)
    else:
        # v29 High-Abduction Deltoid Contraction Relaxation + Supraspinatus Saddle Bridge:
        # 1. Lift the trapezius-acromion saddle (`gh.x - 26mm`) so there is ZERO dorsal valley;
        # 2. Compress the shortened superior deltoid dome (`s_h in [-0.04, +0.28], top-outer`) slightly toward the
        #    humerus shaft (`-_mir(u_out_posed_r)`), completely eliminating the bunched-up 102° deltoid ball (`圆包`)!
        hi_abd = sstep_scalar(44.0, 102.0, abd_deg)
        if hi_abd > 1e-4 and (w_limb + w_girdle) > 0.08:
            sx_s = (p_mir[0] - (gh[0] - 0.024)) / 0.036
            sy_s = (p_mir[1] - (gh[1] + 0.020)) / 0.024
            sz_s = (p_mir[2] - (gh[2] - 0.004)) / 0.040
            saddle = math.exp(-0.5 * (sx_s * sx_s + sy_s * sy_s + sz_s * sz_s))
            if saddle > 0.02:
                out = out + _mir(hi_sup_r) * (0.0072 * hi_abd * saddle)

            if w_limb > 0.18 and -0.10 < s_h < 0.34:
                # Superior proximal deltoid head relaxation (`s_h ~ +0.03`, merges trapezius -> acromion -> deltoid!)
                top_m = sstep_scalar(gh[1] - 0.006, gh[1] + 0.022, p_mir[1]) * math.exp(
                    -0.5 * ((s_h - 0.03) / 0.11) ** 2
                )
                if top_m > 0.02:
                    out = out - _mir(u_out_posed_r) * (0.0076 * hi_abd * top_m * w_limb)
                # Proximal underarm taut glide (`s_h ~ +0.04`, smooths junction from axillary fold into triceps!)
                bot_m = sstep_scalar(gh[1] - 0.006, gh[1] - 0.034, p_mir[1]) * math.exp(
                    -0.5 * ((s_h - 0.04) / 0.10) ** 2
                )
                if bot_m > 0.02:
                    out = out + _mir(u_out_posed_r) * (0.0046 * hi_abd * bot_m * w_limb)

    return out
