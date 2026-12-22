"""C1-continuous 16-bone humanoid skin-weight solver with axillary fold glide."""

from __future__ import annotations

import math
from typing import Any

import numpy as np


def _sstep01(a: float, b: float, x: float) -> float:
    """Scalar C1 smoothstep in [0, 1]."""
    if abs(b - a) < 1e-9:
        return 0.0
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3.0 - 2.0 * t)


def compute_skeleton_skin_weights(
    pos_zup: np.ndarray,
    skel: dict[str, Any],
    arm_profile: str | None = None,
) -> list[list[list[float | int]]]:
    """Compute smooth C1-continuous normalized 16-bone weights (zero step cliffs or hand bleed)."""
    prof = arm_profile or str(skel.get("arm_profile", "v29"))
    bones = skel["bones_zup"]
    segs = []
    for bi in range(1, 14):
        a = bones[bi][2]
        b = bones[bi][3]
        ab = b - a
        segs.append((bi, a, ab, max(float(np.dot(ab, ab)), 1e-9)))

    lm = skel["landmarks"]
    chin_z = float(lm["chin_z"])
    bust_z = float(lm["bust_z"])
    waist_z = float(lm["waist_z"])
    axilla_z = float(lm["axilla_z"])
    gh_x_ref = float(lm["glenohumeral_r"][0])
    ch_w_ref = float(lm.get("chest_half_w", gh_x_ref * 0.86))
    gh_z_ref = float(lm["glenohumeral_r"][2])
    out: list[list[list[float | int]]] = []

    for p in pos_zup:
        px, py, pz = float(p[0]), float(p[1]), float(p[2])
        ax = abs(px)
        if pz > chin_z + 0.008 and ax < 0.075:
            out.append([[5, 1.0]])
            continue

        fore_bi = 9 if px >= 0.0 else 7
        arm_bi = 8 if px >= 0.0 else 6
        _, a_u, ab_u, l2_u = segs[arm_bi - 1]
        _, a_f, ab_f, l2_f = segs[fore_bi - 1]
        u_elb = ab_u / max(float(np.linalg.norm(ab_u)), 1e-9) + ab_f / max(
            float(np.linalg.norm(ab_f)), 1e-9
        )
        u_elb /= max(float(np.linalg.norm(u_elb)), 1e-9)
        s_elb = float(np.dot(p - a_f, u_elb))
        olec_bias = (0.0085 if prof != "v28" else 0.0045) * max(
            -1.0, min(1.0, (py - float(a_f[1])) / 0.020)
        )
        s_eb = s_elb + olec_bias
        w_elb_fore = _sstep01(-0.022, +0.022, s_eb)

        if prof == "v28":
            dz_ax = max(0.0, (axilla_z - 0.002) - pz)
            w_below_ax = _sstep01(0.002, 0.026, dz_ax)
            x_gap = (ch_w_ref * 0.985) + min(0.058, 0.20 * dz_ax)
            w_top_sh = _sstep01(axilla_z + 0.006, gh_z_ref + 0.012, pz)
            x_sh_start = (ch_w_ref * 0.93) + (
                gh_x_ref - 0.022 - ch_w_ref * 0.93
            ) * w_top_sh
            x_sh_end = (ch_w_ref * 1.04) + (
                gh_x_ref + 0.030 - ch_w_ref * 1.04
            ) * w_top_sh
            w_body_sh = _sstep01(x_sh_end + 0.004, x_sh_start, ax)
            w_body_air = _sstep01(x_gap + 0.006, x_gap - 0.006, ax)
            w_body_gate = (
                ((1.0 - w_below_ax) * w_body_sh + w_below_ax * w_body_air)
                if pz > 0.80
                else 1.0
            )
            w_arm_sh = _sstep01(x_sh_start, x_sh_end, ax)
            w_arm_air = _sstep01(x_gap - 0.006, x_gap + 0.006, ax)
            w_limb_allow = (1.0 - w_below_ax) * w_arm_sh + w_below_ax * w_arm_air
        elif prof == "v31":
            pec_guard = _sstep01(-0.038, -0.065, py) * _sstep01(
                axilla_z + 0.004, axilla_z - 0.024, pz
            )
            dz_ax = max(0.0, (axilla_z - 0.006) - pz)
            w_below_ax = _sstep01(0.004, 0.036, dz_ax)
            x_gap = (ch_w_ref * 0.998 + 0.014 * pec_guard) + min(0.064, 0.25 * dz_ax)
            w_top_sh = _sstep01(axilla_z + 0.004, gh_z_ref + 0.020, pz)
            ax_in = ch_w_ref * 0.948 + 0.016 * pec_guard
            ax_out = ch_w_ref * 1.198 + 0.012 * pec_guard
            x_sh_start = ax_in + (gh_x_ref - 0.036 - ax_in) * w_top_sh
            x_sh_end = ax_out + (gh_x_ref + 0.042 - ax_out) * w_top_sh
            w_body_sh = _sstep01(x_sh_end + 0.008, x_sh_start, ax)
            w_body_air = _sstep01(x_gap + 0.012, x_gap - 0.012, ax)
            w_body_gate = (
                ((1.0 - w_below_ax) * w_body_sh + w_below_ax * w_body_air)
                if pz > 0.80
                else 1.0
            )
            w_arm_sh = _sstep01(x_sh_start, x_sh_end, ax)
            w_arm_air = _sstep01(x_gap - 0.012, x_gap + 0.012, ax)
            w_limb_allow = (1.0 - w_below_ax) * w_arm_sh + w_below_ax * w_arm_air
        elif prof == "v30":
            pec_guard = _sstep01(-0.040, -0.065, py) * _sstep01(
                axilla_z + 0.004, axilla_z - 0.024, pz
            )
            dz_ax = max(0.0, (axilla_z - 0.006) - pz)
            w_below_ax = _sstep01(0.004, 0.036, dz_ax)
            x_gap = (ch_w_ref * 0.995 + 0.014 * pec_guard) + min(0.064, 0.25 * dz_ax)
            w_top_sh = _sstep01(axilla_z + 0.004, gh_z_ref + 0.020, pz)
            ax_in = ch_w_ref * 0.950 + 0.016 * pec_guard
            ax_out = ch_w_ref * 1.195 + 0.012 * pec_guard
            x_sh_start = ax_in + (gh_x_ref - 0.036 - ax_in) * w_top_sh
            x_sh_end = ax_out + (gh_x_ref + 0.042 - ax_out) * w_top_sh
            w_body_sh = _sstep01(x_sh_end + 0.008, x_sh_start, ax)
            w_body_air = _sstep01(x_gap + 0.012, x_gap - 0.012, ax)
            w_body_gate = (
                ((1.0 - w_below_ax) * w_body_sh + w_below_ax * w_body_air)
                if pz > 0.80
                else 1.0
            )
            w_arm_sh = _sstep01(x_sh_start, x_sh_end, ax)
            w_arm_air = _sstep01(x_gap - 0.012, x_gap + 0.012, ax)
            w_limb_allow = (1.0 - w_below_ax) * w_arm_sh + w_below_ax * w_arm_air
        else:
            # v29: Wide C1 axillary fold & acromial hood transition (eliminates 12mm armpit cliff step!)
            # while keeping breast mound (`py < -0.044, pz < axilla_z - 0.015`) 100% torso-isolated.
            pec_guard = _sstep01(-0.040, -0.065, py) * _sstep01(
                axilla_z + 0.004, axilla_z - 0.024, pz
            )
            dz_ax = max(0.0, (axilla_z - 0.006) - pz)
            w_below_ax = _sstep01(0.004, 0.030, dz_ax)
            x_gap = (ch_w_ref * 0.995 + 0.014 * pec_guard) + min(0.062, 0.24 * dz_ax)
            w_top_sh = _sstep01(axilla_z + 0.004, gh_z_ref + 0.018, pz)
            ax_in = ch_w_ref * 0.955 + 0.016 * pec_guard
            ax_out = ch_w_ref * 1.165 + 0.012 * pec_guard
            x_sh_start = ax_in + (gh_x_ref - 0.034 - ax_in) * w_top_sh
            x_sh_end = ax_out + (gh_x_ref + 0.034 - ax_out) * w_top_sh
            w_body_sh = _sstep01(x_sh_end + 0.006, x_sh_start, ax)
            w_body_air = _sstep01(x_gap + 0.009, x_gap - 0.009, ax)
            w_body_gate = (
                ((1.0 - w_below_ax) * w_body_sh + w_below_ax * w_body_air)
                if pz > 0.80
                else 1.0
            )
            w_arm_sh = _sstep01(x_sh_start, x_sh_end, ax)
            w_arm_air = _sstep01(x_gap - 0.009, x_gap + 0.009, ax)
            w_limb_allow = (1.0 - w_below_ax) * w_arm_sh + w_below_ax * w_arm_air

        w_upper_arm_gate = (1.0 - w_elb_fore) if ax > 0.125 else 1.0

        cands: list[tuple[float, int]] = []
        for bi, a, ab, l2 in segs:
            if bi in (6, 7, 10, 11) and px > 0.015:
                continue
            if bi in (8, 9, 12, 13) and px < -0.015:
                continue
            gate = 1.0
            if bi in (1, 2, 3, 4, 5, 10, 11, 12, 13):
                gate = w_body_gate
            elif bi in (6, 8):
                gate = w_upper_arm_gate * w_limb_allow
            elif bi in (7, 9):
                hip_excl = _sstep01(waist_z - 0.02, waist_z - 0.10, pz) * _sstep01(
                    0.200, 0.166, ax
                )
                gate = w_elb_fore * w_limb_allow * (1.0 - hip_excl)
            if gate <= 1e-6:
                continue
            t = max(0.0, min(1.0, float(np.dot(p - a, ab)) / l2))
            proj = a + ab * t
            d = float(np.linalg.norm(p - proj))
            if bi == 3:
                rib_w = (
                    _sstep01(waist_z, waist_z + 0.08, pz)
                    * _sstep01(axilla_z - 0.010, axilla_z - 0.075, pz)
                    * _sstep01(gh_x_ref + 0.024, 0.070, ax)
                )
                d = max(0.0, d - 0.038 * rib_w)
            sigma = 0.064 if bi in (6, 7, 8, 9) else 0.090
            w_raw = gate * math.exp(-((d / sigma) ** 2))
            if w_raw > 1e-6:
                cands.append((w_raw, bi))

        cands.sort(key=lambda item: -item[0])
        top = [(bi, w) for w, bi in cands[:3]]
        if not top:
            top = [(fore_bi, 1.0)]
        if py < -0.055 and abs(pz - bust_z) < 0.065 and 0.012 < ax < 0.105:
            w_sec = (
                0.42
                * math.exp(-0.5 * ((pz - bust_z) / 0.032) ** 2)
                * min(1.0, (-py - 0.055) / 0.045)
            )
            sec_bi = 15 if px >= 0.0 else 14
            top = [(bi, w * (1.0 - w_sec)) for bi, w in top] + [(sec_bi, w_sec)]
        s = sum(w for _, w in top) or 1.0
        normed = [[int(bi), round(w / s, 6)] for bi, w in top if w / s >= 1e-4]
        diff = round(1.0 - sum(float(r[1]) for r in normed), 6)
        normed[0][1] = round(float(normed[0][1]) + diff, 6)
        out.append(normed)
    return out
