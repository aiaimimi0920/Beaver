"""Anatomical 8-section torso diagnostics, pole-hygiene checker & vertex-order identity guard."""

from __future__ import annotations

import hashlib
import math
from collections import Counter
from typing import Any

import numpy as np


def compute_cross_section_profile(
    face_zup: np.ndarray, body_zup: np.ndarray, params: dict[str, float]
) -> dict[str, Any]:
    """Measure 8 anatomical cross-sections normalized to neck_base -> hip_axis height."""
    f = np.asarray(face_zup, dtype=np.float64)
    v = np.asarray(body_zup, dtype=np.float64)
    chin_z = float(f[:, 2].min())
    notch_z = chin_z - params["neck_length_m"]
    hip_z = chin_z - 0.525
    core_h = max(notch_z - hip_z, 1e-6)

    # (name, z_abs, x_clip_to_exclude_abducted_arms)
    specs = [
        ("neck_base", notch_z + 0.006, 0.090),
        ("clavicle", notch_z - 0.018, 0.170),
        ("axilla", notch_z - 0.088, 0.125),
        ("bust", chin_z - 0.212, 0.125),
        ("rib_arch", chin_z - 0.265, 0.120),
        ("natural_waist", chin_z - 0.325, 0.120),
        ("iliac_crest", chin_z - 0.425, 0.170),
        ("hip_axis", hip_z, 0.205),
    ]
    sections: dict[str, dict[str, float]] = {}
    for name, z, x_lim in specs:
        band = v[(np.abs(v[:, 2] - z) <= 0.011) & (np.abs(v[:, 0]) <= x_lim)]
        if len(band) == 0:
            sections[name] = {
                "z_norm": round((z - hip_z) / core_h, 3),
                "width_mm": 0.0,
                "front_depth_mm": 0.0,
                "back_depth_mm": 0.0,
                "total_depth_mm": 0.0,
                "y_center_mm": 0.0,
                "depth_to_width_ratio": 0.0,
            }
            continue
        w = float(band[:, 0].max() - band[:, 0].min()) * 1000.0
        # Blender Z-up: -Y is FRONT, +Y is BACK
        front = float(-band[:, 1].min()) * 1000.0
        back = float(band[:, 1].max()) * 1000.0
        depth = front + back
        y_ctr = 0.5 * (float(band[:, 1].min()) + float(band[:, 1].max())) * 1000.0
        sections[name] = {
            "z_norm": round((z - hip_z) / core_h, 3),
            "width_mm": round(w, 2),
            "front_depth_mm": round(front, 2),
            "back_depth_mm": round(back, 2),
            "total_depth_mm": round(depth, 2),
            "y_center_mm": round(y_ctr, 2),
            "depth_to_width_ratio": round(depth / max(w, 1e-6), 3),
        }

    ax_f = sections["axilla"]["front_depth_mm"]
    bu_f = sections["bust"]["front_depth_mm"]
    ws_f = sections["natural_waist"]["front_depth_mm"]
    il_f = sections["iliac_crest"]["front_depth_mm"]
    return {
        "torso_core_height_mm": round(core_h * 1000.0, 2),
        "sections": sections,
        "posture_checks": {
            "chest_ahead_of_waist_mm": round(ax_f - ws_f, 2),
            "bust_ahead_of_waist_mm": round(bu_f - ws_f, 2),
            "bust_ahead_of_belly_mm": round(bu_f - il_f, 2),
            "lumbar_hollow_mm": round(
                sections["axilla"]["back_depth_mm"]
                - sections["natural_waist"]["back_depth_mm"],
                2,
            ),
            "glute_curve_mm": round(
                sections["hip_axis"]["back_depth_mm"]
                - sections["natural_waist"]["back_depth_mm"],
                2,
            ),
        },
    }


def inspect_cage_poles(
    cage_pos: np.ndarray,
    cage_quads: np.ndarray,
    chin_z: float,
    params: dict[str, float],
) -> dict[str, Any]:
    """Audit extraordinary vertices (valence != 4) on the pure-quad control cage."""
    deg: Counter[int] = Counter()
    for q in cage_quads.tolist():
        deg.update(q)

    notch_z = chin_z - params["neck_length_m"]
    sh_drop = math.tan(math.radians(params["shoulder_slope_deg"])) * (
        params["shoulder_half_width_m"] - params["neck_half_width_m"]
    )
    acrom_z = notch_z - sh_drop
    acrom_x = params["shoulder_half_width_m"] * 0.94

    acromion_poles = 0
    axilla_high_poles = 0  # valence >= 6 in shoulder/axilla/chest zone
    upper_body_poles: list[dict[str, Any]] = []
    for vi, d in sorted(deg.items()):
        if d == 4:
            continue
        x, y, z = (
            float(cage_pos[vi, 0]),
            float(cage_pos[vi, 1]),
            float(cage_pos[vi, 2]),
        )
        if z >= chin_z - 0.30 and z <= chin_z - 0.03:
            if abs(abs(x) - acrom_x) < 0.012 and abs(z - acrom_z) < 0.012:
                acromion_poles += 1
            if d >= 6 and abs(x) >= 0.03:
                axilla_high_poles += 1
            if x >= -1e-4:
                upper_body_poles.append(
                    {
                        "vid": int(vi),
                        "valence": int(d),
                        "xyz_mm": [
                            round(x * 1000.0, 1),
                            round(y * 1000.0, 1),
                            round(z * 1000.0, 1),
                        ],
                    }
                )
    return {
        "total_extraordinary_vertices": sum(1 for d in deg.values() if d != 4),
        "acromion_peak_poles": acromion_poles,
        "axilla_chest_valence6plus_poles": axilla_high_poles,
        "upper_body_poles_right": upper_body_poles,
    }


