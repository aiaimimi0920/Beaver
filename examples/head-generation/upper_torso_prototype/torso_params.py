"""Bounded anatomical parameters and anime body-family presets for the 6-head A-pose base body."""

from __future__ import annotations

import math
from typing import Any

# Each key maps to (default, min_bound, max_bound).
# Includes explicit Three-Volume depth & tilt controls (thoracic ribcage, waist bridge, pelvis).
LIMITS: dict[str, tuple[float, float, float]] = {
    "neck_half_width_m": (0.0302, 0.025, 0.050),
    "neck_half_depth_m": (0.0278, 0.023, 0.050),
    "neck_length_m": (0.052, 0.036, 0.088),
    "neck_forward_tilt_deg": (9.5, 0.0, 15.0),
    "shoulder_half_width_m": (0.128, 0.104, 0.172),
    "shoulder_slope_deg": (17.2, 6.0, 24.0),
    "clavicle_relief_m": (0.0036, 0.0, 0.009),
    "chest_half_width_m": (0.106, 0.078, 0.140),
    "chest_front_depth_m": (0.0705, 0.040, 0.092),
    "chest_back_depth_m": (0.060, 0.036, 0.092),
    "thoracic_tilt_deg": (3.2, 0.0, 14.0),
    "bust_forward_m": (0.117, 0.066, 0.158),
    "ribcage_half_width_m": (0.093, 0.068, 0.128),
    "waist_half_width_m": (0.081, 0.062, 0.118),
    "waist_front_depth_m": (0.062, 0.038, 0.086),
    "hip_half_width_m": (0.154, 0.112, 0.195),
    "pelvis_front_depth_m": (0.076, 0.044, 0.102),
    "pelvis_back_depth_m": (0.094, 0.060, 0.130),
    "pelvic_tilt_deg": (6.0, 0.0, 18.0),
    "back_curve_m": (0.056, 0.034, 0.086),
    "torso_bottom_drop_m": (0.625, 0.360, 0.680),
    "arm_length_m": (0.416, 0.200, 0.640),
    "arm_abduction_deg": (23.5, 10.0, 48.0),
    "arm_radius_top_m": (0.0385, 0.024, 0.054),
    "arm_radius_mid_m": (0.0308, 0.019, 0.044),
    "leg_thigh_radius_m": (0.079, 0.052, 0.105),
    "leg_calf_radius_m": (0.051, 0.032, 0.068),
}

# Distinct anime design-family presets sharing one semantic pure-quad topology & rig convention.
BODY_PRESETS: dict[str, dict[str, float]] = {
    "anime_standard": {},
    "anime_slender": {
        "neck_half_width_m": 0.0288,
        "neck_half_depth_m": 0.0266,
        "neck_length_m": 0.053,
        "shoulder_half_width_m": 0.121,
        "shoulder_slope_deg": 18.0,
        "chest_half_width_m": 0.099,
        "chest_front_depth_m": 0.0655,
        "chest_back_depth_m": 0.056,
        "bust_forward_m": 0.098,
        "ribcage_half_width_m": 0.087,
        "waist_half_width_m": 0.076,
        "waist_front_depth_m": 0.057,
        "hip_half_width_m": 0.143,
        "pelvis_front_depth_m": 0.070,
        "pelvis_back_depth_m": 0.084,
        "back_curve_m": 0.052,
        "arm_length_m": 0.410,
        "arm_radius_top_m": 0.0355,
        "arm_radius_mid_m": 0.0282,
        "leg_thigh_radius_m": 0.072,
        "leg_calf_radius_m": 0.046,
    },
    "anime_curvy": {
        "neck_half_width_m": 0.0318,
        "neck_half_depth_m": 0.0292,
        "neck_length_m": 0.051,
        "shoulder_half_width_m": 0.134,
        "shoulder_slope_deg": 16.4,
        "chest_half_width_m": 0.113,
        "chest_front_depth_m": 0.0755,
        "chest_back_depth_m": 0.064,
        "bust_forward_m": 0.137,
        "ribcage_half_width_m": 0.098,
        "waist_half_width_m": 0.085,
        "waist_front_depth_m": 0.066,
        "hip_half_width_m": 0.166,
        "pelvis_front_depth_m": 0.082,
        "pelvis_back_depth_m": 0.105,
        "pelvic_tilt_deg": 7.5,
        "back_curve_m": 0.059,
        "arm_length_m": 0.422,
        "arm_radius_top_m": 0.0412,
        "arm_radius_mid_m": 0.0332,
        "leg_thigh_radius_m": 0.085,
        "leg_calf_radius_m": 0.055,
    },
}


