"""Schema-1 runtime performance & soft-tissue exporter for isolated upper_torso_prototype.

Matches `npr_performance_data.gd` and `npr_soft_tissue_data.gd` without adding bones or
changing Schema-1 (`16` canonical bones; finger phalanx joints remain explicitly uncovered).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from body_skeleton import CANONICAL_BONES

CANONICAL_ACTIONS: tuple[str, ...] = (
    "idle",
    "greeting",
    "look_around",
    "presentation",
)
CANONICAL_SHAPES: tuple[str, ...] = (
    "blink.L",
    "blink.R",
    "blink_mid.L",
    "blink_mid.R",
    "happy",
    "sad",
    "angry",
    "aa",
    "ee",
    "ih",
    "oh",
    "ou",
)

# Coordinate basis conversion: C_fwd maps Godot Y-up (x, y, z) -> Blender Z-up (x, -z, y);
# C_inv maps Blender Z-up (x, y, z) -> Godot Y-up (x, z, -y).
_C_FWD = np.array(
    [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 0.0, -1.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ],
    dtype=np.float64,
)
_C_INV = np.array(
    [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, -1.0, 0.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ],
    dtype=np.float64,
)


def _rot_mat(axis: list[float] | np.ndarray, angle_deg: float) -> np.ndarray:
    th = math.radians(angle_deg)
    if abs(th) < 1e-12:
        return np.eye(3, dtype=np.float64)
    u = np.asarray(axis, dtype=np.float64)
    u = u / max(float(np.linalg.norm(u)), 1e-12)
    x, y, z = float(u[0]), float(u[1]), float(u[2])
    c, s = math.cos(th), math.sin(th)
    k_mat = np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]], dtype=np.float64)
    return np.eye(3, dtype=np.float64) + s * k_mat + (1.0 - c) * (k_mat @ k_mat)


def _around_pt(rot: np.ndarray, pivot: np.ndarray) -> np.ndarray:
    mat = np.eye(4, dtype=np.float64)
    mat[:3, :3] = rot
    mat[:3, 3] = pivot - rot @ pivot
    return mat


def zup_deform_to_schema1_row3x4(mat_zup: np.ndarray) -> list[float]:
    """Convert a 4x4 Blender Z-up rest-to-pose matrix to Schema-1 Y-up row-major 3x4."""
    mat_yup = _C_INV @ mat_zup @ _C_FWD
    return [round(float(mat_yup[r, c]), 7) for r in range(3) for c in range(4)]


def pose_palette_schema1(
    skel: dict[str, Any],
    elbow_flex_deg: float = 0.0,
    forearm_twist_deg: float = 0.0,
    arm_fwd_deg: float = 0.0,
    arm_abd_deg: float = 0.0,
    neck_yaw_deg: float = 0.0,
    neck_pitch_deg: float = 0.0,
) -> list[list[float]]:
    """Compute the 16 canonical bone row-major 3x4 Y-up transforms for an anatomical pose."""
    bmap = {name: (par, h.copy(), t.copy()) for name, par, h, t in skel["bones_zup"]}
    mats = {name: np.eye(4, dtype=np.float64) for name, _, _, _ in skel["bones_zup"]}

    r_nk = _rot_mat([1.0, 0.0, 0.0], neck_pitch_deg * 0.45) @ _rot_mat(
        [0.0, 0.0, 1.0], neck_yaw_deg * 0.45
    )
    mats["neck"] = _around_pt(r_nk, bmap["neck"][1])
    r_hd = _rot_mat([1.0, 0.0, 0.0], neck_pitch_deg * 0.55) @ _rot_mat(
        [0.0, 0.0, 1.0], neck_yaw_deg * 0.55
    )
    mats["head"] = mats["neck"] @ _around_pt(r_hd, bmap["head"][1])

    r_arm = _rot_mat([-1.0, 0.0, 0.0], arm_fwd_deg) @ _rot_mat(
        [0.0, 1.0, 0.0], -arm_abd_deg
    )
    mats["arm.R"] = _around_pt(r_arm, bmap["arm.R"][1])

    arm_h = (mats["arm.R"] @ np.append(bmap["arm.R"][1], 1.0))[:3]
    arm_t = (mats["arm.R"] @ np.append(bmap["arm.R"][2], 1.0))[:3]
    hum_dir = (arm_t - arm_h) / max(float(np.linalg.norm(arm_t - arm_h)), 1e-12)
    flex_ax = np.cross(hum_dir, np.array([0.0, -1.0, 0.0], dtype=np.float64))
    flex_ax /= max(float(np.linalg.norm(flex_ax)), 1e-12)
    r_f1 = _rot_mat(flex_ax, elbow_flex_deg)
    m_fore1 = mats["arm.R"] @ _around_pt(r_f1, bmap["forearm.R"][1])

    fh_w = (m_fore1 @ np.append(bmap["forearm.R"][1], 1.0))[:3]
    ft_w = (m_fore1 @ np.append(bmap["forearm.R"][2], 1.0))[:3]
    fore_ax = (ft_w - fh_w) / max(float(np.linalg.norm(ft_w - fh_w)), 1e-12)
    r_f2 = _rot_mat(fore_ax, forearm_twist_deg) @ r_f1
    mats["forearm.R"] = mats["arm.R"] @ _around_pt(r_f2, bmap["forearm.R"][1])

    return [zup_deform_to_schema1_row3x4(mats[name]) for name in CANONICAL_BONES]


def remap_weights_to_imported_body(
    src_pos_zup: np.ndarray,
    src_weights: list[list[list[float | int]]],
    target_body_yup: np.ndarray,
) -> tuple[list[list[list[float | int]]], float]:
    """Map pre-export Z-up vertex weights onto post-GLB / Godot-imported Y-up Body surface 0."""
    tgt_y = np.asarray(target_body_yup, dtype=np.float64)
    tgt_zup = np.column_stack([tgt_y[:, 0], -tgt_y[:, 2], tgt_y[:, 1]])
    lut: dict[tuple[int, int, int], int] = {}
    q_src = np.round(src_pos_zup * 10000.0).astype(np.int64)
    for idx, key in enumerate(map(tuple, q_src.tolist())):
        lut.setdefault(key, idx)

    mapped: list[list[list[float | int]]] = []
    max_dist_m = 0.0
    q_tgt = np.round(tgt_zup * 10000.0).astype(np.int64)
    for idx, key in enumerate(map(tuple, q_tgt.tolist())):
        pt = tgt_zup[idx]
        si = lut.get(key)
        if si is None or float(np.linalg.norm(src_pos_zup[si] - pt)) > 1e-5:
            d2 = np.einsum("ij,ij->i", src_pos_zup - pt, src_pos_zup - pt)
            si = int(np.argmin(d2))
        max_dist_m = max(max_dist_m, float(np.linalg.norm(src_pos_zup[si] - pt)))
        mapped.append([list(pair) for pair in src_weights[si]])
    return mapped, max_dist_m


def export_performance_schema1(
    target_body_yup: np.ndarray,
    face_vertex_count: int,
    hair_vertex_count: int,
    src_pos_zup: np.ndarray,
    src_weights: list[list[list[float | int]]],
    skel: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build Schema-1 `performance_v1.json` dict aligned to target `[Body, Face, Hair]` surface 0."""
    body_w, max_map_m = remap_weights_to_imported_body(
        src_pos_zup, src_weights, target_body_yup
    )
    face_w = [[[5, 1.0]] for _ in range(int(face_vertex_count))]
    hair_w = [[[5, 1.0]] for _ in range(int(hair_vertex_count))]

    f_rest = pose_palette_schema1(skel)
    f_p4 = pose_palette_schema1(skel, 92.0, +48.0, +26.0, +16.0, +18.0, -8.0)
    f_p5 = pose_palette_schema1(skel, 92.0, -50.0, +24.0, +14.0, -18.0, +6.0)
    f_look = pose_palette_schema1(skel, neck_yaw_deg=+18.0, neck_pitch_deg=-4.0)

    perf = {
        "schema": 1,
        "bones": list(CANONICAL_BONES),
        "weights": [body_w, face_w, hair_w],
        "shapes": {name: [] for name in CANONICAL_SHAPES},
        "actions": {
            "idle": {"fps": 30, "frames": [f_rest, f_rest]},
            "greeting": {"fps": 30, "frames": [f_p4, f_p4]},
            "look_around": {"fps": 30, "frames": [f_rest, f_look]},
            "presentation": {"fps": 30, "frames": [f_p5, f_p5]},
        },
    }
    meta = {
        "body_vertex_count": len(body_w),
        "face_vertex_count": int(face_vertex_count),
        "hair_vertex_count": int(hair_vertex_count),
        "max_weight_remap_distance_mm": round(max_map_m * 1000.0, 6),
        "finger_bones_present": False,
        "finger_joint_coverage": "UNCOVERED_NO_FINGER_BONES_IN_SCHEMA1",
        "action_pose_mapping": {
            "idle": "P0_rest",
            "greeting": "P4_flex92_pron48",
            "look_around": "P0_rest_to_neck_yaw18",
            "presentation": "P5_flex92_sup50",
        },
    }
    return perf, meta


