"""Reusable local DQS & pose-space corrective deformation for shoulder/axilla, elbow, and forearm.

Keeps Beaver's canonical 16-bone Schema-1 skeleton contract untouched while separating
scapulohumeral shoulder glide, humeral/forearm mid-shaft twist, progressive cubital compression,
and ulna-anchored olecranon wrapping across `raw_lbs`, `skin_only`, and `corrective` modes.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from body_pose_correctives import apply_elbow_and_shoulder_correctives, sstep_scalar
from body_pose_v30 import pose_arm_v30
from body_pose_v31 import pose_arm_v31

_sstep = sstep_scalar


def _rot_basis(axis: np.ndarray, rad: float) -> np.ndarray:
    if abs(rad) < 1e-12:
        return np.eye(3, dtype=np.float64)
    u = axis / max(float(np.linalg.norm(axis)), 1e-12)
    x, y, z = float(u[0]), float(u[1]), float(u[2])
    c, s = math.cos(rad), math.sin(rad)
    k = np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]], dtype=np.float64)
    return np.eye(3, dtype=np.float64) + s * k + (1.0 - c) * (k @ k)


def _mat_to_quat(r_mat: np.ndarray) -> np.ndarray:
    tr = float(r_mat[0, 0] + r_mat[1, 1] + r_mat[2, 2])
    if tr > 0.0:
        s = 2.0 * math.sqrt(tr + 1.0)
        q = np.array(
            [
                (r_mat[2, 1] - r_mat[1, 2]) / s,
                (r_mat[0, 2] - r_mat[2, 0]) / s,
                (r_mat[1, 0] - r_mat[0, 1]) / s,
                0.25 * s,
            ],
            dtype=np.float64,
        )
    elif r_mat[0, 0] > r_mat[1, 1] and r_mat[0, 0] > r_mat[2, 2]:
        s = 2.0 * math.sqrt(1.0 + r_mat[0, 0] - r_mat[1, 1] - r_mat[2, 2])
        q = np.array(
            [
                0.25 * s,
                (r_mat[0, 1] + r_mat[1, 0]) / s,
                (r_mat[0, 2] + r_mat[2, 0]) / s,
                (r_mat[2, 1] - r_mat[1, 2]) / s,
            ],
            dtype=np.float64,
        )
    elif r_mat[1, 1] > r_mat[2, 2]:
        s = 2.0 * math.sqrt(1.0 + r_mat[1, 1] - r_mat[0, 0] - r_mat[2, 2])
        q = np.array(
            [
                (r_mat[0, 1] + r_mat[1, 0]) / s,
                0.25 * s,
                (r_mat[1, 2] + r_mat[2, 1]) / s,
                (r_mat[0, 2] - r_mat[2, 0]) / s,
            ],
            dtype=np.float64,
        )
    else:
        s = 2.0 * math.sqrt(1.0 + r_mat[2, 2] - r_mat[0, 0] - r_mat[1, 1])
        q = np.array(
            [
                (r_mat[0, 2] + r_mat[2, 0]) / s,
                (r_mat[1, 2] + r_mat[2, 1]) / s,
                0.25 * s,
                (r_mat[1, 0] - r_mat[0, 1]) / s,
            ],
            dtype=np.float64,
        )
    return q / max(float(np.linalg.norm(q)), 1e-12)


def _xf_to_dq(r_mat: np.ndarray, t_vec: np.ndarray) -> np.ndarray:
    qx, qy, qz, qw = _mat_to_quat(r_mat)
    tx, ty, tz = float(t_vec[0]), float(t_vec[1]), float(t_vec[2])
    qex = 0.5 * (tx * qw + ty * qz - tz * qy)
    qey = 0.5 * (-tx * qz + ty * qw + tz * qx)
    qez = 0.5 * (tx * qy - ty * qx + tz * qw)
    qew = 0.5 * (-tx * qx - ty * qy - tz * qz)
    return np.array([qx, qy, qz, qw, qex, qey, qez, qew], dtype=np.float64)


def _eval_dqs(
    p: np.ndarray, dqs: list[np.ndarray], infs: list[tuple[int, float]]
) -> np.ndarray:
    b0, w0 = infs[0]
    r = dqs[b0]
    acc = r * w0
    for bi, w in infs[1:]:
        if w <= 1e-7:
            continue
        d = dqs[bi]
        dot = float(r[0] * d[0] + r[1] * d[1] + r[2] * d[2] + r[3] * d[3])
        acc = acc + d * (-w if dot < 0.0 else w)
    inv = 1.0 / max(
        math.sqrt(float(acc[0] ** 2 + acc[1] ** 2 + acc[2] ** 2 + acc[3] ** 2)), 1e-9
    )
    acc *= inv
    qx, qy, qz, qw, qex, qey, qez, qew = acc.tolist()
    tx = 2.0 * (-qew * qx + qex * qw - qey * qz + qez * qy)
    ty = 2.0 * (-qew * qy + qex * qz + qey * qw - qez * qx)
    tz = 2.0 * (-qew * qz - qex * qy + qey * qx + qez * qw)
    qv = np.array([qx, qy, qz], dtype=np.float64)
    uv = np.cross(qv, p)
    uuv = np.cross(qv, uv)
    return p + 2.0 * (qw * uv + uuv) + np.array([tx, ty, tz], dtype=np.float64)


def _eval_lbs(
    p: np.ndarray,
    pal: list[tuple[np.ndarray, np.ndarray]],
    infs: list[tuple[int, float]],
) -> np.ndarray:
    acc = np.zeros(3, dtype=np.float64)
    for bi, w in infs:
        if w <= 1e-7:
            continue
        rm, tv = pal[bi]
        acc = acc + (rm @ p + tv) * w
    return acc


def pose_arm_local_dqs(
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
    shoulder_profile: str = "v29",
    elbow_profile: str = "v29",
    mode: str = "corrective",
    hand_open: float = 0.0,
    hand_open_delta_yup: np.ndarray | None = None,
    posed_hand_override_yup: np.ndarray | None = None,
    tris: np.ndarray | None = None,
) -> np.ndarray:
    """Deform Godot Y-up rest Body vertices across `raw_lbs`, `skin_only`, or `corrective` modes."""
    if shoulder_profile == "v31" or elbow_profile == "v31":
        if posed_hand_override_yup is None and hand_open_delta_yup is not None and abs(hand_open) > 1e-5:
            posed_hand_override_yup = np.asarray(rest_yup, dtype=np.float64) + np.asarray(hand_open_delta_yup, dtype=np.float64) * max(0.0, min(1.0, float(hand_open)))
        return pose_arm_v31(
            rest_yup, rig_layout, skin_weights, abd_deg, fwd_deg, roll_deg,
            flex_deg, twist_deg, wrist_ext_deg, mirror_arms, mode, posed_hand_override_yup, tris,
        )
    if shoulder_profile == "v30" or elbow_profile == "v30":
        if posed_hand_override_yup is None and hand_open_delta_yup is not None and abs(hand_open) > 1e-5:
            ho_c = max(0.0, min(1.0, float(hand_open)))
            posed_hand_override_yup = np.asarray(rest_yup, dtype=np.float64) + np.asarray(hand_open_delta_yup, dtype=np.float64) * ho_c
        return pose_arm_v30(
            rest_yup=rest_yup,
            rig_layout=rig_layout,
            skin_weights=skin_weights,
            eval_dqs_fn=_eval_dqs,
            eval_lbs_fn=_eval_lbs,
            xf_to_dq_fn=_xf_to_dq,
            abd_deg=abd_deg,
            fwd_deg=fwd_deg,
            roll_deg=roll_deg,
            flex_deg=flex_deg,
            twist_deg=twist_deg,
            wrist_ext_deg=wrist_ext_deg,
            mirror_arms=mirror_arms,
            mode=mode,
            posed_hand_override_yup=posed_hand_override_yup,
            tris=tris,
        )
    prof = "v28" if shoulder_profile == "v28" or elbow_profile == "v28" else "v29"
    bones = rig_layout["bones"]
    heads = [np.asarray(b["head"], dtype=np.float64) for b in bones]
    tails = [np.asarray(b["tail"], dtype=np.float64) for b in bones]
    gh = heads[8]
    el = heads[9]
    wr = tails[9]

    # In v29, pivot `sc` sits at the upper scapulothoracic-clavicular center (`gh.y + 6mm`),
    # preventing throat-pivoted lever swing from pushing the lower armpit outward at 102°!
    sc = (
        np.array([0.024, tails[3][1] - 0.008, tails[3][2] + 0.018], dtype=np.float64)
        if prof == "v28"
        else np.array([0.044, gh[1] + 0.006, gh[2] - 0.006], dtype=np.float64)
    )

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

    def around(r_m: np.ndarray, piv: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return (r_m, piv - r_m @ piv)

    def mul(
        a: tuple[np.ndarray, np.ndarray], b: tuple[np.ndarray, np.ndarray]
    ) -> tuple[np.ndarray, np.ndarray]:
        return (a[0] @ b[0], a[0] @ b[1] + a[1])

    ho_w = max(0.0, min(1.0, float(hand_open)))
    base_pos = np.asarray(rest_yup, dtype=np.float64).copy()
    if hand_open_delta_yup is not None and ho_w > 1e-5:
        delta = np.asarray(hand_open_delta_yup, dtype=np.float64)
        if mirror_arms:
            base_pos = base_pos + delta * ho_w
        else:
            rmask = base_pos[:, 0] >= 0.0
            base_pos[rmask] = base_pos[rmask] + delta[rmask] * ho_w

    th_flx = math.radians(flex_deg)
    if mode == "raw_lbs":
        r_arm_raw = _rot_basis(np.array([1.0, 0.0, 0.0]), math.radians(-fwd_deg)) @ _rot_basis(
            np.array([0.0, 0.0, 1.0]), math.radians(abd_deg)
        )
        xf_arm_r = mul(around(r_arm_raw, gh), around(_rot_basis(t_h, math.radians(roll_deg)), gh))
        xf_fore_r = mul(
            mul(xf_arm_r, around(_rot_basis(ax_flex0, th_flx), el)),
            around(_rot_basis(t_f, math.radians(twist_deg)), wr),
        )
        pal16 = [(np.eye(3), np.zeros(3)) for _ in range(16)]
        pal16[8], pal16[9] = xf_arm_r, xf_fore_r
        if mirror_arms:
            mx = np.diag([-1.0, 1.0, 1.0])
            pal16[6] = (mx @ xf_arm_r[0] @ mx, mx @ xf_arm_r[1])
            pal16[7] = (mx @ xf_fore_r[0] @ mx, mx @ xf_fore_r[1])
        out_lbs = base_pos.copy()
        for i in range(len(out_lbs)):
            if out_lbs[i, 0] < 0.0 and not mirror_arms:
                continue
            acc = np.zeros(3, dtype=np.float64)
            for bi, w in skin_weights[i]:
                rm, tv = pal16[int(bi)]
                acc += (rm @ base_pos[i] + tv) * float(w)
            out_lbs[i] = acc
        return out_lbs

    # 36-slot palette (0..15 canonical; 16..25 Right; 26..35 Left; includes 4-span forearm twist!)
    pal = [(np.eye(3, dtype=np.float64), np.zeros(3, dtype=np.float64)) for _ in range(36)]
    clv_abd = (0.32 if prof == "v28" else 0.34) * max(0.0, abd_deg)
    clv_fwd = 0.22 * fwd_deg
    r_clav = _rot_basis(np.array([1.0, 0.0, 0.0]), math.radians(-clv_fwd)) @ _rot_basis(
        np.array([0.0, 0.0, 1.0]), math.radians(clv_abd)
    )
    xf_clav = around(r_clav, sc)
    r_sw = _rot_basis(
        np.array([1.0, 0.0, 0.0]), math.radians(-(fwd_deg - clv_fwd))
    ) @ _rot_basis(np.array([0.0, 0.0, 1.0]), math.radians(abd_deg - clv_abd))
    # Subtle arthrokinematic inferior humeral-head slide at high abduction (avoids subacromial hump without dropping armpit)
    gh_glide = (
        np.zeros(3, dtype=np.float64)
        if prof == "v28"
        else np.array(
            [-0.0018 * _sstep(42.0, 102.0, abd_deg), -0.0032 * _sstep(42.0, 102.0, abd_deg), 0.0],
            dtype=np.float64,
        )
    )
    sw_loc = around(r_sw, gh)
    xf_arm_sw = mul(xf_clav, (sw_loc[0], sw_loc[1] + gh_glide))
    xf_arm_tw1 = mul(xf_arm_sw, around(_rot_basis(t_h, math.radians(0.46 * roll_deg)), gh))
    xf_arm_tw2 = mul(xf_arm_sw, around(_rot_basis(t_h, math.radians(1.00 * roll_deg)), gh))

    r_half = _rot_basis(ax_flex0, 0.5 * th_flx)
    xf_fore_flx = mul(xf_arm_tw2, around(_rot_basis(ax_flex0, th_flx), el))
    tw_fracs = (0.32, 0.66, 1.00, 1.00) if prof == "v28" else (0.25, 0.50, 0.75, 1.00)
    xf_ftw = [
        mul(xf_fore_flx, around(_rot_basis(t_f, math.radians(fr * twist_deg)), wr))
        for fr in tw_fracs
    ]

    v_ap = np.array([0.0, 0.0, -1.0], dtype=np.float64)
    v_ap -= t_f * float(np.dot(v_ap, t_f))
    v_ap /= max(float(np.linalg.norm(v_ap)), 1e-9)
    u_fr = np.cross(v_ap, t_f)
    u_fr /= max(float(np.linalg.norm(u_fr)), 1e-9)
    if u_fr[1] < 0.0:
        u_fr = -u_fr
    pr = math.radians(21.5 if prof == "v28" else 31.0)
    wb1 = u_fr * math.cos(pr) - v_ap * math.sin(pr)
    wb1 /= max(float(np.linalg.norm(wb1)), 1e-9)
    ax_wr = np.cross(t_f, wb1)
    ax_wr /= max(float(np.linalg.norm(ax_wr)), 1e-9)
    xf_hand = mul(xf_ftw[3], around(_rot_basis(ax_wr, math.radians(wrist_ext_deg)), wr))

    pal[8], pal[9] = xf_arm_tw2, xf_ftw[3]
    pal[16], pal[17], pal[18], pal[19] = xf_clav, xf_arm_sw, xf_arm_tw1, xf_arm_tw2
    pal[20], pal[21], pal[22], pal[23], pal[24], pal[25] = (
        xf_fore_flx,
        xf_ftw[0],
        xf_ftw[1],
        xf_ftw[2],
        xf_ftw[3],
        xf_hand,
    )
    if mirror_arms:
        mx = np.diag([-1.0, 1.0, 1.0])
        for dst, src in ((6, 8), (7, 9), *[(26 + k, 16 + k) for k in range(10)]):
            r_s, t_s = pal[src]
            pal[dst] = (mx @ r_s @ mx, mx @ t_s)
    dqs = [_xf_to_dq(r_m, t_v) for r_m, t_v in pal]

    hi_sup_r = pal[16][0] @ np.array([0.30, 0.95, -0.08], dtype=np.float64)
    hi_sup_r /= max(float(np.linalg.norm(hi_sup_r)), 1e-9)
    lat_dir_r = pal[16][0] @ np.array([0.28, 0.76, -0.58], dtype=np.float64)
    lat_dir_r /= max(float(np.linalg.norm(lat_dir_r)), 1e-9)
    post_tuck_r = pal[19][0] @ (r_half @ dir_ant0)
    post_tuck_r /= max(float(np.linalg.norm(post_tuck_r)), 1e-9)
    bic_ant_r = pal[19][0] @ dir_ant0
    bic_ant_r /= max(float(np.linalg.norm(bic_ant_r)), 1e-9)
    br_ant_r = pal[20][0] @ dir_ant0
    br_ant_r /= max(float(np.linalg.norm(br_ant_r)), 1e-9)
    t_h_posed_r = pal[19][0] @ t_h
    t_h_posed_r /= max(float(np.linalg.norm(t_h_posed_r)), 1e-9)
    u_out0 = np.cross(np.array([0.0, 0.0, -1.0], dtype=np.float64), t_h)
    u_out0 /= max(float(np.linalg.norm(u_out0)), 1e-9)
    if u_out0[1] < 0.0:
        u_out0 = -u_out0
    u_out_posed_r = pal[17][0] @ u_out0
    u_out_posed_r /= max(float(np.linalg.norm(u_out_posed_r)), 1e-9)

    posed = base_pos.copy()
    for i in range(len(posed)):
        p_orig = base_pos[i]
        p_r0 = rest_yup[i]
        is_left = p_r0[0] < 0.0
        if is_left and not mirror_arms:
            continue
        p = np.array([-p_r0[0], p_r0[1], p_r0[2]], dtype=np.float64) if is_left else np.asarray(p_r0, dtype=np.float64)
        arm_id, fore_id, off = (6, 7, 26) if is_left else (8, 9, 16)
        base_infs = [[int(pr_i[0]), float(pr_i[1])] for pr_i in skin_weights[i]]
        w_limb = sum(w for bi, w in base_infs if bi in (arm_id, fore_id))
        non_limb = [[bi, w] for bi, w in base_infs if bi not in (arm_id, fore_id)]

        d_glen = (p[0] - (gh[0] - (0.017 if prof == "v28" else 0.019))) * 0.984 - (
            p[1] - gh[1]
        ) * 0.178
        if prof == "v28":
            hood_w = max(
                _sstep(gh[1] - 0.010, gh[1] + 0.022, p[1]),
                0.72 * _sstep(gh[1] - 0.034, gh[1] + 0.008, p[1]) * _sstep(0.008, -0.028, p[2]),
            )
            fold_w = _sstep(0.014, 0.036, abs(p[2] - gh[2]))
            ax_lo = -0.012 + (-0.017 - (-0.012)) * fold_w
            ax_hi = 0.028 + (0.038 - 0.028) * fold_w
            glen_lo = ax_lo + (-0.026 - ax_lo) * hood_w
            glen_hi = ax_hi + (0.064 - ax_hi) * hood_w
            glen_zone = (
                _sstep(gh[1] - 0.088, gh[1] - 0.036, p[1])
                * _sstep(0.040, 0.078, p[0])
                * _sstep(glen_hi + 0.032, glen_hi, d_glen)
            )
        else:
            # v29: Wide superior/dorsal scapulohumeral ramp + A-pose-aligned axillary ramp (never invades breast!)
            dy_up = p[1] - gh[1]
            d_glen = (p[0] - (gh[0] - 0.014)) - (
                0.20 * dy_up if dy_up >= 0.0 else -0.26 * (-dy_up)
            )
            hood_w = max(
                _sstep(gh[1] - 0.008, gh[1] + 0.022, p[1]) * _sstep(0.052, 0.022, p[2]),
                0.86 * _sstep(gh[1] - 0.036, gh[1] + 0.006, p[1]) * _sstep(0.006, -0.026, p[2]),
            )
            ax_lo = -0.005
            ax_hi = +0.048
            glen_lo = ax_lo + (-0.044 - ax_lo) * hood_w
            glen_hi = ax_hi + (+0.058 - ax_hi) * hood_w
            glen_zone = (
                _sstep(gh[1] - 0.068, gh[1] - 0.028, p[1])
                * _sstep(0.046, 0.078, p[0])
                * _sstep(glen_hi + 0.032, glen_hi, d_glen)
            )

        # True breast-mound guard (`z > +44mm, y < gh.y - 36mm, x < 104mm`): never touches anterior axillary fold!
        breast_clear = 1.0 - (
            _sstep(0.044, 0.068, p[2])
            * _sstep(gh[1] - 0.034, gh[1] - 0.062, p[1])
            * _sstep(0.106, 0.082, p[0])
        )
        if prof != "v28":
            glen_zone *= breast_clear

        if glen_zone > 0.005:
            tgt_limb = _sstep(glen_lo, glen_hi, d_glen)
            w_pool = w_limb + sum(w for bi, w in non_limb if bi == 3)
            if w_pool > 0.05:
                new_limb = w_limb + (w_pool * tgt_limb - w_limb) * glen_zone
                new_non = w_pool - new_limb
                non_limb = [[bi, w] for bi, w in non_limb if bi != 3]
                if new_non > 1e-5:
                    non_limb.append([3, new_non])
                w_limb = new_limb

        neck_clear = _sstep(heads[4][1] + 0.018, heads[4][1] - 0.014, p[1])
        w_girdle = 0.0
        y_floor = gh[1] - (0.078 if prof == "v28" else 0.058)
        if w_limb < 0.999 and p[1] > y_floor and p[0] > 0.032 and breast_clear > 0.02 and neck_clear > 0.02:
            lat_m = _sstep(0.060, 0.106, p[0])
            if prof == "v28":
                y_lo = (gh[1] - 0.024) + (gh[1] - 0.076 - (gh[1] - 0.024)) * lat_m
                y_hi = (gh[1] + 0.008) + (gh[1] - 0.018 - (gh[1] + 0.008)) * lat_m
            else:
                # Smooth C1 scapulothoracic-pectoral glide above `gh.y - 54mm` (zero step above breast, zero lower-rib swing!)
                y_lo = (gh[1] - 0.022) + (gh[1] - 0.054 - (gh[1] - 0.022)) * lat_m
                y_hi = (gh[1] + 0.010) + (gh[1] - 0.012 - (gh[1] + 0.010)) * lat_m
            y_gate = _sstep(y_lo, y_hi, p[1])
            w_clv_f = _sstep(0.034, gh[0] - 0.014, p[0]) * y_gate * breast_clear * neck_clear
            if w_clv_f > 0.005:
                w_bt = 1.0 - w_limb
                w_clv = w_bt * 0.98 * w_clv_f
                for it in non_limb:
                    it[1] *= (w_bt - w_clv) / max(w_bt, 1e-6)
                non_limb.append([off, w_clv])
                w_girdle = w_clv

        s_elb = float(np.dot(p - el, u_bis))
        ant_v = float(np.dot(p - el, dir_ant0))
        lat_e = abs(float(np.dot(p - el, ax_flex0)))
        s_h = float(np.dot(p - gh, t_h)) / len_h
        s_f = float(np.dot(p - el, t_f)) / len_f
        s_wr = float(np.dot(p - wr, t_f))

        u_tw1 = _sstep(0.30, 0.60, s_h)
        u_tw2 = _sstep(0.58, 0.88, s_h)
        f_hand = _sstep(-0.018, +0.016, s_wr)
        if prof == "v28":
            f_tw1 = _sstep(0.18, 0.44, s_f)
            f_tw2 = _sstep(0.42, 0.66, s_f)
            f_tw3 = _sstep(0.64, 0.88, s_f)
            f_tw4 = 0.0
        else:
            f_tw1 = _sstep(0.14, 0.36, s_f)
            f_tw2 = _sstep(0.34, 0.56, s_f)
            f_tw3 = _sstep(0.54, 0.76, s_f)
            f_tw4 = _sstep(0.74, 0.93, s_f)

        hb_pair = (
            (off + 2, off + 3, 1.0 - u_tw2)
            if u_tw2 > 1e-5
            else (off + 1, off + 2, 1.0 - u_tw1)
        )
        if f_hand > 1e-5:
            fb_pair = (off + 8, off + 9, 1.0 - f_hand)
        elif f_tw4 > 1e-5:
            fb_pair = (off + 7, off + 8, 1.0 - f_tw4)
        elif f_tw3 > 1e-5:
            fb_pair = (off + 6, off + 7, 1.0 - f_tw3)
        elif f_tw2 > 1e-5:
            fb_pair = (off + 5, off + 6, 1.0 - f_tw2)
        else:
            fb_pair = (off + 4, off + 5, 1.0 - f_tw1)

        out_infs = list(non_limb)
        if w_limb > 1e-4:
            if prof == "v28":
                inner_m = _sstep(-0.008, +0.008, ant_v)
                elb_lo = -0.021 + (-0.018 - (-0.021)) * inner_m
                elb_hi = +0.015 + (+0.018 - (+0.015)) * inner_m
            else:
                # Ulna-anchored olecranon (`[-28..+6mm]` posteriorly) eliminates outer round ball cap (`圆盖`)!
                inner_m = _sstep(-0.008, +0.008, ant_v)
                elb_lo = -0.028 + (-0.020 - (-0.028)) * inner_m
                elb_hi = +0.006 + (+0.020 - (+0.006)) * inner_m
            w_fore = _sstep(elb_lo, elb_hi, s_elb)
            w_hum = 1.0 - w_fore
            wf_core = w_fore * (1.0 - f_hand)
            for bi_p, wt_p in (
                (off + 1, w_hum * (1.0 - u_tw1)),
                (off + 2, w_hum * (u_tw1 - u_tw2)),
                (off + 3, w_hum * u_tw2),
                (off + 4, wf_core * (1.0 - f_tw1)),
                (off + 5, wf_core * (f_tw1 - f_tw2)),
                (off + 6, wf_core * (f_tw2 - f_tw3)),
                (off + 7, wf_core * (f_tw3 - f_tw4)),
                (off + 8, wf_core * f_tw4),
                (off + 9, w_fore * f_hand),
            ):
                if wt_p * w_limb > 1e-4:
                    out_infs.append([bi_p, wt_p * w_limb])

        out_infs.sort(key=lambda item: -item[1])
        top4 = out_infs[:4]
        s_tot = sum(item[1] for item in top4) or 1.0
        inf4 = [(int(item[0]), float(item[1]) / s_tot) for item in top4]
        p_dqs = _eval_dqs(p_orig, dqs, inf4)
        if prof != "v28" and 0.01 < w_limb < 0.99 and p[1] < gh[1] + 0.008 and abd_deg > 18.0:
            # Hybrid DQS-to-chordal tension in the sub-GH axillary web prevents DQS circular under-GH bulge!
            web_w = (
                0.72
                * _sstep(gh[1] + 0.008, gh[1] - 0.020, p[1])
                * (4.0 * w_limb * (1.0 - w_limb))
                * _sstep(18.0, 82.0, abd_deg)
            )
            if web_w > 1e-4:
                p_lbs = _eval_lbs(p_orig, pal, inf4)
                p_dqs = p_dqs * (1.0 - web_w) + p_lbs * web_w

        if mode == "corrective":
            p_dqs = apply_elbow_and_shoulder_correctives(
                p_orig=p_orig,
                p_mir=p,
                p_dqs=p_dqs,
                eval_dqs_fn=_eval_dqs,
                dqs=dqs,
                hb_pair=hb_pair,
                fb_pair=fb_pair,
                w_limb=w_limb,
                w_girdle=w_girdle,
                is_left=is_left,
                profile=prof,
                gh=gh,
                s_h=s_h,
                s_elb=s_elb,
                ant_v=ant_v,
                lat_e=lat_e,
                th_flx=th_flx,
                abd_deg=abd_deg,
                t_h=t_h,
                t_f=t_f,
                t_h_posed_r=t_h_posed_r,
                u_out_posed_r=u_out_posed_r,
                post_tuck_r=post_tuck_r,
                bic_ant_r=bic_ant_r,
                br_ant_r=br_ant_r,
                hi_sup_r=hi_sup_r,
                lat_dir_r=lat_dir_r,
            )

        posed[i] = p_dqs
    return posed