def validate(
    overrides: dict[str, Any] | None = None, preset: str = "anime_standard"
) -> dict[str, float]:
    """Validate and merge a named body-family preset + optional bounded overrides."""
    if preset not in BODY_PRESETS:
        raise ValueError(f"Unknown body preset: {preset}")
    out = {k: v[0] for k, v in LIMITS.items()}
    merged: dict[str, Any] = dict(BODY_PRESETS[preset])
    if overrides:
        merged.update(overrides)
    for k, raw in merged.items():
        if k not in LIMITS:
            raise ValueError(f"Unknown torso parameter: {k}")
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise TypeError(f"{k} must be numeric")
        val = float(raw)
        if not math.isfinite(val):
            raise ValueError(f"{k} must be finite")
        _, lo, hi = LIMITS[k]
        if not (lo <= val <= hi):
            raise ValueError(f"{k}={val} out of bounds [{lo}, {hi}]")
        out[k] = val
    return out


def compute_proportion_report(
    face_zup: Any, body_zup: Any, params: dict[str, float]
) -> dict[str, Any]:
    """Compute 6-head anime full-body proportion metrics and cranial-tuck verification."""
    import numpy as np

    f = np.asarray(face_zup, dtype=np.float64)
    t = np.asarray(body_zup, dtype=np.float64)
    chin_z = float(f[:, 2].min())
    brow_top_z = float(f[:, 2].max())
    face_h = brow_top_z - chin_z
    est_head_h = face_h + 0.065
    front_f = f[f[:, 1] < -0.005]
    skull_w = (
        float(2.0 * np.percentile(np.abs(front_f[:, 0]), 98))
        if len(front_f)
        else float(2.0 * np.percentile(np.abs(f[:, 0]), 95))
    )
    ear_w = float(f[:, 0].max() - f[:, 0].min())

    body_top_z = float(t[:, 2].max())
    body_bot_z = float(t[:, 2].min())
    est_total_h = (chin_z + est_head_h) - body_bot_z

    notch_z = chin_z - params["neck_length_m"]
    sh_drop = math.tan(math.radians(params["shoulder_slope_deg"])) * (
        params["shoulder_half_width_m"] - params["neck_half_width_m"]
    )
    sh_z = notch_z - sh_drop - 0.030
    sh_band = t[np.abs(t[:, 2] - sh_z) <= 0.008]
    shoulder_w = (
        float(sh_band[:, 0].max() - sh_band[:, 0].min()) if len(sh_band) else 0.0
    )

    nk_z = chin_z - 0.45 * params["neck_length_m"]
    nk_band = t[np.abs(t[:, 2] - nk_z) <= 0.010]
    neck_w = float(nk_band[:, 0].max() - nk_band[:, 0].min()) if len(nk_band) else 0.0

    wst_z = chin_z - 0.325
    ws_band = t[(np.abs(t[:, 2] - wst_z) <= 0.020) & (np.abs(t[:, 0]) < 0.125)]
    waist_w = float(ws_band[:, 0].max() - ws_band[:, 0].min()) if len(ws_band) else 0.0

    hip_z = chin_z - 0.525
    hp_band = t[(np.abs(t[:, 2] - hip_z) <= 0.022) & (np.abs(t[:, 0]) < 0.21)]
    hip_w = float(hp_band[:, 0].max() - hp_band[:, 0].min()) if len(hp_band) else 0.0

    return {
        "face_height_mm": round(face_h * 1000.0, 2),
        "estimated_full_head_height_mm": round(est_head_h * 1000.0, 2),
        "estimated_head_count": round(est_total_h / max(est_head_h, 1e-6), 2),
        "skull_width_mm": round(skull_w * 1000.0, 2),
        "ear_span_mm": round(ear_w * 1000.0, 2),
        "neck_width_mm": round(neck_w * 1000.0, 2),
        "shoulder_width_mm": round(shoulder_w * 1000.0, 2),
        "waist_width_mm": round(waist_w * 1000.0, 2),
        "hip_width_mm": round(hip_w * 1000.0, 2),
        "neck_to_skull_width_ratio": round(neck_w / max(skull_w, 1e-6), 3),
        "shoulder_to_skull_width_ratio": round(shoulder_w / max(skull_w, 1e-6), 3),
        "shoulder_to_head_height_ratio": round(shoulder_w / max(est_head_h, 1e-6), 3),
        "waist_to_shoulder_ratio": round(waist_w / max(shoulder_w, 1e-6), 3),
        "waist_to_hip_ratio": round(waist_w / max(hip_w, 1e-6), 3),
        "neck_tuck_above_chin_mm": round((body_top_z - chin_z) * 1000.0, 2),
        "foot_sole_z_mm": round(body_bot_z * 1000.0, 2),
        "torso_vertical_span_mm": round((body_top_z - body_bot_z) * 1000.0, 2),
    }
