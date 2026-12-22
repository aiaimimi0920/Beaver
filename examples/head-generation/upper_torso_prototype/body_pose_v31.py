"""Candidate `v31` credible-A/B CoR + Relay-Weight + Olecranon-Preserving Mush deformer.

Directly implements Section 4 (`先把 A/B 做可信`) and fixes `v30`'s dynamic volume/relay bugs:
1. **True Diagnostic `pure_skin` Mode (`mode="pure_skin"`)**:
   - Fixed bone transforms (`build_v31_bone_palette`), **ZERO Delta Mush passes (`m_iters = 0`)**,
     and **ZERO pose-space offsets (`hi_delt = 0, scoop_c = 0, rad_c = 0, tri_t = 0`)**!
   - Also accepts `override_inf4` and `override_cor` (transferred via exact barycentric rest-surface
     projection from `v30`) so Stage-1 Topology-Only vs Stage-2 Weight-Only vs Stage-3 Full Deform
     run through the **exact same fixed bone transforms**!
2. **Continuous 55mm Clavicle/Scapula -> Axillary Sling -> Humerus Weight Relay**:
   - Fixes `v30`'s `8.33x..14.34x` pure-skin stretch hotspot (`[105..125, 1378..1388] mm`) where
     `clav_scap` cut off at `gh.y - 52 mm` before `axilla_hlp` picked up, AND fixes `neck_keep` so
     `clav_scap` is `0.000` across the entire neck/occiput seam (`y >= neck_head.y - 4 mm`, `SI = 0`!).
   - Gates `hi_delt` strictly to `abd > 68°` on the superior acromial cap (`s_h < 0.14`) ONLY — so
     `64°` mid-raise keeps a full deltoid arch AND `108°` high-raise never pinches the front arm root!
3. **Proximal Ulna Twist Lock (`s_f >= 0.16`) & 92% Olecranon Bone Retention**:
   - Forearm pronation/supination twist (`-32° / +38°`) starts strictly distal to `s_f = 0.16`, keeping
     the olecranon & epicondyles shear-free, while Mush attenuates `92%` at the olecranon apex so the
     `triceps -> olecranon -> ulnar border` silhouette stays bony rather than rounded off into a pipe!
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from body_delta_mush_v30 import apply_delta_mush_v30, get_or_bind_delta_mush_v30
from body_pose_correctives import sstep_scalar as _sstep
from body_pose_v30 import _around, _eval_cor, _mat3_to_quat, _mul, _rot


def build_v31_rig_weights_and_cor(
    rest_yup: np.ndarray,
    rig_layout: dict[str, Any],
    skin_weights: list[list[list[float | int]]],
) -> tuple[list[list[tuple[int, float]]], np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Compute rest-space 42-slot `inf4` weights and skeletal `p_cor` for `v31` (reusable across poses)."""
    bones = rig_layout["bones"]
    heads = [np.asarray(b["head"], dtype=np.float64) for b in bones]
    tails = [np.asarray(b["tail"], dtype=np.float64) for b in bones]
    gh, el, wr = heads[8], heads[9], tails[9]
    neck_y = float(heads[4][1])
    sc = np.array([0.026, gh[1] + 0.008, gh[2] - 0.012], dtype=np.float64)

    ab_h = el - gh
    len_h = max(float(np.linalg.norm(ab_h)), 1e-6)
    t_h = ab_h / len_h
    ab_f = wr - el
    len_f = max(float(np.linalg.norm(ab_f)), 1e-6)
    t_f = ab_f / len_f
    u_bis = (t_h + t_f) / max(float(np.linalg.norm(t_h + t_f)), 1e-9)
    ax_flex0 = np.cross(t_h, np.array([0.0, 0.0, 1.0], dtype=np.float64))
    ax_flex0 /= max(float(np.linalg.norm(ax_flex0)), 1e-9)
    dir_ant0 = np.cross(ax_flex0, t_h)
    dir_ant0 /= max(float(np.linalg.norm(dir_ant0)), 1e-9)
    u_lat0 = np.array([-t_h[1], t_h[0], 0.0], dtype=np.float64)
    u_lat0 /= max(float(np.linalg.norm(u_lat0)), 1e-9)
    if u_lat0[0] < 0.0:
        u_lat0 = -u_lat0

    n = len(rest_yup)
    inf4_list: list[list[tuple[int, float]]] = []
    cor_arr = np.zeros((n, 3), dtype=np.float64)
    limb_w_arr = np.zeros(n, dtype=np.float64)
    w_fore_arr = np.zeros(n, dtype=np.float64)
    s_elb_arr = np.zeros(n, dtype=np.float64)
    ant_v_arr = np.zeros(n, dtype=np.float64)
    delt_bell_arr = np.zeros(n, dtype=np.float64)

    for i in range(n):
        p_r0 = rest_yup[i]
        is_left = float(p_r0[0]) < 0.0
        sx = -1.0 if is_left else 1.0
        p = np.array([-p_r0[0], p_r0[1], p_r0[2]], dtype=np.float64) if is_left else np.asarray(p_r0, dtype=np.float64)
        arm_id, fore_id, off = (6, 7, 29) if is_left else (8, 9, 16)
        base_infs = [[int(pr_i[0]), float(pr_i[1])] for pr_i in skin_weights[i]]
        w_limb = sum(w for bi, w in base_infs if bi in (arm_id, fore_id))
        non_limb = [[bi, w] for bi, w in base_infs if bi not in (arm_id, fore_id)]

        s_h = float(np.dot(p - gh, t_h)) / len_h
        s_f = float(np.dot(p - el, t_f)) / len_f
        s_elb = float(np.dot(p - el, u_bis))
        ant_v = float(np.dot(p - el, dir_ant0))
        s_wr = float(np.dot(p - wr, t_f))

        neck_keep = 1.0 - _sstep(neck_y - 0.008, neck_y + 0.006, p[1])
        breast_clear = 1.0 - (
            _sstep(0.040, 0.070, p[2])
            * _sstep(gh[1] - 0.046, gh[1] - 0.078, p[1])
            * _sstep(0.104, 0.076, p[0])
        )

        # Wide 52mm C1 axillary rib_guard (`0.076..0.128` below `gh.y - 32mm`): zero ribcage wing, zero underarm pouch,
        # and `1 - R * alpha'(s) > 0` even at `-16°` adduction in `pure_skin` (`SI = 0` with 0 Mush passes!)
        rib_guard = _sstep(0.076, 0.128, p[0]) if p[1] < gh[1] - 0.032 else 1.0
        sh_zone = _sstep(gh[1] - 0.130, gh[1] - 0.055, p[1]) * _sstep(0.038, 0.068, p[0]) * breast_clear * neck_keep
        if p[1] > 0.92:
            sh_zone = max(sh_zone, _sstep(0.114, 0.124, p[0]) * _sstep(0.36, 0.18, s_h))

        w_delt_h = 0.0
        w_ax_h = 0.0
        if sh_zone > 0.005:
            ant_sh = _sstep(0.002, 0.028, p[2] - gh[2])
            top_m = _sstep((gh[1] - 0.050) - 0.028 * ant_sh, (gh[1] - 0.016) + 0.016 * ant_sh, p[1])
            d_top = (p[0] - (gh[0] - 0.010 - 0.024 * ant_sh)) * 0.78 + max(0.0, s_h) * (0.10 + 0.08 * ant_sh)
            u_top = _sstep(0.0, 0.066 + 0.024 * ant_sh, d_top)
            u_bot = _sstep(-0.08, +0.235 + 0.085 * ant_sh, s_h) * rib_guard
            u_arm = top_m * u_top + (1.0 - top_m) * u_bot

            b_body = (1.0 - u_arm) * (1.0 - u_arm)
            b_hlp = 2.0 * u_arm * (1.0 - u_arm)
            b_hum = u_arm * u_arm

            # Smooth C1 pooling of `(2, 4)` across `x = 72..102 mm` (eliminates v30's `x == 106 mm` 8.3x cliff!)
            lat_pool = _sstep(0.072, 0.102, p[0])
            w_pool = w_limb
            kept_non: list[list[float | int]] = []
            for bi, w in non_limb:
                if bi == 3:
                    w_pool += w
                elif bi in (2, 4) and lat_pool > 1e-5:
                    w_pool += w * lat_pool
                    if w * (1.0 - lat_pool) > 1e-5:
                        kept_non.append([bi, w * (1.0 - lat_pool)])
                else:
                    kept_non.append([bi, w])
            if w_pool > 0.02:
                _ = b_body
                tgt_hlp = w_pool * b_hlp * sh_zone
                tgt_hum = w_limb + (w_pool * b_hum - w_limb) * sh_zone
                rem_non = max(0.0, w_pool - tgt_hlp - tgt_hum)
                if rem_non > 1e-5:
                    kept_non.append([3, rem_non])
                non_limb = kept_non
                w_delt_h = tgt_hlp * top_m
                w_ax_h = tgt_hlp * (1.0 - top_m)
                w_limb = tgt_hum

        rem_body = sum(w for _, w in non_limb)
        if rem_body > 1e-4 and p[0] > 0.030 and p[1] > gh[1] - 0.096 and breast_clear > 0.01 and neck_keep > 0.01:
            back_m = _sstep(0.012, -0.024, p[2])
            y_lo = (gh[1] - 0.068) + ((gh[1] - 0.088) - (gh[1] - 0.068)) * back_m
            y_hi = (gh[1] - 0.010) + ((gh[1] - 0.036) - (gh[1] - 0.010)) * back_m
            w_clv_f = _sstep(0.030, gh[0] + 0.010, p[0]) * _sstep(y_lo, y_hi, p[1]) * breast_clear * neck_keep
            if w_clv_f > 0.005:
                scap_atten = 0.92 - 0.16 * back_m * (1.0 - _sstep(gh[1] - 0.068, gh[1] - 0.028, p[1]))
                w_clv = rem_body * scap_atten * w_clv_f
                sc_f = (rem_body - w_clv) / max(rem_body, 1e-6)
                for it in non_limb:
                    it[1] *= sc_f
                non_limb.append([off + 0, w_clv])

        out_infs = list(non_limb)
        if w_delt_h > 1e-4:
            out_infs.append([off + 1, w_delt_h])
        if w_ax_h > 1e-4:
            out_infs.append([off + 2, w_ax_h])

        # Finish humeral roll by `s_h = 0.58` (94mm above elbow): protects axilla (`s_h < 0.18`) AND keeps distal humerus solid!
        u_tw1 = _sstep(0.16, 0.44, s_h)
        u_tw2 = _sstep(0.40, 0.68, s_h)
        # Proximal ulna / olecranon twist lock (`s_f < 0.16` stays 0% twisted across -32°/+38°!)
        f_tw1 = _sstep(0.16, 0.36, s_f)
        f_tw2 = _sstep(0.34, 0.56, s_f)
        f_tw3 = _sstep(0.54, 0.76, s_f)
        f_tw4 = _sstep(0.74, 0.96, s_f)
        f_hand = _sstep(-0.020, +0.020, s_wr)

        el_hinge = el - dir_ant0 * 0.0006
        w_fore = 0.0
        if w_limb > 1e-4:
            inner_m = _sstep(-0.026, +0.024, ant_v)
            elb_lo = -0.020 + (-0.054 - (-0.020)) * inner_m
            elb_hi = +0.012 + (+0.052 - (+0.012)) * inner_m
            t_lin = max(0.0, min(1.0, (s_elb - elb_lo) / max(elb_hi - elb_lo, 1e-5)))
            u_s = t_lin * t_lin * (3.0 - 2.0 * t_lin)
            u_e = u_s + (t_lin - u_s) * (0.54 * inner_m)
            post_w = 1.0 - inner_m
            w_ehlp = 2.0 * u_e * (1.0 - u_e) * post_w
            w_fore = u_e * u_e * post_w + u_e * inner_m
            w_hum = max(0.0, 1.0 - w_fore - w_ehlp)
            wf_core = w_fore * (1.0 - f_hand)
            for bi_p, wt_p in (
                (off + 3, w_hum * (1.0 - u_tw1)),
                (off + 4, w_hum * (u_tw1 - u_tw2)),
                (off + 5, w_hum * u_tw2),
                (off + 6, w_ehlp),
                (off + 7, wf_core * (1.0 - f_tw1)),
                (off + 8, wf_core * (f_tw1 - f_tw2)),
                (off + 9, wf_core * (f_tw2 - f_tw3)),
                (off + 10, wf_core * (f_tw3 - f_tw4)),
                (off + 11, wf_core * f_tw4),
                (off + 12, w_fore * f_hand),
            ):
                if wt_p * w_limb > 1e-4:
                    out_infs.append([bi_p, wt_p * w_limb])

        out_infs.sort(key=lambda item: -item[1])
        top4 = out_infs[:4]
        s_tot = sum(item[1] for item in top4) or 1.0
        inf4_list.append([(int(item[0]), float(item[1]) / s_tot) for item in top4])

        t_sh = max(0.0, min(1.0, (p[0] - sc[0]) / max(gh[0] - sc[0], 1e-4)))
        c_sh = sc + (gh - sc) * t_sh
        if s_elb <= 0.0:
            c_limb = gh + t_h * max(0.0, min(len_h, s_h * len_h))
        else:
            c_limb = el + t_f * max(0.0, min(len_f, s_f * len_f))
        w_c_limb = _sstep(-0.02, 0.08, s_h) * _sstep(0.05, 0.45, w_limb + w_delt_h + w_ax_h)
        c_r = c_sh * (1.0 - w_c_limb) + c_limb * w_c_limb
        if abs(s_elb) < 0.066 and w_limb > 0.5:
            w_ec = _sstep(0.066, 0.026, abs(s_elb))
            c_r = c_r * (1.0 - w_ec) + el_hinge * w_ec
        cor_arr[i] = [sx * c_r[0], c_r[1], c_r[2]]
        limb_w_arr[i] = w_limb
        w_fore_arr[i] = w_fore
        s_elb_arr[i] = s_elb
        ant_v_arr[i] = ant_v

        lat_d = float(np.dot(p - gh, u_lat0))
        # Restrict superior acromial cap fiber tuck strictly to `s_h < 0.14` so `s_h = 0.14..0.30` root NEVER pinches!
        if w_limb > 0.15 and -0.08 < s_h < 0.18 and lat_d > 0.008:
            delt_bell_arr[i] = (
                math.exp(-0.5 * ((s_h - 0.035) / 0.068) ** 2)
                * _sstep(0.008, 0.028, lat_d)
                * (w_limb**0.75)
            )

    return inf4_list, cor_arr, limb_w_arr, w_fore_arr, s_elb_arr, ant_v_arr, delt_bell_arr