def export_soft_tissue_schema1(body_vertex_count: int) -> dict[str, Any]:
    """Build minimal valid Schema-1 `soft_tissue_v1.json` matching `npr_soft_tissue_data.gd`."""
    return {
        "schema": 1,
        "name": "soft_tissue_pressure",
        "source_vertices": int(body_vertex_count),
        "default": 0,
        "range": [0, 1],
        "deltas": [],
    }


def validate_performance_schema1(
    data: dict[str, Any], vertex_counts: tuple[int, int, int] | None = None
) -> list[str]:
    """Validate Schema-1 performance data identically to `npr_performance_data.gd`."""
    errors: list[str] = []
    if data.get("schema") != 1 or data.get("bones") != list(CANONICAL_BONES):
        errors.append(
            "Expected schema 1 and the canonical 16 bones in documented order"
        )
    weights = data.get("weights")
    if not isinstance(weights, list) or len(weights) != 3:
        return [*errors, "weights must contain body, face and hair arrays"]
    for role in range(3):
        arr = weights[role]
        if not isinstance(arr, list) or not arr:
            return [*errors, f"weights[{role}] must be a nonempty vertex array"]
        if vertex_counts is not None and len(arr) != vertex_counts[role]:
            errors.append(f"weights[{role}] does not match source topology")
        for infs in arr:
            if not isinstance(infs, list) or not (1 <= len(infs) <= 4):
                errors.append(f"weights[{role}] invalid influence count")
                break
            s = sum(float(w) for _, w in infs)
            if abs(s - 1.0) > 1e-5 or any(
                not (0 <= int(bi) < 16 and 0.0 <= float(w) <= 1.0) for bi, w in infs
            ):
                errors.append(
                    f"weights[{role}] requires 1-4 valid influences with sum 1"
                )
                break
    shapes = data.get("shapes")
    if not isinstance(shapes, dict) or any(k not in shapes for k in CANONICAL_SHAPES):
        errors.append("Missing required canonical face shapes")
    actions = data.get("actions")
    if not isinstance(actions, dict):
        errors.append("actions must be a dictionary")
    else:
        for name in CANONICAL_ACTIONS:
            clip = actions.get(name)
            frames = clip.get("frames") if isinstance(clip, dict) else None
            if (
                not isinstance(clip, dict)
                or clip.get("fps") != 30
                or not isinstance(frames, list)
                or len(frames) < 2
            ):
                errors.append(f"Invalid action clip: {name}")
                continue
            for fr in frames:
                if len(fr) != 16 or any(len(tr) != 12 for tr in fr):
                    errors.append(f"Invalid 3x4 frame palette in: {name}")
                    break
    return errors