def compute_neck_connection_metrics(
    face_zup: np.ndarray,
    body_zup: np.ndarray,
    params: dict[str, float],
    face_tris: np.ndarray | None = None,
    body_tris: np.ndarray | None = None,
) -> dict[str, float]:
    """Measure head-neck connection continuity: nape dent, jaw seam gap & lower-occiput height."""
    from neck_seam_snap import extract_face_lower_rim

    f = np.asarray(face_zup, dtype=np.float64)
    v = np.asarray(body_zup, dtype=np.float64)
    chin_z = float(f[:, 2].min())
    head_h = max(float(f[:, 2].max()) - chin_z, 0.16)

    def _mid_y(z_target: float) -> tuple[float, float]:
        band = v[(np.abs(v[:, 0]) < 0.016) & (np.abs(v[:, 2] - z_target) < 0.009)]
        if len(band) == 0:
            return 0.0, 0.0
        # Blender Z-up: -Y is FRONT, +Y is BACK
        return float(-band[:, 1].min()) * 1000.0, float(band[:, 1].max()) * 1000.0

    mid_z = chin_z - 0.45 * float(params.get("neck_length_m", 0.046))
    _f_hi, b_hi = _mid_y(chin_z + 0.024)
    f_chin, b_chin = _mid_y(chin_z)
    f_mid, b_mid = _mid_y(mid_z)
    nape_dent = 0.5 * (b_hi + b_mid) - b_chin

    # Measure exact boundary-edge gap between Face's lower jaw->earlobe rim and Body's open rim
    arc_pts, _, _ = extract_face_lower_rim(f, face_tris)
    max_jaw_gap = 0.0
    med_jaw_gap = 0.0
    if body_tris is not None and len(body_tris) > 0 and len(arc_pts) >= 2:
        ec: Counter[tuple[int, int]] = Counter()
        for a, b, c in np.asarray(body_tris, dtype=np.int32).tolist():
            for u, w in ((a, b), (b, c), (c, a)):
                ec[(u, w) if u < w else (w, u)] += 1
        b_edges = np.asarray([e for e, cnt in ec.items() if cnt == 1], dtype=np.int32)
        if len(b_edges):
            ea = v[b_edges[:, 0]]
            eb = v[b_edges[:, 1]]
            eab = eb - ea
            ab2 = np.maximum(np.sum(eab * eab, axis=1), 1e-18)
            d_list = []
            for p in arc_pts:
                t = np.clip(np.sum((p - ea) * eab, axis=1) / ab2, 0.0, 1.0)
                proj = ea + t[:, None] * eab
                d_list.append(float(np.min(np.linalg.norm(proj - p, axis=1))) * 1000.0)
            max_jaw_gap = max(d_list)
            med_jaw_gap = float(np.median(d_list))

    occ_pct = (float(v[:, 2].max()) - chin_z) / head_h * 100.0
    return {
        "nape_dent_mm": round(nape_dent, 2),
        "upper_neck_front_mm": round(f_chin, 2),
        "mid_neck_front_mm": round(f_mid, 2),
        "upper_neck_back_mm": round(b_chin, 2),
        "mid_neck_back_mm": round(b_mid, 2),
        "max_jaw_seam_gap_mm": round(max_jaw_gap, 3),
        "median_jaw_seam_gap_mm": round(med_jaw_gap, 3),
        "occiput_height_pct_of_head": round(occ_pct, 1),
    }


def compute_mesh_vertex_identity(pos: np.ndarray, tris: np.ndarray) -> dict[str, Any]:
    """Compute exact vertex-order + topology fingerprint (same count != same vertex order!)."""
    p = np.ascontiguousarray(np.round(np.asarray(pos, dtype=np.float64), 6))
    t = np.ascontiguousarray(np.asarray(tris, dtype=np.int32))
    v_hash = hashlib.sha256(p.tobytes()).hexdigest()
    t_hash = hashlib.sha256(t.tobytes()).hexdigest()
    return {
        "vertex_count": len(p),
        "triangle_count": len(t),
        "vertex_order_sha256": v_hash,
        "topology_sha256": t_hash,
    }