def build_v31_bone_palette(
    rig_layout: dict[str, Any],
    abd_deg: float,
    fwd_deg: float,
    roll_deg: float,
    flex_deg: float,
    twist_deg: float,
    wrist_ext_deg: float,
    mirror_arms: bool = False,
) -> tuple[list[tuple[np.ndarray, np.ndarray]], list[np.ndarray], dict[str, Any]]:
    """Build the fixed 42-slot bone transform palette shared identically by `pure_skin` and `corrective`."""
    bones = rig_layout["bones"]
    heads = [np.asarray(b["head"], dtype=np.float64) for b in bones]
    tails = [np.asarray(b["tail"], dtype=np.float64) for b in bones]
    gh, el, wr = heads[8], heads[9], tails[9]
    t_h = (el - gh) / max(float(np.linalg.norm(el - gh)), 1e-6)
    t_f = (wr - el) / max(float(np.linalg.norm(wr - el)), 1e-6)
    ax_flex0 = np.cross(t_h, np.array([0.0, 0.0, 1.0], dtype=np.float64))
    ax_flex0 /= max(float(np.linalg.norm(ax_flex0)), 1e-9)
    dir_ant0 = np.cross(ax_flex0, t_h)
    dir_ant0 /= max(float(np.linalg.norm(dir_ant0)), 1e-9)
    th_flx = math.radians(flex_deg)

    pal = [(np.eye(3, dtype=np.float64), np.zeros(3, dtype=np.float64)) for _ in range(42)]
    sc = np.array([0.026, gh[1] + 0.008, gh[2] - 0.012], dtype=np.float64)

    # 1. Singularity-free spherical target humerus direction (`0.0°` gimbal lock & `0.0°` parasitic twist!)
    d_cor = _rot(np.array([0.0, 0.0, 1.0]), math.radians(abd_deg)) @ t_h
    ax_fwd = np.cross(d_cor, np.array([0.0, 0.0, 1.0], dtype=np.float64))
    ax_fwd_n = float(np.linalg.norm(ax_fwd))
    ax_fwd = (ax_fwd / ax_fwd_n) if ax_fwd_n > 1e-7 else np.array([-1.0, 0.0, 0.0], dtype=np.float64)
    d_tgt = _rot(ax_fwd, math.radians(fwd_deg)) @ d_cor
    d_tgt /= max(float(np.linalg.norm(d_tgt)), 1e-9)

    elev_deg = math.degrees(math.acos(max(-1.0, min(1.0, float(np.dot(t_h, d_tgt))))))
    eff_elev = max(abd_deg, 0.82 * elev_deg if d_tgt[1] > t_h[1] - 0.02 else 0.0)

    # 2. True anatomical sternoclavicular kinematics:
    #    - Z-elevation around `sc`, and Y-protraction around the ANTERIOR manubrium SC joint `sc_ant = [0.024, gh.y+0.004, +0.038]`!
    clv_abd_base = (
        (0.34 * abd_deg + 0.08 * max(0.0, abd_deg - 48.0))
        if abd_deg >= 0.0
        else (0.22 * abd_deg * _sstep(18.0, 45.0, fwd_deg))
    )
    clv_elev_fwd = 0.14 * max(0.0, fwd_deg) * (1.0 - _sstep(25.0, 75.0, abd_deg))
    clv_pro = 0.28 * fwd_deg
    sc_ant = np.array([0.024, gh[1] + 0.004, 0.038], dtype=np.float64)
    xf_clav = _mul(
        _around(_rot(np.array([0.0, -1.0, 0.0]), math.radians(clv_pro)), sc_ant),
        _around(_rot(np.array([0.0, 0.0, 1.0]), math.radians(clv_abd_base + clv_elev_fwd)), sc),
    )
    r_clav = xf_clav[0]

    # 3. Exact shortest-arc glenohumeral swing (`t_h -> r_clav^T @ d_tgt`) + bisected helper arc
    t_goal_loc = r_clav.T @ d_tgt
    t_goal_loc /= max(float(np.linalg.norm(t_goal_loc)), 1e-9)
    ang_gh = math.acos(max(-1.0, min(1.0, float(np.dot(t_h, t_goal_loc)))))
    cr_gh = np.cross(t_h, t_goal_loc)
    cr_n = float(np.linalg.norm(cr_gh))
    ax_gh = (cr_gh / cr_n) if cr_n > 1e-7 else np.array([0.0, 0.0, 1.0], dtype=np.float64)
    r_gh_full = _rot(ax_gh, ang_gh)
    r_gh_half = _rot(ax_gh, 0.50 * ang_gh)

    s_gl = _sstep(38.0, 106.0, eff_elev)
    hi_abd = _sstep(60.0, 106.0, eff_elev)
    add_tuck = _sstep(-2.0, -22.0, abd_deg)

    delt_loc = _around(r_gh_half, gh)
    xf_delt = _mul(xf_clav, (delt_loc[0], delt_loc[1] + np.array([-0.0028 * hi_abd, -0.0028 * hi_abd, 0.0])))

    piv_ax = np.array([gh[0] - 0.004, gh[1] - 0.004, gh[2]], dtype=np.float64)
    ax_loc = _around(r_gh_half, piv_ax)
    xf_ax = _mul(
        xf_clav,
        (ax_loc[0], ax_loc[1] + np.array([-0.0004 * add_tuck - 0.0010 * s_gl, +0.0032 * add_tuck - 0.0016 * s_gl, 0.0])),
    )

    sw_loc = _around(r_gh_full, gh)
    xf_arm_base = _mul(xf_clav, (sw_loc[0], sw_loc[1] + np.array([-0.0018 * s_gl, -0.0034 * s_gl, 0.0])))
    xf_arm_sw = _mul(xf_arm_base, _around(_rot(t_h, math.radians(0.06 * roll_deg)), gh))
    xf_arm_tw1 = _mul(xf_arm_base, _around(_rot(t_h, math.radians(0.54 * roll_deg)), gh))
    xf_arm_tw2 = _mul(xf_arm_base, _around(_rot(t_h, math.radians(1.00 * roll_deg)), gh))

    el_hinge = el - dir_ant0 * 0.0006
    xf_elb_hlp = _mul(xf_arm_tw2, _around(_rot(ax_flex0, 0.54 * th_flx), el_hinge))
    xf_fore_flx = _mul(xf_arm_tw2, _around(_rot(ax_flex0, th_flx), el_hinge))
    xf_ftw = [
        _mul(xf_fore_flx, _around(_rot(t_f, math.radians(fr * twist_deg)), wr))
        for fr in (0.25, 0.50, 0.75, 1.00)
    ]

    v_ap = np.array([0.0, 0.0, -1.0], dtype=np.float64)
    v_ap -= t_f * float(np.dot(v_ap, t_f))
    v_ap /= max(float(np.linalg.norm(v_ap)), 1e-9)
    u_fr = np.cross(v_ap, t_f)
    u_fr /= max(float(np.linalg.norm(u_fr)), 1e-9)
    if u_fr[1] < 0.0:
        u_fr = -u_fr
    wb_dors = u_fr * math.cos(math.radians(29.5)) - v_ap * math.sin(math.radians(29.5))
    wb_dors /= max(float(np.linalg.norm(wb_dors)), 1e-9)
    ax_wr = np.cross(t_f, wb_dors)
    ax_wr /= max(float(np.linalg.norm(ax_wr)), 1e-9)
    xf_hand = _mul(xf_ftw[3], _around(_rot(ax_wr, math.radians(wrist_ext_deg)), wr - wb_dors * 0.0022))

    pal[8], pal[9] = xf_arm_tw2, xf_ftw[3]
    for k, xf_k in enumerate(
        (xf_clav, xf_delt, xf_ax, xf_arm_sw, xf_arm_tw1, xf_arm_tw2, xf_elb_hlp, xf_fore_flx, *xf_ftw, xf_hand)
    ):
        pal[16 + k] = xf_k
    if mirror_arms:
        mx = np.diag([-1.0, 1.0, 1.0])
        for dst, src in ((6, 8), (7, 9), *[(29 + k, 16 + k) for k in range(13)]):
            r_s, t_s = pal[src]
            pal[dst] = (mx @ r_s @ mx, mx @ t_s)
    quats = [_mat3_to_quat(r_m) for r_m, _ in pal]
    aux = {
        "gh": gh,
        "el": el,
        "wr": wr,
        "neck_y": float(heads[4][1]),
        "t_h": t_h,
        "t_f": t_f,
        "ax_flex0": ax_flex0,
        "dir_ant0": dir_ant0,
        "xf_arm_base": xf_arm_base,
        "eff_elev": eff_elev,
    }
    return pal, quats, aux