def validate_soft_tissue_schema1(
    data: dict[str, Any], body_vertex_count: int = -1
) -> list[str]:
    """Validate Schema-1 soft tissue data identically to `npr_soft_tissue_data.gd`."""
    errors: list[str] = []
    if data.get("schema") != 1 or data.get("name") != "soft_tissue_pressure":
        errors.append("Expected schema 1 and name soft_tissue_pressure")
    cnt = data.get("source_vertices")
    if not isinstance(cnt, int) or cnt <= 0:
        errors.append("source_vertices must be a positive integer")
    elif body_vertex_count >= 0 and cnt != body_vertex_count:
        errors.append("source_vertices does not match original Body surface 0")
    if (
        data.get("default") != 0
        or data.get("range") != [0, 1]
        or not isinstance(data.get("deltas"), list)
    ):
        errors.append("Invalid default, range, or deltas array")
    return errors


def write_schema1_bundle(
    output_dir: Path,
    perf_data: dict[str, Any],
    soft_data: dict[str, Any],
) -> None:
    """Write validated `performance_v1.json` and `soft_tissue_v1.json` to `output_dir`."""
    (output_dir / "performance_v1.json").write_text(
        json.dumps(perf_data, separators=(",", ":"), ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (output_dir / "soft_tissue_v1.json").write_text(
        json.dumps(soft_data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
