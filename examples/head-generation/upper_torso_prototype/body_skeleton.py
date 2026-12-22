"""Skeleton-first humanoid rig & non-elliptical bony cross-section engine for anime base bodies.

Defines the 3D articulated humanoid skeleton (matching Beaver's canonical 16-bone Schema-1
`npr_rig_layout_data.gd` contract plus anatomical bony landmarks) BEFORE mesh lofting, so every
torso and limb ring is anchored to real bone axes, physiological joint micro-bends, and bone-backed
surface planes (scapular blades, S-clavicle, acromion shelf, costal arch, ASIS/sacrum/trochanter,
olecranon elbow, brachioradialis/flexor forearm asymmetry, patella shield, and malleoli ankle).
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from body_arm_v30_section import shape_arm_v30_uv, v30_gh_coords
from body_arm_v31_section import shape_arm_v31_uv, v31_gh_coords
from body_skin_weights import _sstep01, compute_skeleton_skin_weights

__all__ = [
    "CANONICAL_BONES",
    "build_humanoid_skeleton",
    "compute_skeleton_skin_weights",
    "export_rig_layout_schema1",
    "shape_arm_skeletal_uv",
    "shape_leg_skeletal_xy",
    "shape_thoracic_pelvic_xy",
    "validate_rig_layout_schema1",
]

CANONICAL_BONES: tuple[str, ...] = (
    "root",
    "hips",
    "spine",
    "chest",
    "neck",
    "head",
    "arm.L",
    "forearm.L",
    "arm.R",
    "forearm.R",
    "thigh.L",
    "shin.L",
    "thigh.R",
    "shin.R",
    "secondary.L",
    "secondary.R",
)


def _zup_to_godot_yup(pt_zup: np.ndarray | list[float]) -> list[float]:
    """Convert Blender Z-up (+X right, -Y front, +Z up) to Godot Y-up (+X right, +Y up, +Z front)."""
    return [
        round(float(pt_zup[0]), 6),
        round(float(pt_zup[2]), 6),
        round(float(-pt_zup[1]), 6),
    ]


def build_humanoid_skeleton(
    chin_z: float, p: dict[str, float], arm_profile: str = "v29"
) -> dict[str, Any]:
    """Construct the 3D anatomical humanoid skeleton & bony landmarks in Blender Z-up meters."""
    notch_z = chin_z - p["neck_length_m"]
    sh_w = p["shoulder_half_width_m"]
    sh_drop = math.tan(math.radians(p["shoulder_slope_deg"])) * (
        sh_w - p["neck_half_width_m"]
    )
    acrom_z = notch_z - sh_drop
    waist_z = chin_z - 0.328
    hip_z = chin_z - 0.525

    hips_head = np.array([0.0, +0.008, hip_z - 0.045], dtype=np.float64)
    hips_tail = np.array([0.0, +0.004, hip_z + 0.085], dtype=np.float64)
    spine_tail = np.array([0.0, -0.003, waist_z + 0.045], dtype=np.float64)
    chest_tail = np.array([0.0, +0.006, notch_z - 0.006], dtype=np.float64)
    head_piv = np.array([0.0, -0.006, chin_z + 0.018], dtype=np.float64)
    crown_pt = np.array([0.0, +0.002, chin_z + 0.235], dtype=np.float64)

    # Keep bone segment lengths untouched (223.6mm humerus + 192.4mm forearm = 416.0mm, matching Silver Wolf);
    # in v29, seat GH at the true glenoid-deltoid sphere center (`sh_w*0.946, acrom_z-0.028`) to prevent overhead hump.
    if arm_profile == "v28":
        gh_x, gh_y, gh_z = sh_w * 0.96, +0.006, acrom_z - 0.032
    elif arm_profile == "v29":
        gh_x, gh_y, gh_z = sh_w * 0.946, +0.005, acrom_z - 0.028
    elif arm_profile == "v31":
        gh_x, gh_y, gh_z = v31_gh_coords(sh_w, acrom_z)
    else:
        gh_x, gh_y, gh_z = v30_gh_coords(sh_w, acrom_z)

    arm_len = p["arm_length_m"]
    abd_up = math.radians(max(10.0, p["arm_abduction_deg"] - 3.3))
    abd_fo = math.radians(min(48.0, p["arm_abduction_deg"] + 3.5))
    t_hum = np.array([math.sin(abd_up), +0.062, -math.cos(abd_up)], dtype=np.float64)
    t_hum /= float(np.linalg.norm(t_hum))
    t_rad = np.array([math.sin(abd_fo), -0.158, -math.cos(abd_fo)], dtype=np.float64)
    t_rad /= float(np.linalg.norm(t_rad))

    gh_r = np.array([gh_x, gh_y, gh_z], dtype=np.float64)
    elbow_r = gh_r + t_hum * (arm_len * 0.5375)
    wrist_r = elbow_r + t_rad * (arm_len * 0.4625)

    hip_sock_r = np.array([0.080, +0.004, hip_z - 0.072], dtype=np.float64)
    knee_r = np.array([0.063, -0.011, 0.490], dtype=np.float64)
    ankle_r = np.array([0.064, +0.008, 0.088], dtype=np.float64)

    bust_z = acrom_z - 0.118
    bx = 0.50 * p["chest_half_width_m"]
    sec_head_r = np.array([bx, -0.032, bust_z + 0.012], dtype=np.float64)
    sec_tail_r = np.array(
        [bx * 1.04, -p["bust_forward_m"] * 0.92, bust_z - 0.006], dtype=np.float64
    )

    def _mir_x(pt: np.ndarray) -> np.ndarray:
        return np.array([-pt[0], pt[1], pt[2]], dtype=np.float64)

    bones_zup: list[tuple[str, str | None, np.ndarray, np.ndarray]] = [
        ("root", None, np.array([0.0, 0.0, 0.0]), np.array([0.0, 0.0, 0.12])),
        ("hips", "root", hips_head, hips_tail),
        ("spine", "hips", hips_tail, spine_tail),
        ("chest", "spine", spine_tail, chest_tail),
        ("neck", "chest", chest_tail, head_piv),
        ("head", "neck", head_piv, crown_pt),
        ("arm.L", "chest", _mir_x(gh_r), _mir_x(elbow_r)),
        ("forearm.L", "arm.L", _mir_x(elbow_r), _mir_x(wrist_r)),
        ("arm.R", "chest", gh_r, elbow_r),
        ("forearm.R", "arm.R", elbow_r, wrist_r),
        ("thigh.L", "hips", _mir_x(hip_sock_r), _mir_x(knee_r)),
        ("shin.L", "thigh.L", _mir_x(knee_r), _mir_x(ankle_r)),
        ("thigh.R", "hips", hip_sock_r, knee_r),
        ("shin.R", "thigh.R", knee_r, ankle_r),
        ("secondary.L", "chest", _mir_x(sec_head_r), _mir_x(sec_tail_r)),
        ("secondary.R", "chest", sec_head_r, sec_tail_r),
    ]

    landmarks = {
        "chin_z": chin_z,
        "notch_z": notch_z,
        "c7_z": notch_z + 0.008,
        "acrom_z": acrom_z,
        "axilla_z": acrom_z - 0.068,
        "chest_half_w": float(p["chest_half_width_m"]),
        "bust_z": bust_z,
        "waist_z": waist_z,
        "hip_z": hip_z,
        "sternoclavicular_r": np.array(
            [0.018, -p["chest_front_depth_m"] * 0.68, notch_z - 0.006]
        ),
        "acromion_r": np.array([sh_w * 0.90, +0.008, acrom_z + 0.002]),
        "scapula_med_r": np.array(
            [0.042, +p["chest_back_depth_m"] * 0.96, acrom_z - 0.032]
        ),
        "scapula_inf_r": np.array(
            [0.056, +p["chest_back_depth_m"] * 0.94, bust_z - 0.010]
        ),
        "glenohumeral_r": gh_r,
        "elbow_r": elbow_r,
        "wrist_r": wrist_r,
        "t_humerus_r": t_hum,
        "t_forearm_r": t_rad,
        "pronation_deg": (
            21.5 if arm_profile == "v28" else (31.0 if arm_profile == "v29" else 29.5)
        ),
        "asis_r": np.array(
            [
                p["hip_half_width_m"] * 0.58,
                -p["pelvis_front_depth_m"] * 0.94,
                hip_z + 0.058,
            ]
        ),
        "psis_r": np.array([0.038, +p["back_curve_m"] + 0.008, hip_z + 0.068]),
        "trochanter_r": np.array([p["hip_half_width_m"] * 0.99, +0.008, hip_z - 0.036]),
        "hip_socket_r": hip_sock_r,
        "knee_r": knee_r,
        "ankle_r": ankle_r,
    }
    return {"bones_zup": bones_zup, "landmarks": landmarks, "arm_profile": arm_profile}


def export_rig_layout_schema1(skel: dict[str, Any]) -> dict[str, Any]:
    """Export Beaver's canonical 16-bone Schema-1 `rig_layout_v1.json` in Godot Y-up coordinates."""
    rows = []
    for name, parent, h_zup, t_zup in skel["bones_zup"]:
        rows.append(
            {
                "name": name,
                "parent": parent,
                "head": _zup_to_godot_yup(h_zup),
                "tail": _zup_to_godot_yup(t_zup),
            }
        )
    return {"schema": 1, "bones": rows}


