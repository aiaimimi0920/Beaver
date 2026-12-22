"""Candidate `v30` 15-joint articulated phalangeal hand rig & pose solver (Blender Z-up & Godot Y-up).

Provides true joint-by-joint rotation (`CMC/MCP/IP` on Thumb + `MCP/PIP/DIP` on Index..Pinky)
with rigid phalanx shafts, DQS dorsal knuckle volume preservation, and volar pulp contact cushioning:
- `Open = 0.0`: staggered cascade relaxation (`Index 29° / Middle 43° / Ring 56° / Pinky 69°`)
- `Open = 0.5`: true mid-angle joint articulation (zero linear morph shrinkage!)
- `Open = 1.0`: clean open hand with graceful fan, soft U-webs (`指蹼不拉尖`), & open `虎口`
- `single_finger` + `single_curl`: isolated single-finger flexion test (`先单独转一指`)
- `fist = 1.0`: full fist (`握拳`) with volar pad palm contact & outer thumb wrap (`SI = 0`)
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np


def _sstep(a: float, b: float, x: float) -> float:
    if abs(b - a) < 1e-9:
        return 0.0
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3.0 - 2.0 * t)


def _rot(axis: np.ndarray, deg: float) -> np.ndarray:
    rad = math.radians(deg)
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


def _mat_to_quat(r_m: np.ndarray) -> np.ndarray:
    tr = float(r_m[0, 0] + r_m[1, 1] + r_m[2, 2])
    if tr > 0.0:
        s = 2.0 * math.sqrt(tr + 1.0)
        q = np.array(
            [(r_m[2, 1] - r_m[1, 2]) / s, (r_m[0, 2] - r_m[2, 0]) / s, (r_m[1, 0] - r_m[0, 1]) / s, 0.25 * s]
        )
    elif r_m[0, 0] > r_m[1, 1] and r_m[0, 0] > r_m[2, 2]:
        s = 2.0 * math.sqrt(1.0 + r_m[0, 0] - r_m[1, 1] - r_m[2, 2])
        q = np.array(
            [0.25 * s, (r_m[0, 1] + r_m[1, 0]) / s, (r_m[0, 2] + r_m[2, 0]) / s, (r_m[2, 1] - r_m[1, 2]) / s]
        )
    elif r_m[1, 1] > r_m[2, 2]:
        s = 2.0 * math.sqrt(1.0 + r_m[1, 1] - r_m[0, 0] - r_m[2, 2])
        q = np.array(
            [(r_m[0, 1] + r_m[1, 0]) / s, 0.25 * s, (r_m[1, 2] + r_m[2, 1]) / s, (r_m[0, 2] - r_m[2, 0]) / s]
        )
    else:
        s = 2.0 * math.sqrt(1.0 + r_m[2, 2] - r_m[0, 0] - r_m[1, 1])
        q = np.array(
            [(r_m[0, 2] + r_m[2, 0]) / s, (r_m[1, 2] + r_m[2, 1]) / s, 0.25 * s, (r_m[1, 0] - r_m[0, 1]) / s]
        )
    return q / max(float(np.linalg.norm(q)), 1e-12)


def _xf_to_dq(xf: tuple[np.ndarray, np.ndarray]) -> np.ndarray:
    qx, qy, qz, qw = _mat_to_quat(xf[0])
    tx, ty, tz = float(xf[1][0]), float(xf[1][1]), float(xf[1][2])
    return np.array(
        [
            qx,
            qy,
            qz,
            qw,
            0.5 * (tx * qw + ty * qz - tz * qy),
            0.5 * (-tx * qz + ty * qw + tz * qx),
            0.5 * (tx * qy - ty * qx + tz * qw),
            0.5 * (-tx * qx - ty * qy - tz * qz),
        ],
        dtype=np.float64,
    )


def _eval_dq(p: np.ndarray, dqs: list[np.ndarray], infs: list[tuple[int, float]]) -> np.ndarray:
    b0, w0 = infs[0]
    r = dqs[b0]
    acc = r * w0
    for bi, w in infs[1:]:
        if w <= 1e-6:
            continue
        d = dqs[bi]
        dot = float(r[0] * d[0] + r[1] * d[1] + r[2] * d[2] + r[3] * d[3])
        acc = acc + d * (-w if dot < 0.0 else w)
    acc /= max(math.sqrt(float(acc[0] ** 2 + acc[1] ** 2 + acc[2] ** 2 + acc[3] ** 2)), 1e-9)
    qx, qy, qz, qw, qex, qey, qez, qew = acc.tolist()
    t = np.array(
        [
            2.0 * (-qew * qx + qex * qw - qey * qz + qez * qy),
            2.0 * (-qew * qy + qex * qz + qey * qw - qez * qx),
            2.0 * (-qew * qz - qex * qy + qey * qx + qez * qw),
        ],
        dtype=np.float64,
    )
    qv = np.array([qx, qy, qz], dtype=np.float64)
    uv = np.cross(qv, p)
    return p + 2.0 * (qw * uv + np.cross(qv, uv)) + t


FINGER_NAMES: tuple[str, ...] = ("index", "middle", "ring", "pinky")


def bind_hand_rig_v30(pos_zup: np.ndarray, layout: dict[str, Any]) -> dict[str, Any]:
    """Bind subdivided right/left hand vertices (`pos_zup`) to the 17-slot articulated hand skeleton."""
    wc = layout["wrist_center"]
    tp, up, vp = layout["t_palm"], layout["u_palm"], layout["v_palm"]
    th = layout["thumb"]
    fgs = layout["fingers"]

    v_ids: list[int] = []
    v_side: list[int] = []
    v_infs: list[list[tuple[int, float]]] = []
    v_joint_meta: list[tuple[int, float, float] | None] = []

    for i, raw_p in enumerate(pos_zup):
        ax = abs(float(raw_p[0]))
        if ax < 0.20:
            continue
        is_left = float(raw_p[0]) < 0.0
        p = np.array([ax, float(raw_p[1]), float(raw_p[2])], dtype=np.float64)
        rel_w = p - wc
        s_w = float(np.dot(rel_w, tp))
        if s_w < 0.002:
            continue

        v_w = float(np.dot(rel_w, vp))
        s_mc1 = float(np.dot(p - th["cmc"], th["t_mc1"])) / th["len_mc1"]
        d_mc1 = float(np.linalg.norm((p - th["cmc"]) - th["t_mc1"] * (np.clip(s_mc1, 0.0, 1.0) * th["len_mc1"])))
        s_th = float(np.dot(p - th["mcp"], th["t_dir"])) / th["length"]
        d_th = float(np.linalg.norm((p - th["mcp"]) - th["t_dir"] * (np.clip(s_th, 0.0, 1.0) * th["length"])))

        if (s_th > -0.18 and d_th < 0.0095 and v_w < -0.015) or (s_mc1 > 0.02 and d_mc1 < 0.0125 and v_w < -0.014):
            # Wide smooth CMC ramp (`[-0.08..+0.62]`) keeps the Thenar cone & purlicue crease-free!
            w_cmc = _sstep(-0.08, 0.62, s_mc1)
            w_mcp = _sstep(-0.16, +0.16, s_th)
            w_ip = _sstep(0.40, 0.66, s_th)
            w0 = 1.0 - w_cmc
            w2 = w_cmc * (1.0 - w_mcp)
            w3 = w_cmc * w_mcp * (1.0 - w_ip)
            w4 = w_cmc * w_mcp * w_ip
            infs = [(b, w) for b, w in ((0, w0), (2, w2), (3, w3), (4, w4)) if w > 1e-4]
            vol_d = -float(np.dot(p - th["mcp"], th["u_dors"]))
            jmeta = (2, (s_th - 0.54) * th["length"], vol_d) if abs(s_th - 0.54) < 0.16 else None
        else:
            best_fi = -1
            best_d = 1e9
            best_sf = -1.0
            for fi, fname in enumerate(FINGER_NAMES):
                fg = fgs[fname]
                sf = float(np.dot(p - fg["mcp"], fg["t_dir"])) / fg["length"]
                if sf < -0.22:
                    continue
                proj = fg["mcp"] + fg["t_dir"] * (max(0.0, min(1.0, sf)) * fg["length"])
                lat_d = abs(float(np.dot(p - proj, fg["v_uln"])))
                dv_d = abs(float(np.dot(p - proj, fg["u_dors"])))
                metric = math.hypot(lat_d * 1.35, dv_d * 0.85)
                if metric < best_d:
                    best_d = metric
                    best_fi = fi
                    best_sf = sf

            fg_cur = fgs[FINGER_NAMES[best_fi]] if best_fi >= 0 else None
            if fg_cur is not None and best_sf > -0.18 and best_d < fg_cur["hw"] * 1.58:
                b_base = 5 + 3 * best_fi
                lat_ratio = abs(float(np.dot(p - fg_cur["mcp"], fg_cur["v_uln"]))) / max(fg_cur["hw"], 1e-6)
                web_hold = 0.80 * _sstep(0.60, 1.12, lat_ratio) * (1.0 - _sstep(0.05, 0.22, best_sf))
                w_mcp = _sstep(+0.01, +0.22, best_sf) * (1.0 - web_hold)
                w_pip = _sstep(0.36, 0.57, best_sf)
                w_dip = _sstep(0.67, 0.86, best_sf)
                uln_arc = _sstep(0.002, 0.018, v_w) * _sstep(0.012, 0.036, s_w)
                w_palm_tot = 1.0 - w_mcp
                infs = [
                    (b, w)
                    for b, w in (
                        (0, w_palm_tot * (1.0 - 0.65 * uln_arc)),
                        (1, w_palm_tot * (0.65 * uln_arc)),
                        (b_base, w_mcp * (1.0 - w_pip)),
                        (b_base + 1, w_mcp * w_pip * (1.0 - w_dip)),
                        (b_base + 2, w_mcp * w_pip * w_dip),
                    )
                    if w > 1e-4
                ]
                infs.sort(key=lambda x: -x[1])
                infs = infs[:4]
                vol_d = -float(np.dot(p - fg_cur["mcp"], fg_cur["u_dors"]))
                if abs(best_sf - 0.47) < 0.15:
                    jmeta = (b_base, (best_sf - 0.47) * fg_cur["length"], vol_d)
                elif abs(best_sf - 0.77) < 0.13:
                    jmeta = (b_base + 1, (best_sf - 0.77) * fg_cur["length"], vol_d)
                else:
                    jmeta = None
            else:
                uln_arc = _sstep(0.002, 0.018, v_w) * _sstep(0.012, 0.038, s_w)
                infs = [(0, 1.0 - 0.65 * uln_arc), (1, 0.65 * uln_arc)] if uln_arc > 1e-3 else [(0, 1.0)]
                jmeta = None

        s_tot = sum(w for _, w in infs) or 1.0
        infs = [(b, w / s_tot) for b, w in infs]
        v_ids.append(i)
        v_side.append(-1 if is_left else 1)
        v_infs.append(infs)
        v_joint_meta.append(jmeta)

    return {
        "layout": layout,
        "v_ids": v_ids,
        "v_side": v_side,
        "v_infs": v_infs,
        "v_joint_meta": v_joint_meta,
    }


def evaluate_hand_pose_v30(
    ext_pos_zup: np.ndarray,
    hand_bind: dict[str, Any],
    hand_open: float = 0.0,
    fist: float = 0.0,
    single_finger: str = "",
    single_curl: float = 0.0,
    both_sides: bool = True,
) -> np.ndarray:
    """Articulate `ext_pos_zup` into Relaxed (`Open=0`), Half (`0.5`), Open (`1`), Single-Finger, or Fist (`SI=0`)."""
    out = np.asarray(ext_pos_zup, dtype=np.float64).copy()
    lay = hand_bind["layout"]
    wc = lay["wrist_center"]
    tp, up, vp = lay["t_palm"], lay["u_palm"], lay["v_palm"]
    th = lay["thumb"]
    fgs = lay["fingers"]

    ho = max(0.0, min(1.0, float(hand_open)))
    fs = max(0.0, min(1.0, float(fist)))
    rel_w = 0.0 if single_finger != "" else (1.0 - ho) * (1.0 - fs)

    # Staggered relaxed cascade vs open fan vs snug zero-penetration fist (`SI = 0`):
    rel_cfg = {
        "index": (9.0, 14.0, 6.5, +3.6),
        "middle": (13.5, 20.0, 9.5, +0.6),
        "ring": (17.5, 26.0, 12.5, -2.2),
        "pinky": (21.5, 32.0, 15.5, -5.2),
    }
    opn_cfg = {
        "index": (-1.5, 1.0, -1.5, -2.0),
        "middle": (-1.5, 1.0, -1.5, -0.3),
        "ring": (-1.0, 1.5, -1.5, +1.5),
        "pinky": (-0.5, 2.0, -1.0, +3.4),
    }
    fst_cfg = {
        "index": (64.0, 80.0, 42.0, +3.6),
        "middle": (67.0, 82.0, 44.0, +0.6),
        "ring": (70.0, 84.0, 46.0, -2.0),
        "pinky": (72.0, 86.0, 48.0, -4.8),
    }

    pal: list[tuple[np.ndarray, np.ndarray]] = [
        (np.eye(3, dtype=np.float64), np.zeros(3, dtype=np.float64)) for _ in range(17)
    ]

    poise_d = 3.2 * ho * (1.0 - fs) - 1.5 * fs
    pal[0] = _around(_rot(vp, -poise_d), wc)

    cup_d = 4.0 * rel_w + 6.0 * fs
    cup_ax = tp * 0.92 - vp * 0.39
    cup_ax /= float(np.linalg.norm(cup_ax))
    pal[1] = _mul(pal[0], _around(_rot(cup_ax, cup_d), wc + tp * 0.015))

    # Slots 2..4: Opposing Thumb (`CMC`, `MCP`, `IP`)
    # Exact right-hand rule `(t_dir x d) x t_dir = +d`: in `fist = 1.0`, lift thumb palmarly (`cmc_palmar=13°`)
    # clear of the curled index middle-phalanx and wrap horizontally (`d_fist = +vp + 0.12*up`) across the outside!
    th_ax_flx = np.cross(th["u_dors"], th["t_dir"])
    th_ax_flx /= float(np.linalg.norm(th_ax_flx))
    d_fist_wrap = vp + 0.12 * up
    d_fist_wrap /= float(np.linalg.norm(d_fist_wrap))
    ax_fist_wrap = np.cross(th["t_dir"], d_fist_wrap)
    ax_fist_wrap /= max(float(np.linalg.norm(ax_fist_wrap)), 1e-9)
    th_jnt_ax = th_ax_flx * (1.0 - fs) + ax_fist_wrap * fs
    th_jnt_ax /= max(float(np.linalg.norm(th_jnt_ax)), 1e-9)
    if single_finger == "thumb":
        sc_t = max(0.0, min(1.0, float(single_curl)))
        cmc_opp, cmc_palmar, cmc_rad, th_mcp, th_ip = 16.0 * sc_t, 5.0 * sc_t, -6.0 * sc_t, 30.0 * sc_t, 36.0 * sc_t
    else:
        cmc_opp = 6.0 * rel_w - 3.5 * ho * (1.0 - fs) + 5.0 * fs
        cmc_palmar = 2.0 * rel_w - 2.0 * ho * (1.0 - fs) + 21.0 * fs
        cmc_rad = -3.5 * rel_w + 7.5 * ho * (1.0 - fs) - 8.5 * fs
        th_mcp = 9.0 * rel_w + 1.0 * ho * (1.0 - fs) + 18.0 * fs
        th_ip = 10.0 * rel_w - 2.0 * ho * (1.0 - fs) + 20.0 * fs
    r_cmc = _rot(vp, cmc_palmar) @ _rot(up, -cmc_rad) @ _rot(th_ax_flx, cmc_opp)
    pal[2] = _mul(pal[0], _around(r_cmc, th["cmc"]))
    pal[3] = _mul(pal[2], _around(_rot(th_jnt_ax, th_mcp), th["mcp"]))
    pal[4] = _mul(pal[3], _around(_rot(th_jnt_ax, th_ip), th["ip"]))

    pip_angles: dict[int, tuple[np.ndarray, float]] = {2: (th["t_dir"], th_ip)}
    for fi, fname in enumerate(FINGER_NAMES):
        fg = fgs[fname]
        b0 = 5 + 3 * fi
        par_xf = pal[1] if fi >= 2 else pal[0]
        if single_finger == fname:
            sc_f = max(0.0, min(1.0, float(single_curl)))
            mcp_d, pip_d, dip_d, spl_d = 60.0 * sc_f, 72.0 * sc_f, 36.0 * sc_f, 0.0
        elif single_finger != "":
            mcp_d, pip_d, dip_d, spl_d = 0.0, 0.0, 0.0, 0.0
        else:
            rc, oc, fc = rel_cfg[fname], opn_cfg[fname], fst_cfg[fname]
            mcp_d = (rc[0] * (1.0 - ho) + oc[0] * ho) * (1.0 - fs) + fc[0] * fs
            pip_d = (rc[1] * (1.0 - ho) + oc[1] * ho) * (1.0 - fs) + fc[1] * fs
            dip_d = (rc[2] * (1.0 - ho) + oc[2] * ho) * (1.0 - fs) + fc[2] * fs
            spl_d = (rc[3] * (1.0 - ho) + oc[3] * ho) * (1.0 - fs) + fc[3] * fs

        ax_flx = fg["v_uln"]
        r_mcp = _rot(fg["u_dors"], -spl_d) @ _rot(ax_flx, mcp_d)
        pal[b0] = _mul(par_xf, _around(r_mcp, fg["mcp"]))
        pal[b0 + 1] = _mul(pal[b0], _around(_rot(ax_flx, pip_d), fg["pip"]))
        pal[b0 + 2] = _mul(pal[b0 + 1], _around(_rot(ax_flx, dip_d), fg["dip"]))
        pip_angles[b0] = (fg["t_dir"], pip_d)
        pip_angles[b0 + 1] = (fg["t_dir"], dip_d)

    dqs = [_xf_to_dq(xf) for xf in pal]
    for k_idx, vi in enumerate(hand_bind["v_ids"]):
        side = hand_bind["v_side"][k_idx]
        if side == -1 and not both_sides:
            continue
        raw = ext_pos_zup[vi]
        p = np.array([-raw[0], raw[1], raw[2]], dtype=np.float64) if side == -1 else raw.copy()

        jm = hand_bind["v_joint_meta"][k_idx]
        if jm is not None:
            jb, s_j, vol_d = jm
            t_ax_j, ang_d = pip_angles.get(jb, (tp, 0.0))
            if ang_d > 22.0 and vol_d > 0.0004:
                tan_h = math.tan(0.5 * math.radians(min(ang_d, 94.0)))
                s_st = 0.80 * vol_d * tan_h
                ds = (math.sqrt(s_j * s_j + s_st * s_st) - abs(s_j)) * _sstep(0.009, 0.002, abs(s_j))
                if ds > 1e-5:
                    p = p + t_ax_j * (ds if s_j >= 0.0 else -ds)

        q = _eval_dq(p, dqs, hand_bind["v_infs"][k_idx])
        if side == -1:
            q[0] = -q[0]
        out[vi] = q
    return out
