"""Pure-quad shoulder girdle, scapular-deltoid wrap, and dual axillary fold bridge."""

from __future__ import annotations

import numpy as np


def build_shoulder_strap_and_upper_chest(
    verts: list[np.ndarray],
    quads: list[tuple[int, int, int, int]],
    neck_r4: list[int],
    row_ax: list[int],
    notch_z: float,
    acrom_z: float,
    axilla_z: float,
    p: dict[str, float],
    arm_profile: str = "v29",
) -> tuple[list[int], set[int]]:
    """Build continuous trapezius -> acromion -> deltoid hood + distinct anterior/posterior axillary folds."""
    _ = notch_z
    sh_w = p["shoulder_half_width_m"]
    r_top = p["arm_radius_top_m"]
    cf_d, cb_d = p["chest_front_depth_m"], p["chest_back_depth_m"]
    yc_sh = +0.009
    is_v28 = arm_profile == "v28"

    verts[neck_r4[6]][0] *= 1.10
    verts[neck_r4[7]][0] *= 1.12

    # 1. Shoulder girdle bridge (s0=neck base -> s1=trapezius/clavicle -> s2=acromion rim).
    #    5 verts front->back: k=0 front clavicle, k=1 front-top, k=2 acromion crest, k=3 back-top, k=4 scapular spine.
    s0 = [neck_r4[2], neck_r4[3], neck_r4[4], neck_r4[5], neck_r4[6]]
    s1: list[int] = []
    s2: list[int] = []
    is_v30 = arm_profile == "v30"
    is_v31 = arm_profile == "v31"
    is_collar = is_v30 or is_v31
    # In `v30`/`v31`, `s2` sits at the anatomical clavipectoral-scapular collar (`0.825 * sh_w`),
    # shrinking giant scapular/trapezius quads by ~30% and leaving room for the 360° deltoid collar loop!
    x2 = sh_w * (0.896 if is_v28 else (0.825 if is_collar else 0.908))
    x2_k = [
        x2
        * (0.955 if k == 0 else (0.972 if k == 4 else (0.992 if k in (1, 3) else 1.00)))
        for k in range(5)
    ]
    w_s1 = 0.50 if is_collar else 0.54
    x1_k = [(1.0 - w_s1) * float(verts[s0[k]][0]) + w_s1 * x2_k[k] for k in range(5)]

    y_s2 = [
        yc_sh - max(r_top * 0.90, cf_d * 0.54),
        yc_sh - max(r_top * 0.52, cf_d * 0.29),
        yc_sh + (0.002 if is_v28 else 0.001),
        yc_sh + max(r_top * (0.58 if is_v28 else 0.61), cb_d * 0.50),
        yc_sh + max(r_top * (0.89 if is_v28 else 0.92), cb_d * 0.72),
    ]
    y_s1 = [
        0.44 * float(verts[s0[k]][1])
        + 0.56 * y_s2[k]
        + (0.0052 if k == 4 else (0.0028 if k == 3 else 0.0))
        for k in range(5)
    ]

    z_s0_top = float(verts[s0[2]][2])
    # In v29: gentle muscular trapezius sweep (`s1`) leading into a crisp acromion crown (`s2[2]`),
    # avoiding a flat ramp OR a pre-deltoid dip!
    z_s1_top = 0.52 * z_s0_top + 0.48 * acrom_z + (-0.0002 if is_v28 else +0.0012)
    z_s1 = [
        z_s1_top - 0.0132,
        z_s1_top - 0.0036,
        z_s1_top,
        z_s1_top - 0.0032,
        z_s1_top - 0.0096,
    ]
    z_s2 = (
        [
            acrom_z - 0.0155,
            acrom_z - 0.0058,
            acrom_z - 0.0026,
            acrom_z - 0.0062,
            acrom_z - 0.0128,
        ]
        if is_v28
        else (
            [
                acrom_z - 0.0116,
                acrom_z - 0.0018,
                acrom_z + 0.0020,
                acrom_z - 0.0022,
                acrom_z - 0.0092,
            ]
            if is_v31
            else (
                [
                    acrom_z - 0.0120,
                    acrom_z - 0.0024,
                    acrom_z + 0.0014,
                    acrom_z - 0.0028,
                    acrom_z - 0.0096,
                ]
                if is_v30
                else [
                    acrom_z - 0.0140,
                    acrom_z - 0.0040,
                    acrom_z - 0.0004,
                    acrom_z - 0.0044,
                    acrom_z - 0.0112,
                ]
            )
        )
    )
    for k in range(5):
        s1.append(len(verts))
        verts.append(np.array([x1_k[k], y_s1[k], z_s1[k]], dtype=np.float64))
    for k in range(5):
        s2.append(len(verts))
        verts.append(np.array([x2_k[k], y_s2[k], z_s2[k]], dtype=np.float64))

    for sa, sb in ((s0, s1), (s1, s2)):
        for k in range(4):
            quads.append((sa[k], sb[k], sb[k + 1], sa[k + 1]))

    # Anatomical axillary vault:
    # - row_ax[4]: anterior pectoralis fold crest sweeping obliquely outward & forward toward humerus
    # - row_ax[6]: posterior latissimus/teres fold crest sweeping outward & slightly lower from lateral back
    # - row_ax[5]: recessed central axillary hollow (`腋窝穹窿`) tucked cleanly between the two folds!
    ch_w_ax = p["chest_half_width_m"]
    if is_v28:
        verts[row_ax[4]][0] = ch_w_ax * 1.004
        verts[row_ax[4]][1] = 0.56 * verts[row_ax[4]][1] + 0.44 * y_s2[0]
        verts[row_ax[4]][2] = axilla_z - 0.0018

        verts[row_ax[5]][0] = ch_w_ax * 0.926
        verts[row_ax[5]][1] = yc_sh + 0.004
        verts[row_ax[5]][2] = axilla_z + 0.0096

        verts[row_ax[6]][0] = ch_w_ax * 1.012
        verts[row_ax[6]][1] = 0.60 * verts[row_ax[6]][1] + 0.40 * y_s2[4]
        verts[row_ax[6]][2] = axilla_z - 0.0006
    elif arm_profile == "v31":
        # Distinct anterior pectoralis fold (`row_ax[4]`), recessed axillary dome (`row_ax[5]`),
        # and slightly lower posterior latissimus/teres fold (`row_ax[6]`)!
        verts[row_ax[4]][0] = ch_w_ax * 1.006
        verts[row_ax[4]][1] = 0.50 * verts[row_ax[4]][1] + 0.50 * y_s2[0] - 0.0026
        verts[row_ax[4]][2] = axilla_z - 0.0024

        verts[row_ax[5]][0] = ch_w_ax * 0.942
        verts[row_ax[5]][1] = yc_sh + 0.003
        verts[row_ax[5]][2] = axilla_z + 0.0086

        verts[row_ax[6]][0] = ch_w_ax * 1.012
        verts[row_ax[6]][1] = 0.52 * verts[row_ax[6]][1] + 0.48 * y_s2[4] + 0.0024
        verts[row_ax[6]][2] = axilla_z - 0.0038
    elif arm_profile == "v30":
        verts[row_ax[4]][0] = ch_w_ax * 0.996
        verts[row_ax[4]][1] = 0.52 * verts[row_ax[4]][1] + 0.48 * y_s2[0] - 0.0020
        verts[row_ax[4]][2] = axilla_z - 0.0028

        verts[row_ax[5]][0] = ch_w_ax * 0.946
        verts[row_ax[5]][1] = yc_sh + 0.003
        verts[row_ax[5]][2] = axilla_z + 0.0072

        verts[row_ax[6]][0] = ch_w_ax * 1.004
        verts[row_ax[6]][1] = 0.54 * verts[row_ax[6]][1] + 0.46 * y_s2[4] + 0.0020
        verts[row_ax[6]][2] = axilla_z - 0.0036
    else:
        verts[row_ax[4]][0] = ch_w_ax * 1.032
        verts[row_ax[4]][1] = 0.48 * verts[row_ax[4]][1] + 0.52 * y_s2[0] - 0.0032
        verts[row_ax[4]][2] = axilla_z - 0.0036

        verts[row_ax[5]][0] = ch_w_ax * 0.945
        verts[row_ax[5]][1] = yc_sh + 0.003
        verts[row_ax[5]][2] = axilla_z + 0.0125

        verts[row_ax[6]][0] = ch_w_ax * 1.038
        verts[row_ax[6]][1] = 0.52 * verts[row_ax[6]][1] + 0.48 * y_s2[4] + 0.0028
        verts[row_ax[6]][2] = axilla_z - 0.0048

    verts[row_ax[7]][1] = max(
        float(verts[row_ax[7]][1]),
        0.48 * float(verts[row_ax[6]][1]) + 0.52 * float(verts[row_ax[8]][1]) + 0.0042,
    )

    # 2. Front upper chest (cols 0..4) bridging [C0, C1, C2, S1[0], S2[0]] -> f_mid -> row_ax[0..4]
    f_top = [neck_r4[0], neck_r4[1], neck_r4[2], s1[0], s2[0]]
    f_mid: list[int] = []
    for j in range(5):
        p_t = verts[f_top[j]]
        p_b = verts[row_ax[j]]
        w_b = 0.48 if j <= 2 else 0.50
        pt = (1.0 - w_b) * p_t + w_b * p_b
        if j in (1, 2, 3):
            pt[1] -= 0.0020
        elif j == 4:
            pt[0] += 0.0038 if is_v28 else (0.0036 if is_collar else 0.0068)
            pt[1] -= 0.0028 if is_v28 else (0.0040 if is_collar else 0.0052)
        if j == 0:
            pt[0] = 0.0
        f_mid.append(len(verts))
        verts.append(pt)
    for j in (1, 2, 3):
        t_col = j / 4.0
        verts[f_mid[j]][0] = 0.55 * verts[f_mid[j]][0] + 0.45 * (
            verts[f_mid[4]][0] * t_col
        )
    for j in range(4):
        quads.append((f_top[j], f_mid[j], f_mid[j + 1], f_top[j + 1]))
        quads.append((f_mid[j], row_ax[j], row_ax[j + 1], f_mid[j + 1]))

    # 3. Back upper thorax / scapula (cols 6..10) bridging [S2[4], S1[4], C6, C7, C8] -> b_mid -> row_ax[6..10]
    b_top = [s2[4], s1[4], neck_r4[6], neck_r4[7], neck_r4[8]]
    b_mid: list[int] = []
    for idx in range(5):
        j = 6 + idx
        p_t = verts[b_top[idx]]
        p_b = verts[row_ax[j]]
        pt = 0.48 * p_t + 0.52 * p_b
        if idx == 0:
            pt[0] += 0.0048 if is_v28 else (0.0040 if is_collar else 0.0072)
            pt[1] += 0.0032 if is_v28 else (0.0040 if is_collar else 0.0052)
        elif idx == 1:
            pt[1] += 0.0072
        elif idx in (2, 3):
            pt[1] += 0.0036
        if j == 10:
            pt[0] = 0.0
        b_mid.append(len(verts))
        verts.append(pt)
    for idx, frac_x in ((1, 0.74), (2, 0.48), (3, 0.23)):
        verts[b_mid[idx]][0] = 0.55 * verts[b_mid[idx]][0] + 0.45 * (
            verts[b_mid[0]][0] * frac_x
        )
    for idx in range(4):
        j = 6 + idx
        quads.append((b_top[idx], b_mid[idx], b_mid[idx + 1], b_top[idx + 1]))
        quads.append((b_mid[idx], row_ax[j], row_ax[j + 1], b_mid[idx + 1]))

    arm_loop = [
        s2[2],  # 0: top acromion
        s2[1],  # 1: upper-front shoulder
        s2[0],  # 2: front deltoid
        f_mid[4],  # 3: anterior axillary fold
        row_ax[4],  # 4: front armpit corner
        row_ax[5],  # 5: armpit center floor
        row_ax[6],  # 6: back armpit corner
        b_mid[0],  # 7: posterior axillary fold
        s2[4],  # 8: back deltoid
        s2[3],  # 9: upper-back shoulder
    ]
    if is_v28:
        relax_ids = (
            set(s1) | set(s2) | set(f_mid[1:]) | set(b_mid[:-1]) | set(row_ax[3:8])
        )
    else:
        # Never smooth away acromion peak `s2[2]`, axillary vault `row_ax[5]`, or fold crests `row_ax[4,6], f_mid[4], b_mid[0]`!
        relax_ids = (
            set(s1)
            | {s2[0], s2[1], s2[3], s2[4]}
            | set(f_mid[1:4])
            | set(b_mid[1:4])
            | {row_ax[3], row_ax[7]}
        )
    return arm_loop, relax_ids