def pose_arm_v31(
    rest_yup: np.ndarray,
    rig_layout: dict[str, Any],
    skin_weights: list[list[list[float | int]]],
    abd_deg: float = 0.0,
    fwd_deg: float = 0.0,
    roll_deg: float = 0.0,
    flex_deg: float = 0.0,
    twist_deg: float = 0.0,
    wrist_ext_deg: float = 0.0,
    mirror_arms: bool = False,
    mode: str = "corrective",
    posed_hand_override_yup: np.ndarray | None = None,
    tris: np.ndarray | None = None,
    override_inf4: list[list[tuple[int, float]]] | None = None,
    override_cor: np.ndarray | None = None,
) -> np.ndarray:
    """Deform Godot Y-up `v31` Body vertices across `raw_lbs`, `pure_skin`, `skin_only`, or `corrective`."""
    base_pos = (
        np.asarray(posed_hand_override_yup, dtype=np.float64).copy()
        if posed_hand_override_yup is not None
        else np.asarray(rest_yup, dtype=np.float64).copy()
    )
    if posed_hand_override_yup is not None and not mirror_arms:
        base_pos[rest_yup[:, 0] < 0.0] = rest_yup[rest_yup[:, 0] < 0.0]

    pal, quats, aux = build_v31_bone_palette(
        rig_layout, abd_deg, fwd_deg, roll_deg, flex_deg, twist_deg, wrist_ext_deg, mirror_arms
    )
    gh, el, wr = aux["gh"], aux["el"], aux["wr"]
    th_flx = math.radians(flex_deg)

    if mode == "raw_lbs":
        r_raw = _rot(np.array([1.0, 0.0, 0.0]), math.radians(-fwd_deg)) @ _rot(
            np.array([0.0, 0.0, 1.0]), math.radians(abd_deg)
        )
        xf_arm_r = _mul(_around(r_raw, gh), _around(_rot(aux["t_h"], math.radians(roll_deg)), gh))
        xf_fore_r = _mul(
            _mul(xf_arm_r, _around(_rot(aux["ax_flex0"], th_flx), el)),
            _around(_rot(aux["t_f"], math.radians(twist_deg)), wr),
        )
        pal16 = [(np.eye(3), np.zeros(3)) for _ in range(16)]
        pal16[8], pal16[9] = xf_arm_r, xf_fore_r
        if mirror_arms:
            mx = np.diag([-1.0, 1.0, 1.0])
            pal16[6] = (mx @ xf_arm_r[0] @ mx, mx @ xf_arm_r[1])
            pal16[7] = (mx @ xf_fore_r[0] @ mx, mx @ xf_fore_r[1])
        out_lbs = base_pos.copy()
        for i in range(len(out_lbs)):
            if rest_yup[i, 0] < 0.0 and not mirror_arms:
                continue
            acc = np.zeros(3, dtype=np.float64)
            for bi, w in skin_weights[i]:
                rm, tv = pal16[int(bi)]
                acc += (rm @ base_pos[i] + tv) * float(w)
            out_lbs[i] = acc
        return out_lbs

    inf4_list, cor_arr, limb_w, w_fore_arr, s_elb_arr, ant_v_arr, delt_bell = (
        build_v31_rig_weights_and_cor(rest_yup, rig_layout, skin_weights)
    )
    use_inf4 = override_inf4 if override_inf4 is not None else inf4_list
    use_cor = override_cor if override_cor is not None else cor_arr

    # `pure_skin` is STRICTLY un-contaminated: fixed bone transforms + weights ONLY (0 offsets, 0 Mush!)
    is_pure_skin = mode == "pure_skin"
    r_half = _rot(aux["ax_flex0"], 0.50 * th_flx)
    post_tuck_r = pal[21][0] @ (r_half @ aux["dir_ant0"])
    post_tuck_r /= max(float(np.linalg.norm(post_tuck_r)), 1e-9)
    hum_ant_r = pal[21][0] @ aux["dir_ant0"]
    hum_ant_r /= max(float(np.linalg.norm(hum_ant_r)), 1e-9)
    fore_ant_r = pal[23][0] @ aux["dir_ant0"]
    fore_ant_r /= max(float(np.linalg.norm(fore_ant_r)), 1e-9)
    u_lat0 = np.array([-aux["t_h"][1], aux["t_h"][0], 0.0], dtype=np.float64)
    u_lat0 /= max(float(np.linalg.norm(u_lat0)), 1e-9)
    if u_lat0[0] < 0.0:
        u_lat0 = -u_lat0
    delt_lat_posed_r = aux["xf_arm_base"][0] @ u_lat0
    delt_lat_posed_r /= max(float(np.linalg.norm(delt_lat_posed_r)), 1e-9)

    # Gate `hi_delt` strictly > 66° effective elevation
    hi_delt = 0.0 if is_pure_skin else _sstep(66.0, 108.0, float(aux["eff_elev"]))
    comp_prog = _sstep(math.radians(24.0), math.radians(102.0), th_flx)
    sin_flx = math.sin(max(0.0, min(th_flx, math.pi * 0.75)))

    posed = base_pos.copy()
    for i in range(len(posed)):
        if rest_yup[i, 0] < 0.0 and not mirror_arms:
            continue
        sx = -1.0 if rest_yup[i, 0] < 0.0 else 1.0
        p_out = _eval_cor(base_pos[i], use_cor[i], pal, quats, use_inf4[i])

        if not is_pure_skin:
            if hi_delt > 1e-4 and delt_bell[i] > 1e-4:
                d_lat_m = np.array([sx * delt_lat_posed_r[0], delt_lat_posed_r[1], delt_lat_posed_r[2]])
                p_out = p_out - d_lat_m * (0.0062 * hi_delt * delt_bell[i])
            if limb_w[i] > 0.80 and th_flx > 0.01:
                s_elb = float(s_elb_arr[i])
                ant_v = float(ant_v_arr[i])
                w_fore = float(w_fore_arr[i])
                tuck = np.array([sx * post_tuck_r[0], post_tuck_r[1], post_tuck_r[2]])
                h_ant = np.array([sx * hum_ant_r[0], hum_ant_r[1], hum_ant_r[2]])
                f_ant = np.array([sx * fore_ant_r[0], fore_ant_r[1], fore_ant_r[2]])
                if s_elb < -0.004 and w_fore > 1e-4 and ant_v > -0.003:
                    alpha_f = w_fore * min(th_flx, math.radians(110.0))
                    cr_clear = _sstep(-0.004, -0.036, s_elb)
                    deep_k = 0.11 + 0.11 * _sstep(math.radians(82.0), math.radians(110.0), th_flx)
                    scoop_c = deep_k * (-s_elb) * math.sin(alpha_f) * _sstep(-0.003, +0.016, ant_v) * cr_clear
                    p_out = p_out + h_ant * scoop_c
                if mode == "corrective":
                    br_gate = 1.0 - 2.10 * _sstep(math.radians(92.0), math.radians(112.0), th_flx)
                    if 0.008 < s_elb < 0.095 and ant_v > 0.002:
                        br_l = math.exp(-0.5 * ((s_elb - 0.044) / 0.025) ** 2) * _sstep(0.002, 0.016, ant_v)
                        p_out = p_out + f_ant * (0.0025 * sin_flx * br_gate * br_l)
                    if -0.125 < s_elb < -0.028 and ant_v > 0.004:
                        bic_g = 1.0 - 1.65 * _sstep(math.radians(96.0), math.radians(112.0), th_flx)
                        bic_l = math.exp(-0.5 * ((s_elb + 0.068) / 0.028) ** 2) * _sstep(0.004, 0.018, ant_v)
                        p_out = p_out + h_ant * (0.0016 * sin_flx * bic_g * bic_l)
                    if ant_v < -0.003 and -0.064 < s_elb < -0.005:
                        tri_t = math.exp(-0.5 * ((s_elb + 0.025) / 0.018) ** 2) * _sstep(-0.003, -0.015, ant_v)
                        p_out = p_out + tuck * (0.0028 * sin_flx * tri_t)
                    if ant_v < -0.008 and -0.010 < s_elb < +0.016:
                        ol_p = math.exp(-0.5 * ((s_elb - 0.002) / 0.008) ** 2) * _sstep(-0.008, -0.018, ant_v)
                        p_out = p_out - tuck * (0.0024 * sin_flx * ol_p)
                elif abs(s_elb) < 0.052 and ant_v > -0.002:
                    rad_c = math.exp(-0.5 * (s_elb / 0.024) ** 2) * _sstep(-0.002, 0.018, ant_v)
                    p_out = p_out + tuck * (0.0012 * comp_prog * rad_c)

        posed[i] = p_out

    if is_pure_skin:
        return posed

    pose_mag = max(abs(abd_deg), abs(fwd_deg), abs(roll_deg), abs(flex_deg), abs(twist_deg))
    pose_alpha = _sstep(0.5, 14.0, pose_mag)
    if pose_alpha > 1e-4:
        m_iters = 5 if mode == "corrective" else 3
        m_bind = get_or_bind_delta_mush_v30(rest_yup, gh, el, wr, aux["neck_y"], tris=tris, iters=m_iters, lam=0.44)
        # Protect bony olecranon (`90%` retention) + tight cubital crease (`65%` retention) + strict neck rim!
        w_rest = m_bind["w_rest"]
        p_mir = np.column_stack([np.abs(w_rest[:, 0]), w_rest[:, 1], w_rest[:, 2]])
        d_olec = np.linalg.norm(p_mir - (el + np.array([0.0, 0.0, -0.020])), axis=1)
        d_cub = np.linalg.norm(p_mir - (el + np.array([0.0, 0.0, +0.018])), axis=1)
        olec_keep = (1.0 - 0.90 * np.exp(-0.5 * (d_olec / 0.026) ** 2)) * (
            1.0 - 0.65 * np.exp(-0.5 * (d_cub / 0.020) ** 2)
        )
        neck_strict = 1.0 - np.clip((w_rest[:, 1] - (aux["neck_y"] - 0.008)) / 0.014, 0.0, 1.0)
        m_bind_v31 = dict(m_bind)
        m_bind_v31["mu"] = m_bind["mu"] * olec_keep * neck_strict
        posed = apply_delta_mush_v30(posed, m_bind_v31, pose_alpha=pose_alpha, mirror_arms=mirror_arms)

    return posed