def validate_rig_layout_schema1(data: dict[str, Any]) -> list[str]:
    """Validate Schema-1 rig layout identically to `npr_rig_layout_data.gd`."""
    errors: list[str] = []
    if data.get("schema") != 1:
        errors.append("Expected rig layout schema 1")
    bones = data.get("bones")
    if not isinstance(bones, list) or len(bones) != len(CANONICAL_BONES):
        errors.append("Rig layout requires all 16 canonical bones in documented order")
        return errors
    seen: set[str] = set()
    for idx, row in enumerate(bones):
        exp = CANONICAL_BONES[idx]
        if row.get("name") != exp:
            errors.append(f"Bone {idx} must be {exp}")
        parent = row.get("parent")
        if idx == 0 and parent is not None:
            errors.append("root requires null parent")
        elif idx > 0 and (not isinstance(parent, str) or parent not in seen):
            errors.append(f"Invalid parent for {exp}")
        h, t = row.get("head"), row.get("tail")
        if (
            not isinstance(h, list)
            or not isinstance(t, list)
            or len(h) != 3
            or len(t) != 3
            or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in h + t)
        ):
            errors.append(f"Non-finite endpoints for {exp}")
        elif sum((a - b) ** 2 for a, b in zip(h, t, strict=True)) <= 1e-12:
            errors.append(f"Zero-length bone segment: {exp}")
        seen.add(exp)
    return errors


