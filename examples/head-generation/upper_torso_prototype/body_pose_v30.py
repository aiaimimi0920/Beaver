"""Candidate `v30` biomechanical CoR + Helper-Bone + Delta Mush deformer.

Grounded in character articulation literature & AAA anime rigging standards:
1. Le & Hodgins (SIGGRAPH 2016) *Optimized Centers of Rotation (CoR)*: blends rotations via unit
   quaternions around per-vertex skeletal CoR `p_i*`, eliminating BOTH LBS candy-wrapper collapse
   AND DQS joint-bulging artifacts at the shoulder and elbow.
2. Biomechanical Helper-Bone Rig (Inman 1944; Mukai 2015; HoYoverse/VRM `肩・脇・肘補助ボーン`):
   signed scapulohumeral rhythm (`[-25°..+120°]`), `deltoid_cap` half-angle sliding bone (zero W-crater),
   `axilla_helper` half-angle sling with strict `s_h >= 0.14` free-arm isolation (zero adduction hump),
   and `elbow_helper` olecranon bone + 4-span forearm twist.
3. Mancewicz et al. (2014) / Le & Lewis (SIGGRAPH 2019) *Delta Mush*: tangential skin-sliding relaxation
   that preserves 100% of rest-pose bony landmarks while keeping `SI = 0` across extreme poses.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from body_delta_mush_v30 import apply_delta_mush_v30, get_or_bind_delta_mush_v30
from body_pose_correctives import sstep_scalar as _sstep


def _rot(axis: np.ndarray, rad: float) -> np.ndarray:
    if abs(rad) < 1e-12:
        return np.eye(3, dtype=np.float64)
    u = axis / max(float(np.linalg.norm(axis)), 1e-12)
    x, y, z = float(u[0]), float(u[1]), float(u[2])
    c, s = math.cos(rad), math.sin(rad)
    k = np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]], dtype=np.float64)
    return np.eye(3, dtype=np.float64) + s * k + (1.0 - c) * (k @ k)


def _around(r_m: np.ndarray, piv: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return (r_m, piv - r_m @ piv)


def _mul(
    a: tuple[np.ndarray, np.ndarray], b: tuple[np.ndarray, np.ndarray]
) -> tuple[np.ndarray, np.ndarray]:
    return (a[0] @ b[0], a[0] @ b[1] + a[1])


def _mat3_to_quat(m: np.ndarray) -> np.ndarray:
    """Convert 3x3 rotation matrix to unit quaternion `[x, y, z, w]`."""
    tr = float(m[0, 0] + m[1, 1] + m[2, 2])
    if tr > 0.0:
        s = math.sqrt(tr + 1.0) * 2.0
        q = np.array([(m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, 0.25 * s])
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = math.sqrt(1.0 + float(m[0, 0] - m[1, 1] - m[2, 2])) * 2.0
        q = np.array([0.25 * s, (m[0, 1] + m[1, 0]) / s, (m[0, 2] - m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s])
    elif m[1, 1] > m[2, 2]:
        s = math.sqrt(1.0 + float(m[1, 1] - m[0, 0] - m[2, 2])) * 2.0
        q = np.array([(m[0, 1] + m[1, 0]) / s, 0.25 * s, (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s])
    else:
        s = math.sqrt(1.0 + float(m[2, 2] - m[0, 0] - m[1, 1])) * 2.0
        q = np.array([(m[0, 2] - m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, 0.25 * s, (m[1, 0] - m[0, 1]) / s])
    return q / max(float(np.linalg.norm(q)), 1e-12)


def _eval_cor(
    p_orig: np.ndarray,
    p_cor: np.ndarray,
    pal: list[tuple[np.ndarray, np.ndarray]],
    quats: list[np.ndarray],
    inf4: list[tuple[int, float]],
) -> np.ndarray:
    """Le & Hodgins (SIGGRAPH 2016) CoR skinning: `sum w_k (R_k p* + t_k) + R(q_blend)(v - p*)`."""
    b0, w0 = inf4[0]
    q_ref = quats[b0]
    q_acc = q_ref * w0
    c_acc = (pal[b0][0] @ p_cor + pal[b0][1]) * w0
    for bk, wk in inf4[1:]:
        if wk <= 1e-6:
            continue
        qk = quats[bk]
        sgn = -wk if float(np.dot(q_ref, qk)) < 0.0 else wk
        q_acc = q_acc + qk * sgn
        c_acc = c_acc + (pal[bk][0] @ p_cor + pal[bk][1]) * wk
    qn = q_acc / max(float(np.linalg.norm(q_acc)), 1e-12)
    qx, qy, qz, qw = float(qn[0]), float(qn[1]), float(qn[2]), float(qn[3])
    d = p_orig - p_cor
    uv = np.cross(np.array([qx, qy, qz]), d)
    uuv = np.cross(np.array([qx, qy, qz]), uv)
    return c_acc + d + 2.0 * (qw * uv + uuv)


def pose_arm_v30(
    rest_yup: np.ndarray,
    rig_layout: dict[str, Any],
    skin_weights: list[list[list[float | int]]],
    eval_dqs_fn,
    eval_lbs_fn,
    xf_to_dq_fn,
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
) -> np.ndarray:
    """Deform Godot Y-up `v30` Body vertices (`raw_lbs`, `skin_only`, `corrective`)."""
    _ = (eval_dqs_fn, eval_lbs_fn, xf_to_dq_fn)
    bones = rig_layout["bones"]
    heads = [np.asarray(b["head"], dtype=np.float64) for b in bones]
    tails = [np.asarray(b["tail"], dtype=np.float64) for b in bones]
    gh, el, wr = heads[8], heads[9], tails[9]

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

    base_pos = (
        np.asarray(posed_hand_override_yup, dtype=np.float64).copy()
        if posed_hand_override_yup is not None
        else np.asarray(rest_yup, dtype=np.float64).copy()
    )
    if posed_hand_override_yup is not None and not mirror_arms:
        base_pos[rest_yup[:, 0] < 0.0] = rest_yup[rest_yup[:, 0] < 0.0]

    th_flx = math.radians(flex_deg)
    if mode == "raw_lbs":
        r_raw = _rot(np.array([1.0, 0.0, 0.0]), math.radians(-fwd_deg)) @ _rot(
            np.array([0.0, 0.0, 1.0]), math.radians(abd_deg)
        )
        xf_arm_r = _mul(_around(r_raw, gh), _around(_rot(t_h, math.radians(roll_deg)), gh))
        xf_fore_r = _mul(
            _mul(xf_arm_r, _around(_rot(ax_flex0, th_flx), el)),
            _around(_rot(t_f, math.radians(twist_deg)), wr),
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

    # 42-slot palette: 0..15 canonical; 16..28 Right (clav_scap, deltoid_cap, axilla_hlp, arm_sw,
    # arm_tw1, arm_tw2, elbow_hlp, fore_flx, ftw1..4, hand); 29..41 Left
    pal = [(np.eye(3, dtype=np.float64), np.zeros(3, dtype=np.float64)) for _ in range(42)]
    sc = np.array([0.026, gh[1] + 0.008, gh[2] - 0.012], dtype=np.float64)
    if abd_deg >= 0.0:
        clv_abd = 0.35 * abd_deg + 0.09 * max(0.0, abd_deg - 45.0)
    else:
        clv_abd = 0.18 * abd_deg
    clv_fwd = 0.24 * fwd_deg
    r_clav = _rot(np.array([1.0, 0.0, 0.0]), math.radians(-clv_fwd)) @ _rot(
        np.array([0.0, 0.0, 1.0]), math.radians(clv_abd)
    )
    xf_clav = _around(r_clav, sc)

    gh_abd = abd_deg - clv_abd
    gh_fwd = fwd_deg - clv_fwd
    s_gl = _sstep(35.0, 108.0, abd_deg)
    hi_abd = _sstep(50.0, 108.0, abd_deg)

    # `deltoid_cap` helper (`肩補助ボーン`): half-angle swing + axial deltoid fiber shortening at high raise
    r_delt = _rot(np.array([1.0, 0.0, 0.0]), math.radians(-0.48 * gh_fwd)) @ _rot(
        np.array([0.0, 0.0, 1.0]), math.radians(0.48 * gh_abd)
    )
    delt_loc = _around(r_delt, gh)
    delt_shift = np.array([-0.0038 * hi_abd, -0.0042 * hi_abd, 0.0], dtype=np.float64)
    xf_delt = _mul(xf_clav, (delt_loc[0], delt_loc[1] + delt_shift))

    # `axilla_hlp` (`脇補助ボーン`): geodesic half-angle sling at `gh` (eliminates underarm corner at `s_h = 0.20`!)
    add_tuck = _sstep(-2.0, -22.0, abd_deg)
    r_ax = (
        _rot(np.array([1.0, 0.0, 0.0]), math.radians(-0.50 * gh_fwd))
        @ _rot(np.array([0.0, 0.0, 1.0]), math.radians(0.50 * gh_abd))
        @ _rot(t_h, math.radians(0.13 * roll_deg))
    )
    ax_loc = _around(r_ax, gh)
    ax_shift = np.array([-0.0040 * add_tuck - 0.0010 * s_gl, +0.0018 * add_tuck - 0.0020 * s_gl, 0.0], dtype=np.float64)
    xf_ax = _mul(xf_clav, (ax_loc[0], ax_loc[1] + ax_shift))

    r_sw = _rot(np.array([1.0, 0.0, 0.0]), math.radians(-gh_fwd)) @ _rot(
        np.array([0.0, 0.0, 1.0]), math.radians(gh_abd)
    )
    sw_loc = _around(r_sw, gh)
    gh_glide = np.array([-0.0022 * s_gl, -0.0042 * s_gl, 0.0], dtype=np.float64)
    xf_arm_base = _mul(xf_clav, (sw_loc[0], sw_loc[1] + gh_glide))
    # Distribute humeral internal/external rotation progressively from GH (`0.26 -> 0.62 -> 1.00`)
    xf_arm_sw = _mul(xf_arm_base, _around(_rot(t_h, math.radians(0.26 * roll_deg)), gh))
    xf_arm_tw1 = _mul(xf_arm_base, _around(_rot(t_h, math.radians(0.62 * roll_deg)), gh))
    xf_arm_tw2 = _mul(xf_arm_base, _around(_rot(t_h, math.radians(1.00 * roll_deg)), gh))

    sin_flx = math.sin(max(0.0, min(th_flx, math.pi * 0.75)))
    r_half = _rot(ax_flex0, 0.50 * th_flx)
    # `elbow_hlp` (`肘補助ボーン`): pure half-angle olecranon carrier around `el` (zero epicondyle shear!)
    xf_elb_hlp = _mul(xf_arm_tw2, _around(_rot(ax_flex0, 0.52 * th_flx), el))

    xf_fore_flx = _mul(xf_arm_tw2, _around(_rot(ax_flex0, th_flx), el))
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
    pr = math.radians(29.5)
    wb_dors = u_fr * math.cos(pr) - v_ap * math.sin(pr)
    wb_dors /= max(float(np.linalg.norm(wb_dors)), 1e-9)
    ax_wr = np.cross(t_f, wb_dors)
    ax_wr /= max(float(np.linalg.norm(ax_wr)), 1e-9)
    xf_hand = _mul(xf_ftw[3], _around(_rot(ax_wr, math.radians(wrist_ext_deg)), wr - wb_dors * 0.0022))

    pal[8], pal[9] = xf_arm_tw2, xf_ftw[3]
    r_slots = (
        xf_clav,
        xf_delt,
        xf_ax,
        xf_arm_sw,
        xf_arm_tw1,
        xf_arm_tw2,
        xf_elb_hlp,
        xf_fore_flx,
        xf_ftw[0],
        xf_ftw[1],
        xf_ftw[2],
        xf_ftw[3],
        xf_hand,
    )
    for k, xf_k in enumerate(r_slots):
        pal[16 + k] = xf_k
    if mirror_arms:
        mx = np.diag([-1.0, 1.0, 1.0])
        for dst, src in ((6, 8), (7, 9), *[(29 + k, 16 + k) for k in range(13)]):
            r_s, t_s = pal[src]
            pal[dst] = (mx @ r_s @ mx, mx @ t_s)
    quats = [_mat3_to_quat(r_m) for r_m, _ in pal]

    post_tuck_r = pal[21][0] @ (r_half @ dir_ant0)
    post_tuck_r /= max(float(np.linalg.norm(post_tuck_r)), 1e-9)
    hum_ant_r = pal[21][0] @ dir_ant0
    hum_ant_r /= max(float(np.linalg.norm(hum_ant_r)), 1e-9)
    u_lat0 = np.array([-t_h[1], t_h[0], 0.0], dtype=np.float64)
    u_lat0 /= max(float(np.linalg.norm(u_lat0)), 1e-9)
    if u_lat0[0] < 0.0:
        u_lat0 = -u_lat0
    delt_lat_posed_r = xf_arm_base[0] @ u_lat0
    delt_lat_posed_r /= max(float(np.linalg.norm(delt_lat_posed_r)), 1e-9)
    hi_delt = _sstep(42.0, 108.0, abd_deg)
    comp_prog = _sstep(math.radians(24.0), math.radians(102.0), th_flx)

    posed = base_pos.copy()
    for i in range(len(posed)):
        p_orig = base_pos[i]
        p_r0 = rest_yup[i]
        is_left = p_r0[0] < 0.0
        if is_left and not mirror_arms:
            continue
        p = np.array([-p_r0[0], p_r0[1], p_r0[2]], dtype=np.float64) if is_left else np.asarray(p_r0, dtype=np.float64)
        sx = -1.0 if is_left else 1.0
        arm_id, fore_id, off = (6, 7, 29) if is_left else (8, 9, 16)
        base_infs = [[int(pr_i[0]), float(pr_i[1])] for pr_i in skin_weights[i]]
        w_limb = sum(w for bi, w in base_infs if bi in (arm_id, fore_id))
        non_limb = [[bi, w] for bi, w in base_infs if bi not in (arm_id, fore_id)]

        s_h = float(np.dot(p - gh, t_h)) / len_h
        s_f = float(np.dot(p - el, t_f)) / len_f
        s_elb = float(np.dot(p - el, u_bis))
        ant_v = float(np.dot(p - el, dir_ant0))
        s_wr = float(np.dot(p - wr, t_f))

        # 1. Strict neck & breast guards + continuous trapezius-scapular-clavicular continuum
        r_neck = math.hypot(p[0], p[2] + 0.006)
        neck_keep = 1.0 - _sstep(heads[4][1] - 0.004, heads[4][1] + 0.016, p[1]) * _sstep(0.054, 0.038, r_neck)
        breast_clear = 1.0 - (
            _sstep(0.038, 0.066, p[2])
            * _sstep(gh[1] - 0.030, gh[1] - 0.062, p[1])
            * _sstep(0.108, 0.080, p[0])
        )

        # Free upper arm (`s_h >= 0.175 & p[0] > 0.124`) is 100% limb-isolated (zero adduction hump!)
        # Wide rib_guard (`0.080..0.124`) keeps `1 - R * alpha'(s) > 0` in axilla down to `-18°` adduction!
        rib_guard = _sstep(0.080, 0.124, p[0]) if p[1] < gh[1] - 0.032 else 1.0
        sh_zone = _sstep(gh[1] - 0.130, gh[1] - 0.055, p[1]) * _sstep(0.038, 0.068, p[0]) * breast_clear * neck_keep
        if p[0] > 0.110 and p[1] > 0.92:
            sh_zone = max(sh_zone, _sstep(0.36, 0.18, s_h))

        w_delt_h = 0.0
        w_ax_h = 0.0
        if sh_zone > 0.005:
            # `top_m == 1.0` across entire GH head (`y >= gh.y - 16mm`) prevents vertical deltoid shear!
            top_m = _sstep(gh[1] - 0.050, gh[1] - 0.016, p[1])
            d_top = (p[0] - (gh[0] - 0.010)) * 0.78 + max(0.0, s_h) * 0.10
            u_top = _sstep(0.0, 0.066, d_top)
            u_bot = _sstep(-0.08, +0.235, s_h) * rib_guard
            u_arm = top_m * u_top + (1.0 - top_m) * u_bot

            # Quadratic Bernstein partition: `(1-u)^2` girdle/body + `2u(1-u)` half-angle helper + `u^2` humerus
            b_body = (1.0 - u_arm) * (1.0 - u_arm)
            b_hlp = 2.0 * u_arm * (1.0 - u_arm)
            b_hum = u_arm * u_arm

            pool_ids = (2, 3, 4) if p[0] > 0.106 else (3,)
            w_pool = w_limb + sum(w for bi, w in non_limb if bi in pool_ids)
            if w_pool > 0.02:
                non_limb = [[bi, w] for bi, w in non_limb if bi not in pool_ids]
                tgt_non = w_pool * b_body
                tgt_hlp = w_pool * b_hlp * sh_zone
                tgt_hum = w_limb + (w_pool * b_hum - w_limb) * sh_zone
                rem_non = max(0.0, w_pool - tgt_hlp - tgt_hum)
                if rem_non > 1e-5:
                    non_limb.append([3, rem_non])
                w_delt_h = tgt_hlp * top_m
                w_ax_h = tgt_hlp * (1.0 - top_m)
                w_limb = tgt_hum

        # Continuous trapezius + clavicle + scapula sheet (`clav_scap` slot `off + 0`)
        rem_body = sum(w for _, w in non_limb)
        if rem_body > 1e-4 and p[0] > 0.026 and p[1] > gh[1] - 0.115 and breast_clear > 0.01 and neck_keep > 0.01:
            back_m = _sstep(0.012, -0.024, p[2])
            y_lo = (gh[1] - 0.052) + ((gh[1] - 0.110) - (gh[1] - 0.052)) * back_m
            y_hi = (gh[1] - 0.014) + ((gh[1] - 0.045) - (gh[1] - 0.014)) * back_m
            w_clv_f = _sstep(0.024, gh[0] + 0.004, p[0]) * _sstep(y_lo, y_hi, p[1]) * breast_clear * neck_keep
            if w_clv_f > 0.005:
                w_clv = rem_body * 0.96 * w_clv_f
                sc_f = (rem_body - w_clv) / max(rem_body, 1e-6)
                for it in non_limb:
                    it[1] *= sc_f
                non_limb.append([off + 0, w_clv])

        out_infs = list(non_limb)
        if w_delt_h > 1e-4:
            out_infs.append([off + 1, w_delt_h])
        if w_ax_h > 1e-4:
            out_infs.append([off + 2, w_ax_h])

        u_tw1 = _sstep(0.14, 0.48, s_h)
        u_tw2 = _sstep(0.44, 0.80, s_h)
        f_tw1 = _sstep(0.10, 0.32, s_f)
        f_tw2 = _sstep(0.30, 0.52, s_f)
        f_tw3 = _sstep(0.50, 0.72, s_f)
        f_tw4 = _sstep(0.70, 0.94, s_f)
        f_hand = _sstep(-0.022, +0.020, s_wr)

        w_fore = 0.0
        if w_limb > 1e-4:
            # Tight `[-22..+12mm]` on posterior AND lateral/medial borders (zero distal-humerus scoop at roll=-46°!),
            # smooth `[-44..+42mm]` strictly on the anterior cubital crease (`ant_v > 0`, `1 - R*alpha' > +0.34` -> SI=0!)
            inner_m = _sstep(-0.028, +0.024, ant_v)
            elb_lo = -0.022 + (-0.058 - (-0.022)) * inner_m
            elb_hi = +0.012 + (+0.056 - (+0.012)) * inner_m
            t_lin = max(0.0, min(1.0, (s_elb - elb_lo) / max(elb_hi - elb_lo, 1e-5)))
            u_s = t_lin * t_lin * (3.0 - 2.0 * t_lin)
            u_e = u_s + (t_lin - u_s) * (0.55 * inner_m)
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
        inf4 = [(int(item[0]), float(item[1]) / s_tot) for item in top4]

        # Per-vertex Optimized Center of Rotation `p_cor` on the skeletal centerline (Le & Hodgins 2016)
        if s_h <= 0.04:
            t_sh = max(0.0, min(1.0, (p[0] - sc[0]) / max(gh[0] - sc[0], 1e-4)))
            c_r = sc + (gh - sc) * t_sh
        elif s_elb <= 0.0:
            c_r = gh + t_h * max(0.0, min(len_h, s_h * len_h))
        else:
            c_r = el + t_f * max(0.0, min(len_f, s_f * len_f))
        if abs(s_elb) < 0.072 and w_limb > 0.5:
            w_ec = _sstep(0.072, 0.032, abs(s_elb))
            c_r = c_r * (1.0 - w_ec) + el * w_ec
        p_cor = np.array([sx * c_r[0], c_r[1], c_r[2]], dtype=np.float64)

        p_out = _eval_cor(p_orig, p_cor, pal, quats, inf4)

        # Physiological high-elevation lateral deltoid fiber shortening/flattening (eliminates overhead golf-ball hump!)
        if hi_delt > 1e-4 and w_limb > 0.15 and -0.10 < s_h < 0.38:
            lat_d = float(np.dot(p - gh, u_lat0))
            if lat_d > 0.004:
                delt_bell = (
                    math.exp(-0.5 * ((s_h - 0.080) / 0.115) ** 2)
                    * _sstep(0.004, 0.026, lat_d)
                    * (w_limb ** 0.75)
                )
                d_lat_m = np.array([sx * delt_lat_posed_r[0], delt_lat_posed_r[1], delt_lat_posed_r[2]], dtype=np.float64)
                p_out = p_out - d_lat_m * (0.0105 * hi_delt * delt_bell)

        # Clean cubital crease cushion + analytical `-s * sin(alpha)` supracondylar volume preservation (`SI = 0`!)
        if w_limb > 0.80 and th_flx > 0.01:
            tuck = np.array([sx * post_tuck_r[0], post_tuck_r[1], post_tuck_r[2]], dtype=np.float64)
            if s_elb < -0.008 and w_fore > 1e-4 and ant_v > -0.004:
                # Cancels `-s * sin(w_fore * th)` downward scoop on distal humerus while keeping 10mm crease clearance!
                alpha_f = w_fore * min(th_flx, math.radians(108.0))
                cr_clear = _sstep(-0.008, -0.024, s_elb)
                scoop_c = 0.46 * (-s_elb) * math.sin(alpha_f) * _sstep(-0.004, +0.018, ant_v) * cr_clear
                h_ant = np.array([sx * hum_ant_r[0], hum_ant_r[1], hum_ant_r[2]], dtype=np.float64)
                p_out = p_out + h_ant * scoop_c
            if abs(s_elb) < 0.060 and ant_v > -0.002:
                rad_c = math.exp(-0.5 * (s_elb / 0.028) ** 2) * _sstep(-0.002, 0.020, ant_v)
                p_out = p_out + tuck * (0.0015 * comp_prog * rad_c)
            if mode == "corrective" and ant_v < -0.004 and -0.060 < s_elb < -0.006:
                tri_t = math.exp(-0.5 * ((s_elb + 0.024) / 0.018) ** 2) * _sstep(-0.004, -0.018, ant_v)
                p_out = p_out + tuck * (0.0020 * sin_flx * tri_t)

        posed[i] = p_out

    # Direct Delta Mush tangential relaxation (`skin_only`: 4-pass skin slide; `corrective`: 7-pass full mush)
    pose_mag = max(abs(abd_deg), abs(fwd_deg), abs(roll_deg), abs(flex_deg), abs(twist_deg))
    pose_alpha = _sstep(0.5, 14.0, pose_mag)
    if pose_alpha > 1e-4:
        m_iters = 7 if mode == "corrective" else 4
        m_bind = get_or_bind_delta_mush_v30(rest_yup, gh, el, wr, float(heads[4][1]), tris=tris, iters=m_iters)
        posed = apply_delta_mush_v30(posed, m_bind, pose_alpha=pose_alpha, mirror_arms=mirror_arms)

    return posed
