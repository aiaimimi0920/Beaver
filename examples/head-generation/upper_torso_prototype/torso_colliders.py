"""Fit non-overlapping Schema 3 Body capsules directly to the 6-head A-pose anime base body."""

from __future__ import annotations

import copy
import math
from typing import Any

import numpy as np
from dynamics_export import BONE_CHEST, BONE_NECK, _clamp_colliders_for_rest, _r3

# Canonical Beaver upper-arm bone indices (npr_performance_data.gd: arm.L=6 [-X], arm.R=8 [+X])
BONE_ARM_L = 6
BONE_ARM_R = 8


def _to_yup(zup: np.ndarray) -> np.ndarray:
    """Convert Blender Z-up (x, y_back, z_up) -> glTF Y-up (x, z_up, -y_back)."""
    arr = np.asarray(zup, dtype=np.float64)
    return np.column_stack([arr[:, 0], arr[:, 2], -arr[:, 1]])


def fit_torso_colliders(
    body_zup: np.ndarray,
    face_zup: np.ndarray,
    params: dict[str, float],
) -> list[dict[str, Any]]:
    """Build 7 anatomical non-overlapping upper-body capsules matching the A-pose anime base mesh."""
    body_y = _to_yup(body_zup)
    face_y = _to_yup(face_zup)
    chin_y = float(face_y[:, 1].min())
    notch_y = chin_y - params["neck_length_m"]
    sh_drop = math.tan(math.radians(params["shoulder_slope_deg"])) * (
        params["shoulder_half_width_m"] - params["neck_half_width_m"]
    )
    acrom_y = notch_y - sh_drop

    nk = body_y[(body_y[:, 1] >= notch_y) & (body_y[:, 1] <= chin_y - 0.004)]
    nk_z = float(nk[:, 2].mean()) if len(nk) else 0.002

    sh = body_y[(body_y[:, 1] >= acrom_y - 0.055) & (body_y[:, 1] <= acrom_y + 0.015)]
    sh_z_c = float(0.5 * (sh[:, 2].min() + sh[:, 2].max())) if len(sh) else -0.004

    ch_s = body_y[
        (body_y[:, 1] >= acrom_y - 0.220)
        & (body_y[:, 1] <= acrom_y - 0.060)
        & (np.abs(body_y[:, 0]) <= params["chest_half_width_m"] + 0.010)
    ]
    if len(ch_s):
        ch_z_min = float(ch_s[:, 2].min())
        ch_z_max = float(ch_s[:, 2].max())
        ch_r = float(0.5 * (ch_z_max - ch_z_min))
    else:
        ch_z_min, ch_r = -0.078, 0.078

    chest_r = round(max(0.070, min(0.088, ch_r + 0.003)), 5)
    ch_z_c = round(ch_z_min + chest_r - 0.004, 5)
    ch_span = round(
        max(0.032, min(0.048, params["chest_half_width_m"] - chest_r + 0.018)), 5
    )

    # Fit shoulder & arm capsules tightly to the actual slender A-pose deltoid/humerus centerline
    sh_x = float(params["shoulder_half_width_m"])
    abd = math.radians(max(10.0, params["arm_abduction_deg"] - 2.0))
    arm_pts = body_y[
        (np.abs(body_y[:, 0]) >= sh_x * 0.90)
        & (body_y[:, 1] >= acrom_y - 0.15)
        & (body_y[:, 1] <= acrom_y)
    ]
    delt_z = (
        float(0.5 * (arm_pts[:, 2].min() + arm_pts[:, 2].max()))
        if len(arm_pts)
        else sh_z_c
    )
    sh_end_x = round(sh_x + 0.008, 5)
    arm_x0 = round(sh_x + 0.014, 5)
    arm_y0 = round(acrom_y - 0.034, 5)
    arm_dx = math.sin(abd) * 0.21
    arm_dy = -math.cos(abd) * 0.21
    arm_x1 = round(arm_x0 + arm_dx, 5)
    arm_y1 = round(arm_y0 + arm_dy, 5)
    arm_r = round(max(0.033, min(0.040, params["arm_radius_top_m"] + 0.002)), 5)
    shoulder_r = round(max(0.039, min(0.046, params["arm_radius_top_m"] + 0.007)), 5)
    neck_r = round(max(0.034, min(0.046, params["neck_half_width_m"] + 0.005)), 5)

    return [
        {
            "name": "neck",
            "parent": BONE_NECK,
            "start": _r3(np.array([0.0, notch_y - 0.006, nk_z])),
            "end": _r3(np.array([0.0, chin_y - 0.002, nk_z])),
            "radius": neck_r,
        },
        {
            "name": "shoulder_l",
            "parent": BONE_CHEST,
            "start": _r3(np.array([-0.044, notch_y - 0.018, delt_z + 0.002])),
            "end": _r3(np.array([-sh_end_x, acrom_y - 0.024, delt_z + 0.002])),
            "radius": shoulder_r,
        },
        {
            "name": "shoulder_r",
            "parent": BONE_CHEST,
            "start": _r3(np.array([+0.044, notch_y - 0.018, delt_z + 0.002])),
            "end": _r3(np.array([+sh_end_x, acrom_y - 0.024, delt_z + 0.002])),
            "radius": shoulder_r,
        },
        {
            "name": "chest_upper",
            "parent": BONE_CHEST,
            "start": _r3(np.array([-ch_span, acrom_y - 0.100, ch_z_c])),
            "end": _r3(np.array([+ch_span, acrom_y - 0.100, ch_z_c])),
            "radius": chest_r,
        },
        {
            "name": "chest_mid",
            "parent": BONE_CHEST,
            "start": _r3(np.array([-ch_span, acrom_y - 0.210, ch_z_c - 0.004])),
            "end": _r3(np.array([+ch_span, acrom_y - 0.210, ch_z_c - 0.004])),
            "radius": round(chest_r + 0.002, 5),
        },
        {
            "name": "arm_l",
            "parent": BONE_ARM_L,
            "start": _r3(np.array([-arm_x0, arm_y0, delt_z])),
            "end": _r3(np.array([-arm_x1, arm_y1, delt_z - 0.008])),
            "radius": arm_r,
        },
        {
            "name": "arm_r",
            "parent": BONE_ARM_R,
            "start": _r3(np.array([+arm_x0, arm_y0, delt_z])),
            "end": _r3(np.array([+arm_x1, arm_y1, delt_z - 0.008])),
            "radius": arm_r,
        },
    ]


def refit_dynamics_colliders_to_torso(
    dyn_data: dict[str, Any],
    body_zup: np.ndarray,
    face_zup: np.ndarray,
    params: dict[str, float],
    body_vertex_count: int | None = None,
) -> dict[str, Any]:
    """Return a copy of Schema 3 dynamics with Body colliders & source_vertices['0'] synced."""
    out = copy.deepcopy(dyn_data)
    colliders = fit_torso_colliders(body_zup, face_zup, params)
    _clamp_colliders_for_rest(colliders, out.get("chains", []))
    out["colliders"] = colliders
    if (
        body_vertex_count is not None
        and isinstance(out.get("source_vertices"), dict)
        and not out.get("weights", {}).get("0")
    ):
        out["source_vertices"]["0"] = int(body_vertex_count)
    return out