def shape_thoracic_pelvic_xy(
    x: float,
    y: float,
    th: float,
    opt: dict[str, float],
) -> tuple[float, float]:
    """Apply non-elliptical skeletal planes to torso cross-sections (scapula, sternum, sacrum, ilium)."""
    sx, cf = math.sin(th), math.cos(th)
    sternum_flat = opt.get("sternum", 0.0)
    if sternum_flat > 0.0 and cf > 0.75:
        y += sternum_flat * ((cf - 0.75) / 0.25) ** 1.5

    scap = opt.get("scap", 0.0)
    if scap > 0.0 and cf < 0.0:
        w_blade = math.exp(-0.5 * ((th - 0.74 * math.pi) / (0.12 * math.pi)) ** 2)
        w_erector = math.exp(-0.5 * ((th - 0.91 * math.pi) / (0.055 * math.pi)) ** 2)
        y += scap * (0.85 * w_blade + 0.45 * w_erector)
        x += scap * 0.22 * w_blade

    asis = opt.get("asis", 0.0)
    if asis > 0.0 and cf > 0.0:
        w_asis = math.exp(-0.5 * ((th - 0.28 * math.pi) / (0.09 * math.pi)) ** 2)
        y -= asis * w_asis
        x += asis * 0.35 * w_asis

    hip_plane = opt.get("hip_plane", 0.0)
    if hip_plane > 0.0:
        w_lat = math.exp(-0.5 * ((th - 0.52 * math.pi) / (0.13 * math.pi)) ** 2)
        x -= hip_plane * w_lat * sx

    sacrum_flat = opt.get("sacrum", 0.0)
    if sacrum_flat > 0.0 and cf < -0.78:
        y -= sacrum_flat * ((-cf - 0.78) / 0.22) ** 1.4

    return x, y


