"""Post-SubD C2 anatomical sculpting for a studio-grade commercial anime female base body.

Applies symmetric, pole-free, smooth anatomical landmark relief directly onto the subdivided
pure-quad body mesh while keeping the snapped jaw/earlobe neck rim (z >= chin_z - 0.015) and
ground-resting soles (z <= 0.002) strictly frozen.
"""

from __future__ import annotations

import numpy as np
from body_hand_sculpt import sculpt_upper_limb_and_hand
from body_skeleton import build_humanoid_skeleton


def _g(val: np.ndarray, mu: float, sigma: float) -> np.ndarray:
    """Smooth Gaussian bell curve."""
    d = (val - mu) / max(sigma, 1e-6)
    return np.exp(-0.5 * d * d)


def _sstep(a: float, b: float, x: np.ndarray) -> np.ndarray:
    """Vectorized C1 smoothstep."""
    t = np.clip((x - a) / max(abs(b - a), 1e-6), 0.0, 1.0)
    if b < a:
        t = 1.0 - np.clip((x - b) / max(abs(a - b), 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def sculpt_anime_body_anatomy(
    pos: np.ndarray,
    chin_z: float,
    params: dict[str, float],
    arm_profile: str = "v29",
    hand_pose: str = "relaxed",
) -> np.ndarray:
    """Sculpt clavicles, seamless teardrop bust, navel, peach glutes, knees, calves & malleoli.

    Coordinates are Blender Z-up meters: +X right, -Y front, +Y back, +Z up.
    """
    out = np.array(pos, dtype=np.float64, copy=True)
    x = out[:, 0]
    y = out[:, 1]
    z = out[:, 2]
    ax = np.abs(x)

    notch_z = chin_z - params["neck_length_m"]
    bust_z = chin_z - 0.212
    waist_z = chin_z - 0.325
    hip_z = chin_z - 0.525

    # Freeze mask: never disturb snapped jaw/earlobe rim or flat Z=0 foot soles
    neck_guard = _sstep(chin_z - 0.012, chin_z - 0.040, z)
    sole_guard = _sstep(0.004, 0.025, z)

    # 1. Clavicles (delicate S-curved collarbone ridge) + suprasternal notch + subtle SCM V-tendons
    front_mask = _sstep(0.015, -0.025, y)
    back_mask = _sstep(-0.015, 0.025, y)

    # Suprasternal hollow right at throat base (x=0, z=notch_z - 6mm)
    notch_dip = _g(ax, 0.0, 0.015) * _g(z, notch_z - 0.007, 0.013) * front_mask
    out[:, 1] += 0.0044 * notch_dip * neck_guard

    # Graceful slightly-rising S-curve clavicle ridge + acromion bony point & infraclavicular fossa!
    sh_w = params["shoulder_half_width_m"]
    sh_drop = np.tan(np.radians(params["shoulder_slope_deg"])) * (
        sh_w - params["neck_half_width_m"]
    )
    acrom_z_pt = notch_z - sh_drop
    clav_z = (notch_z - 0.010) + (acrom_z_pt + 0.006 - (notch_z - 0.010)) * _sstep(
        0.020, sh_w * 0.88, ax
    )
    clav_env = _sstep(0.014, 0.030, ax) * _sstep(sh_w * 0.96, sh_w * 0.82, ax)
    clav_ridge = _g(z, clav_z, 0.0080) * clav_env * front_mask
    clav_hollow_above = _g(z, clav_z + 0.014, 0.011) * clav_env * front_mask
    infraclav_fossa = (
        _g(ax, sh_w * 0.60, 0.022) * _g(z, clav_z - 0.019, 0.013) * front_mask
    )
    clav_scale = params["clavicle_relief_m"] / 0.0036
    out[:, 1] -= 0.0040 * clav_scale * clav_ridge * neck_guard
    out[:, 1] += 0.0028 * clav_scale * clav_hollow_above * neck_guard
    out[:, 1] += 0.0022 * clav_scale * infraclav_fossa * neck_guard

    # Subtle SCM V-tendon descending from mastoid to medial clavicle
    scm_x = 0.014 + 0.026 * _sstep(notch_z - 0.005, chin_z - 0.012, z)
    scm_band = _g(ax, scm_x, 0.008) * _sstep(notch_z - 0.012, notch_z + 0.006, z)
    out[:, 1] -= 0.0014 * scm_band * front_mask * neck_guard

    # 2. Silver-Wolf-matched S-curve anime teardrop bust:
    #    clean subtle upper-chest concavity above bust -> rounded full soft bust -> clean under-bust tuck!
    #    (Eliminates the straight triangular pigeon-chest ski-slope starting from the collarbone!)
    ch_w = params["chest_half_width_m"]
    bust_proj = max(0.018, params["bust_forward_m"] - params["chest_front_depth_m"])
    torso_core = _sstep(ch_w + 0.018, ch_w - 0.006, ax) * front_mask

    # Gentle upper-chest concavity between clavicle and upper bust root (Z ~ 1405-1440mm)
    upper_chest_hollow = (
        _g(ax, 0.0, 0.080) * _g(z, bust_z + 0.100, 0.028) * torso_core * neck_guard
    )
    out[:, 1] += 0.0032 * upper_chest_hollow

    # Broad horizontal dome centered at x = 0.50 * ch_w (~54mm), soft sternum valley at x = 0
    bx = 0.50 * ch_w
    h_sigma = 0.35 * ch_w
    x_lobe = _g(ax, bx, h_sigma) * (1.0 - 0.62 * _g(ax, 0.0, 0.018))
    # Soft Silver-Wolf teardrop bust: smooth upper slope (43mm) + fuller round lower cup (29mm), zero pointy cone!
    dz_b = z - (bust_z - 0.004)
    z_sigma = np.where(dz_b >= 0.0, 0.043, 0.029)
    z_lobe = np.exp(-0.5 * (np.abs(dz_b) / z_sigma) ** 1.85)
    lower_cup = _g(z, bust_z - 0.016, 0.022)
    bust_field = x_lobe * (z_lobe + 0.16 * lower_cup) * torso_core
    # Broad smooth C2 teardrop polish seamlessly bridging concentric cage breast loops into ribcage
    # (full, soft, rounded commercial anime bust — ~55mm ahead of slim hourglass waist!)
    out[:, 1] -= bust_proj * 0.56 * bust_field
    out[:, 2] -= 0.0044 * bust_field * _sstep(bust_z + 0.020, bust_z - 0.024, z)
    # Clean, soft under-bust return curve into slim ribcage
    under_crease = (
        _g(ax, bx, 0.31 * ch_w)
        * _g(z, bust_z - 0.048, 0.015)
        * torso_core
        * (1.0 - 0.68 * _g(ax, 0.0, 0.018))
    )
    out[:, 1] += 0.0028 * (bust_proj / 0.038) * under_crease

    # Subtle sternum cleavage softness between upper-mid breasts
    sternum_dip = _g(ax, 0.0, 0.017) * _g(z, bust_z - 0.002, 0.030) * torso_core
    out[:, 1] += 0.0028 * sternum_dip

    # 3. Torso / abdomen / waist / pelvis anatomical landmarks (kills smooth plastic vase look!)
    ab_core = _sstep(params["hip_half_width_m"] - 0.015, 0.065, ax) * front_mask
    # Subtle soft midline linea alba above navel
    linea = _g(ax, 0.0, 0.014) * _g(z, waist_z + 0.045, 0.055) * ab_core
    out[:, 1] += 0.0016 * linea
    # Delicate anime navel (belly button) indentation just below natural waist
    navel_z = waist_z - 0.034
    navel = _g(ax, 0.0, 0.0085) * _g(z, navel_z, 0.010) * ab_core
    out[:, 1] += 0.0042 * navel
    # Soft feminine lower-abdomen (hypogastrium) fullness below navel (sleek & youthful!)
    belly_soft = _g(ax, 0.0, 0.056) * _g(z, hip_z + 0.048, 0.055) * ab_core
    out[:, 1] -= 0.0026 * belly_soft
    # Subtle thoracic costal arch (肋弓下缘: 7th-10th rib margin diverging below sternum)
    costal_z = (waist_z + 0.088) - 0.046 * _sstep(0.016, 0.072, ax)
    costal_arch = (
        _g(z, costal_z, 0.012)
        * _sstep(0.012, 0.028, ax)
        * _sstep(0.085, 0.062, ax)
        * front_mask
    )
    out[:, 1] -= 0.0018 * costal_arch
    # Subtle lateral oblique waist sculpting + crisp ASIS (髂前上棘) pelvic bone point!
    iliac = _g(ax, params["hip_half_width_m"] * 0.58, 0.018) * _g(
        z, hip_z + 0.062, 0.022
    )
    out[:, 1] -= 0.0030 * iliac * front_mask

    # 4. Back skeletal anatomy: C7 vertebra, scapular spine & medial/inferior border, spine groove & PSIS!
    back_core = _sstep(ch_w + 0.025, ch_w - 0.008, ax) * back_mask
    # Subtle C7 (第七颈椎棘突) bony prominence at dorsal neck-thorax junction
    c7_bump = _g(ax, 0.0, 0.014) * _g(z, notch_z + 0.006, 0.014) * back_mask
    out[:, 1] += 0.0026 * c7_bump * neck_guard
    # Scapular spine (肩胛冈) sweeping smoothly outward into posterior deltoid without a lateral shading cliff!
    scap_spine_z = (bust_z + 0.082) + 0.020 * _sstep(0.036, 0.108, ax)
    scap_spine = (
        _g(z, scap_spine_z, 0.015)
        * _sstep(0.032, 0.048, ax)
        * _sstep(0.134, 0.074, ax)
        * back_mask
    )
    scap_blade = _g(ax, 0.060, 0.030) * _g(z, bust_z + 0.052, 0.046) * back_core
    scap_hollow = _g(ax, 0.026, 0.012) * _g(z, bust_z + 0.042, 0.042) * back_core
    out[:, 1] += (
        0.0022 * scap_spine + 0.0024 * scap_blade - 0.0016 * scap_hollow
    ) * neck_guard
    # Smooth central spine groove (美人沟) running gracefully from upper thoracic down to sacrum
    spine = (
        _g(ax, 0.0, 0.015)
        * _sstep(hip_z + 0.030, hip_z + 0.105, z)
        * _sstep(notch_z + 0.006, notch_z - 0.045, z)
        * back_mask
    )
    out[:, 1] -= 0.0044 * spine
    # Subtle dimples of Venus (sacral dimples) above glutes
    dimple = _g(ax, 0.038, 0.014) * _g(z, hip_z + 0.070, 0.016) * back_mask
    out[:, 1] -= 0.0028 * dimple

    # Taut, youthful, lifted Silver-Wolf peach gluteal domes + gentle sub-gluteal smile fold
    # (smooth C2 curve into hamstring — zero sharp shelf overhang or outer-buttock shading ridge!)
    glute_core = _sstep(params["hip_half_width_m"] + 0.015, 0.040, ax) * back_mask
    gx = 0.44 * params["hip_half_width_m"]
    glute_lobe = (
        _g(ax, gx, 0.060)
        * _g(z, hip_z - 0.020, 0.072)
        * (1.0 - 0.78 * _g(ax, 0.0, 0.016))
        * glute_core
    )
    out[:, 1] += 0.0080 * glute_lobe
    # Clean central gluteal cleft between left & right peach domes
    cleft = _g(ax, 0.0, 0.016) * _g(z, hip_z - 0.026, 0.062) * back_mask
    out[:, 1] -= 0.0092 * cleft
    # Delicate sub-gluteal fold (臀下微笑线) tucking smoothly into back of upper thigh (no cliff step!)
    subglute = (
        _g(ax, gx * 0.92, 0.052)
        * _g(z, hip_z - 0.094, 0.019)
        * glute_core
        * (1.0 - 0.35 * _g(ax, 0.0, 0.012))
    )
    out[:, 1] -= 0.0052 * subglute

    # 5. Leg skeletal landmarks: patella shield, tibial tuberosity, popliteal hollow & ankle malleoli!
    leg_mask = _sstep(0.90, 0.84, z) * sole_guard
    knee_z = 0.490
    knee_cx = 0.063
    patella = _g(ax, knee_cx, 0.021) * _g(z, knee_z + 0.004, 0.020) * front_mask
    tib_tub = _g(ax, knee_cx, 0.015) * _g(z, knee_z - 0.038, 0.014) * front_mask
    out[:, 1] -= (0.0040 * patella + 0.0022 * tib_tub) * leg_mask
    # Popliteal hollow behind knee
    popliteal = _g(ax, knee_cx, 0.022) * _g(z, knee_z - 0.004, 0.024) * back_mask
    out[:, 1] -= 0.0040 * popliteal * leg_mask
    # Crisp anterior tibial crest (胫骨前嵴)
    shin_front = (
        _g(ax, 0.060, 0.012)
        * _sstep(0.12, 0.20, z)
        * _sstep(0.45, 0.36, z)
        * front_mask
    )
    out[:, 1] -= 0.0026 * shin_front * leg_mask
    # Distinct medial (higher) & lateral (lower-posterior) ankle malleoli (内外踝骨点)
    sx = np.sign(x)
    med_mal = _g(ax, 0.036, 0.012) * _g(z, 0.096, 0.014) * _g(y, +0.004, 0.016)
    lat_mal = _g(ax, 0.092, 0.012) * _g(z, 0.082, 0.014) * _g(y, +0.012, 0.016)
    out[:, 0] -= sx * 0.0032 * med_mal * sole_guard
    out[:, 0] += sx * 0.0032 * lat_mal * sole_guard

    # 6. Upper-limb interlocking muscles, wrist, palm, knuckle & tendon anatomical landmarks:
    skel = build_humanoid_skeleton(chin_z, params, arm_profile=arm_profile)
    muscle_scale = float(params["arm_radius_mid_m"]) / 0.0308
    sculpt_upper_limb_and_hand(
        out, skel, sh_w, muscle_scale=muscle_scale, hand_pose=hand_pose
    )

    # Keep midline vertices strictly at X = 0.0 for exact symmetry
    out[np.abs(pos[:, 0]) < 1e-6, 0] = 0.0
    return out