def shape_arm_skeletal_uv(
    frac: float,
    ca: float,
    sa: float,
    r_u: float,
    r_v: float,
    distributed_elbow: bool = False,
    arm_profile: str = "v29",
) -> tuple[float, float]:
    """Non-cylindrical interlocking cross-sections from deltoid hood -> epicondyles/olecranon -> flat wrist."""
    du = r_u * ca
    dv = r_v * sa

    if arm_profile == "v30":
        return shape_arm_v30_uv(frac, ca, sa, r_u, r_v)
    if arm_profile == "v31":
        return shape_arm_v31_uv(frac, ca, sa, r_u, r_v)

    if arm_profile == "v28":
        if frac < 0.26:
            w_hood = 1.0 - frac / 0.26
            if ca > 0.05:
                du += 0.0018 * w_hood * ((ca - 0.05) / 0.95)
            elif ca < -0.50 and abs(sa) < 0.50:
                du *= 1.0 - 0.075 * w_hood * (1.0 - abs(sa) / 0.50)
            if sa > 0.20 and ca > -0.25:
                dv += 0.0014 * w_hood * ((sa - 0.20) / 0.80) * ((ca + 0.25) / 1.25)
        w_delt_ins = math.exp(-0.5 * ((frac - 0.355) / 0.078) ** 2)
        w_med_bic = math.exp(-0.5 * ((frac - 0.345) / 0.088) ** 2)
        w_ant_bic = math.exp(-0.5 * ((frac - 0.382) / 0.096) ** 2)
        w_tri_hi = math.exp(-0.5 * ((frac - 0.255) / 0.086) ** 2)
        dist_w = (
            _sstep01(0.36, 0.43, frac) * (1.0 - _sstep01(0.67, 0.74, frac))
            if distributed_elbow
            else 0.0
        )
        w_tri_tend = math.exp(-0.5 * ((frac - 0.468) / (0.056 + 0.012 * dist_w)) ** 2)
        if ca > 0.20:
            du -= 0.0012 * w_delt_ins * ((ca - 0.20) / 0.80) ** 1.2
        elif ca < -0.15:
            inf_w = (-ca - 0.15) / 0.85
            du -= (0.0018 * w_med_bic + 0.0014 * w_tri_hi * max(0.0, sa)) * inf_w
            du += (0.0016 - 0.0005 * dist_w) * w_tri_tend * inf_w
        if sa < -0.15:
            dv -= 0.0020 * w_ant_bic * ((-sa - 0.15) / 0.85)
        elif sa > 0.15:
            post_w = (sa - 0.15) / 0.85
            dv += (
                0.0020 * w_tri_hi * post_w
                - (0.0018 - 0.0006 * dist_w) * w_tri_tend * post_w
            )
        w_elb = math.exp(-0.5 * ((frac - 0.5375) / (0.044 + 0.016 * dist_w)) ** 2)
        if w_elb > 0.01:
            w_lat_epi = math.exp(-0.5 * ((frac - 0.522) / (0.040 + 0.012 * dist_w)) ** 2)
            w_med_epi = math.exp(-0.5 * ((frac - 0.544) / (0.040 + 0.012 * dist_w)) ** 2)
            if ca > 0.25:
                du += (0.0010 - 0.0002 * dist_w) * w_lat_epi * (ca * ca)
            elif ca < -0.25:
                du -= (0.0014 - 0.0003 * dist_w) * w_med_epi * (ca * ca)
            if sa > 0.25:
                if abs(ca) < 0.45:
                    dv += (0.0010 + 0.0003 * dist_w) * w_elb * (1.0 - abs(ca) / 0.45)
                else:
                    dv -= (
                        (0.0014 - 0.0008 * dist_w)
                        * w_elb
                        * ((abs(ca) - 0.45) / 0.55)
                    )
            elif sa < -0.30:
                dv += (0.0012 - 0.0006 * dist_w) * w_elb * ((-sa - 0.30) / 0.70) ** 1.2
        w_brachio = math.exp(-0.5 * ((frac - 0.625) / 0.095) ** 2)
        w_flexor = math.exp(-0.5 * ((frac - 0.695) / 0.095) ** 2)
        if w_brachio > 0.01 and ca > 0.0 and sa < 0.35:
            br_dir = max(0.0, 0.84 * ca - 0.54 * sa)
            du += 0.0016 * w_brachio * (br_dir**1.25)
            dv -= 0.0007 * w_brachio * (br_dir**1.25)
        if w_flexor > 0.01 and ca < -0.05 and sa < 0.45:
            fl_dir = max(0.0, -0.82 * ca - 0.35 * sa)
            du -= 0.0014 * w_flexor * (fl_dir**1.25)
            dv -= 0.0006 * w_flexor * (fl_dir**1.25)
        if 0.75 <= frac <= 1.00:
            w_blade = math.sin(0.5 * math.pi * min(1.0, (frac - 0.75) / 0.21)) ** 1.2
            du *= 1.0 - 0.08 * w_blade
            if abs(sa) > 0.45:
                dv += math.copysign(0.0011 * w_blade * ((abs(sa) - 0.45) / 0.55), sa)
            if ca < -0.15 and frac <= 0.97:
                w_vol = math.sin(math.pi * (frac - 0.75) / 0.22)
                du += 0.0014 * w_vol * (-ca - 0.15)
        if frac >= 0.92:
            w_wr = (frac - 0.92) / 0.08
            if sa > 0.25 and ca > 0.0:
                dv += 0.0014 * w_wr * sa * ca
        return du, dv

    # ── v29 Non-Cylindrical Chain-Link Arm & Forearm Cross-Sections ──
    # 1. Proximal deltoid hood + anterior/posterior axillary fold ridges + concave central underarm hollow
    if frac < 0.27:
        w_hood = 1.0 - frac / 0.27
        if ca > 0.0:
            du += 0.0028 * w_hood * (ca**0.85)
        elif ca < -0.35:
            if abs(sa) < 0.46:
                # Central axillary recess (prevents round tube plugged into chest wall)
                du *= 1.0 - 0.115 * w_hood * (1.0 - abs(sa) / 0.46)
            else:
                # Anterior pectoral & posterior latissimus fold continuations onto humerus
                dv += math.copysign(0.0024 * w_hood * ((abs(sa) - 0.46) / 0.54), sa)

    # 2. Upper-arm AP-deep muscular triangle -> distal supracondylar paddle (flat triceps sheet + wide epicondyles)
    w_delt_ins = math.exp(-0.5 * ((frac - 0.365) / 0.068) ** 2)
    w_ant_bic = math.exp(-0.5 * ((frac - 0.365) / 0.095) ** 2)
    w_tri_hi = math.exp(-0.5 * ((frac - 0.245) / 0.085) ** 2)
    w_tri_sheet = math.exp(-0.5 * ((frac - 0.465) / 0.052) ** 2)
    if ca > 0.22:
        du -= 0.0022 * w_delt_ins * ((ca - 0.22) / 0.78) ** 1.2
    elif ca < -0.20:
        du -= 0.0022 * w_ant_bic * ((-ca - 0.20) / 0.80) * max(0.0, 1.0 - abs(sa))
    if sa < -0.15:
        dv -= 0.0028 * w_ant_bic * ((-sa - 0.15) / 0.85) ** 1.15
    elif sa > 0.15:
        post_w = (sa - 0.15) / 0.85
        dv += 0.0028 * w_tri_hi * post_w - 0.0028 * w_tri_sheet * (post_w**1.3)

    # 3. Trapezoidal-triangular bony elbow (`0.49..0.58`): distinct olecranon apex, para-olecranon hollows & epicondyles
    w_elb = math.exp(-0.5 * ((frac - 0.5375) / 0.042) ** 2)
    w_lat_epi = math.exp(-0.5 * ((frac - 0.520) / 0.036) ** 2)
    w_med_epi = math.exp(-0.5 * ((frac - 0.542) / 0.036) ** 2)
    if w_elb > 0.005:
        if ca > 0.28:
            du += 0.0032 * w_lat_epi * ((ca - 0.28) / 0.72) ** 1.15
        elif ca < -0.28:
            du -= 0.0038 * w_med_epi * ((-ca - 0.28) / 0.72) ** 1.15
        if sa > 0.22:
            if abs(ca) < 0.44:
                # Crisp projecting bony olecranon ridge (`鹰嘴`, preserved at 0° & 37°!)
                dv += 0.0046 * w_elb * (1.0 - abs(ca) / 0.44) ** 1.05
            else:
                # Para-olecranon flat planes between olecranon and epicondyles
                dv -= 0.0022 * w_elb * ((abs(ca) - 0.44) / 0.56)
        elif sa < -0.25:
            # Shallow cubital fossa hollow (`肘窝`)
            dv += 0.0024 * w_elb * ((-sa - 0.25) / 0.75) ** 1.2

    # 4. Asymmetric proximal forearm teardrop (`0.56..0.74`: radial-anterior brachioradialis + volar-medial flexor;
    #    posterior-ulnar border stays straight & taut from olecranon to wrist, ZERO post-elbow round belly!)
    w_brachio = math.exp(-0.5 * ((frac - 0.600) / 0.075) ** 2)
    w_flexor = math.exp(-0.5 * ((frac - 0.670) / 0.085) ** 2)
    if w_brachio > 0.005:
        br_dir = max(0.0, 0.72 * ca - 0.69 * sa)
        du += 0.0034 * w_brachio * (br_dir**1.2)
        dv -= 0.0028 * w_brachio * (br_dir**1.2)
    if w_flexor > 0.005:
        fl_dir = max(0.0, -0.82 * ca - 0.28 * sa)
        du -= 0.0030 * w_flexor * (fl_dir**1.2)
        dv -= 0.0012 * w_flexor * (fl_dir**1.2)
    if 0.56 <= frac <= 0.76 and sa > 0.35:
        # Keep posterior proximal ulnar border flat-taut instead of bulging into a round cap!
        w_uln_flat = math.sin(math.pi * (frac - 0.56) / 0.20)
        dv -= 0.0018 * w_uln_flat * ((sa - 0.35) / 0.65)

    # 5. Transition from muscular proximal pear to flat-oval bony wrist (`0.74..1.00`, zero pre-wrist ulnar scoop!)
    if 0.74 <= frac <= 1.00:
        w_blade = _sstep01(0.74, 0.96, frac)
        # Flatten dorsal/volar `du` into a true oval-rectangular tendon bed (~1.68:1 aspect) while keeping bone edges
        du *= 1.0 - 0.095 * w_blade * (0.45 + 0.55 * ca * ca)
        if abs(sa) > 0.38:
            dv += math.copysign(0.0014 * w_blade * ((abs(sa) - 0.38) / 0.62), sa)
    if frac >= 0.93:
        w_wr = (frac - 0.93) / 0.07
        if sa > 0.25 and ca > -0.10:
            # Subtle dorsal-ulnar styloid bone prominence (`尺骨茎突`)
            dv += 0.0012 * w_wr * sa * max(0.0, ca + 0.10)
            du += 0.0007 * w_wr * sa * max(0.0, ca)
    return du, dv


def shape_leg_skeletal_xy(
    z: float,
    cx: float,
    cy: float,
    ca: float,
    sa: float,
    rx_out: float,
    rx_in: float,
    ryf: float,
    ryb: float,
) -> tuple[float, float]:
    """Non-elliptical skeletal leg cross-section: patella shield, teardrop tibia crest, Achilles."""
    rx = rx_out if ca >= 0.0 else rx_in
    ry = ryf if sa < 0.0 else ryb
    dx = rx * ca
    dy = ry * sa

    w_kn = math.exp(-0.5 * ((z - 0.490) / 0.032) ** 2)
    if w_kn > 0.02:
        if sa < -0.55:
            dy += 0.0028 * w_kn * ((-sa - 0.55) / 0.45) ** 1.5
            dx *= 1.0 + 0.06 * w_kn
        elif sa > 0.35:
            if abs(ca) < 0.35:
                dy -= 0.0032 * w_kn * (1.0 - abs(ca) / 0.35)
            else:
                dy += 0.0020 * w_kn * min(1.0, (abs(ca) - 0.35) / 0.45)

    if 0.13 <= z <= 0.44:
        w_sh = math.sin(math.pi * (z - 0.13) / 0.31) ** 0.8
        if sa < -0.45:
            crest = ((-sa - 0.45) / 0.55) ** 1.6
            dy -= 0.0028 * w_sh * crest
            dx -= 0.0020 * w_sh * crest
        elif ca < -0.25 and -0.45 <= sa <= 0.15:
            dx += 0.0022 * w_sh * (-ca - 0.25)

    w_ank = math.exp(-0.5 * ((z - 0.092) / 0.026) ** 2)
    if w_ank > 0.02 and sa > 0.35 and 0.25 < abs(ca) < 0.88:
        dx *= 1.0 - 0.14 * w_ank
        dy -= 0.0024 * w_ank
    return max(0.004, cx + dx), cy + dy
