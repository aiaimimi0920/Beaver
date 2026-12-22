"""Open-source anime pure-quad +X half-cage: suspender-strap shoulder/clavicle + concentric breast loops.

Topology follows standard VRoid / Blender Studio / Polycount anime female character edge flow:
  - Neck (rows 0..4, 8 quads on +X half): preserves exact 64-vert snapped jaw/lower-occiput rim.
  - Shoulder-Strap / Clavicle-Trapezius Bridge (s=0..2, 5 verts front-to-back): orthogonal quads run
    laterally from neck base C[2..6] over collarbone & trapezius to acromion (ZERO polar neck fan!).
  - Torso Core (10 quads / 11 cols j=0..10 on +X half): vertical chest/back flow down from neck &
    clavicle, compact 10-vert posterior-aligned armhole with valence-4 acromion & armpit floor, and
    2-ring concentric pure-quad breast loops with a regular valence-4 (2x2) apex cap.
"""

from __future__ import annotations

import math

import numpy as np
from body_cage_loops import insert_concentric_breast_loops
from body_cage_shoulder import build_shoulder_strap_and_upper_chest
from body_skeleton import build_humanoid_skeleton, shape_thoracic_pelvic_xy


def _ring_xy_n(
    j: int,
    n_seg: int,
    rx: float,
    ryf: float,
    ryb: float,
    yc: float,
    opt: dict[str, float],
) -> tuple[float, float]:
    """Compute anatomical (+X right, -Y front, +Y back) cross-section point for column j in 0..n_seg."""
    th = (j / float(n_seg)) * math.pi
    sx, cf = math.sin(th), math.cos(th)
    x = 0.0 if j in (0, n_seg) else rx * sx
    ry = ryf if cf >= 0.0 else ryb
    flank = 1.0 + opt.get("sq", 0.02) * (sx * sx) * (cf * cf)
    y = yc - ry * cf * flank

    # Subtle SCM oblique neck contour (only on 8-seg neck rings)
    scm_j = int(opt.get("scm_j", -1))
    scm_a = opt.get("scm_a", 0.0)
    if scm_j >= 0 and scm_a > 0.0:
        dj = abs(j - scm_j)
        if dj == 0:
            x += scm_a * sx * 0.65
            y -= scm_a * cf * 0.75
        elif dj == 1 and j not in (0, n_seg):
            x += scm_a * sx * 0.30
            y -= scm_a * cf * 0.35
        elif j == 5 and scm_j <= 3:
            x -= scm_a * 0.40

    if j == n_seg:
        y -= opt.get("spine", 0.0)

    # Apply non-elliptical bone-backed cross-section planes (scapular blades, sternum, ASIS, sacrum)
    x, y = shape_thoracic_pelvic_xy(x, y, th, opt)

    glute = opt.get("glute", 0.0)
    if glute > 0.0 and cf < 0.0:
        w_gl = math.exp(-0.5 * ((th - 0.76 * math.pi) / (0.16 * math.pi)) ** 2)
        y += glute * w_gl

    return x, y


def _neck_ring_specs(
    chin_z: float, notch_z: float, p: dict[str, float]
) -> list[tuple[float, float, float, float, float, dict[str, float]]]:
    """Define rows 0..4 (lower-occiput bowl + slender oval swan neck, 8 quads on +X half)."""
    tilt_nk = math.sin(math.radians(p["neck_forward_tilt_deg"]))
    nk_w, nk_d = p["neck_half_width_m"], p["neck_half_depth_m"]
    z_r2 = chin_z - 0.009
    z_r4 = notch_z + 0.005
    z_r3 = 0.48 * z_r2 + 0.52 * z_r4
    return [
        # 0-1: Open commercial lower-occiput bowl (~32% head height; front snaps 0.00mm to Face rim)
        (chin_z + 0.066, 0.068, 0.025, 0.044, +0.002, {"sq": 0.02}),
        (chin_z + 0.032, 0.045, 0.027, 0.038, +0.003, {"sq": 0.02}),
        # 2-4: Slender side-to-side oval anime swan neck (width > depth; zero mid-neck hourglass pinch!)
        (
            z_r2,
            nk_w * 0.99,
            nk_d * 0.95,
            nk_d * 1.03,
            +0.0035 - tilt_nk * 0.007,
            {"sq": 0.03, "scm_j": 4, "scm_a": 0.0014},
        ),
        (
            z_r3,
            nk_w * 1.01,
            nk_d * 0.96,
            nk_d * 1.04,
            +0.0045 - tilt_nk * 0.003,
            {"sq": 0.03, "scm_j": 3, "scm_a": 0.0014},
        ),
        (
            z_r4,
            nk_w * 1.08,
            nk_d * 1.03,
            nk_d * 1.07,
            +0.0052,
            {"sq": 0.03, "spine": 0.001, "scm_j": 2, "scm_a": 0.0012},
        ),
    ]


def _torso_core_specs(
    chin_z: float,
    acrom_z: float,
    axilla_z: float,
    p: dict[str, float],
) -> tuple[float, list[tuple[float, float, float, float, float, dict[str, float]]]]:
    """Define 10 full-width torso rings from axilla down to hip (10 quads / 11 cols on +X half)."""
    bust_top_z = axilla_z - 0.010
    bust_z = bust_top_z - 0.040
    under_z = bust_z - 0.048
    waist_z = chin_z - 0.325
    hip_z = chin_z - 0.525
    crotch_z = hip_z - 0.096

    th_t = math.radians(p["thoracic_tilt_deg"])
    pl_t = math.radians(p["pelvic_tilt_deg"])
    ch_w, rb_w = p["chest_half_width_m"], p["ribcage_half_width_m"]
    ws_w, hp_w = p["waist_half_width_m"], p["hip_half_width_m"]
    cf_d, cb_d, wf_d = (
        p["chest_front_depth_m"],
        p["chest_back_depth_m"],
        p["waist_front_depth_m"],
    )
    pf_d, pb_d, bk_d = (
        p["pelvis_front_depth_m"],
        p["pelvis_back_depth_m"],
        p["back_curve_m"],
    )
    specs = [
        # 0: Axilla / upper thoracic ribcage + scapular blades (row_ax)
        (
            axilla_z,
            ch_w * 0.99,
            cf_d * 1.00,
            cb_d * 1.00,
            +0.005,
            {
                "sq": 0.03,
                "spine": 0.0045,
                "scap": 0.0042,
                "sternum": 0.0022,
                "zt": +th_t,
            },
        ),
        # 1-3: Bony thoracic cage (T3-T9) tapering steadily toward costal arch!
        (
            bust_top_z,
            ch_w * 0.96,
            cf_d * 1.02,
            cb_d * 0.98,
            +0.003,
            {
                "sq": 0.03,
                "spine": 0.0045,
                "scap": 0.0036,
                "sternum": 0.0024,
                "zt": +th_t * 0.75,
            },
        ),
        (
            bust_z,
            ch_w * 0.92,
            cf_d * 1.00,
            cb_d * 0.94,
            +0.002,
            {
                "sq": 0.03,
                "spine": 0.0045,
                "scap": 0.0024,
                "sternum": 0.0020,
                "zt": +th_t * 0.45,
            },
        ),
        (
            under_z,
            rb_w * 0.98,
            cf_d * 0.93,
            bk_d + 0.003,
            +0.001,
            {"sq": 0.03, "spine": 0.0045, "scap": 0.0008, "zt": +th_t * 0.20},
        ),
        # 4-5: Lower costal arch (T10-T12) -> ribless skeletal lumbar waist (L1-L5)!
        (
            waist_z + 0.048,
            rb_w * 0.90,
            wf_d * 1.02,
            bk_d - 0.001,
            +0.001,
            {"sq": 0.02, "spine": 0.0045},
        ),
        (
            waist_z,
            ws_w,
            wf_d,
            bk_d - 0.003,
            +0.001,
            {"sq": 0.02, "spine": 0.0045, "zt": -pl_t * 0.18},
        ),
        # 6-9: Bony Pelvic Girdle: Iliac Crest + ASIS + Flat Sacrum Triangle + Trochanter Plane!
        (
            waist_z - 0.064,
            ws_w * 1.26,
            pf_d * 0.93,
            bk_d + 0.011,
            +0.002,
            {
                "sq": 0.03,
                "spine": 0.005,
                "sacrum": 0.0035,
                "glute": 0.005,
                "zt": -pl_t * 0.40,
            },
        ),
        (
            hip_z + 0.066,
            hp_w * 0.93,
            pf_d * 0.99,
            pb_d * 0.90,
            +0.003,
            {
                "sq": 0.04,
                "spine": 0.005,
                "asis": 0.0032,
                "sacrum": 0.0045,
                "hip_plane": 0.0045,
                "glute": 0.011,
                "zt": -pl_t * 0.65,
            },
        ),
        (
            hip_z + 0.010,
            hp_w * 1.00,
            pf_d * 1.02,
            pb_d * 0.99,
            +0.004,
            {
                "sq": 0.04,
                "spine": 0.006,
                "asis": 0.0018,
                "hip_plane": 0.0055,
                "glute": 0.014,
                "zt": -pl_t * 0.70,
            },
        ),
        (
            hip_z - 0.044,
            hp_w * 0.99,
            pf_d * 1.03,
            pb_d * 0.98,
            +0.004,
            {"sq": 0.14, "spine": 0.005, "glute": 0.011, "zt": -pl_t * 0.35},
        ),
    ]
    return crotch_z, specs


def build_torso_half_cage(
    chin_z: float, p: dict[str, float], arm_profile: str = "v29"
) -> tuple[
    list[np.ndarray], list[tuple[int, int, int, int]], list[int], list[int], set[int]
]:
    """Build watertight +X pure-quad anime torso cage anchored to the 3D humanoid skeleton."""
    skel = build_humanoid_skeleton(chin_z, p, arm_profile=arm_profile)
    lm = skel["landmarks"]
    notch_z = float(lm["notch_z"])
    acrom_z = float(lm["acrom_z"])
    axilla_z = float(lm["axilla_z"])

    verts: list[np.ndarray] = []
    quads: list[tuple[int, int, int, int]] = []

    # 1. Neck & open lower-occiput bowl (rows 0..4, 8 quads on +X half -> 64-vert rim after SubD-2)
    nk_specs = _neck_ring_specs(chin_z, notch_z, p)
    nk_grid = np.zeros((len(nk_specs), 9), dtype=np.int32)
    for ri, (z, rx, ryf, ryb, yc, opt) in enumerate(nk_specs):
        for j in range(9):
            x, y = _ring_xy_n(j, 8, rx, ryf, ryb, yc, opt)
            z_j = z
            if ri == 4 and j >= 5:
                z_j += 0.004 * ((j - 4) / 4.0)
            elif ri == 1 and j <= 3:
                t_j = j / 3.0
                z_j = (chin_z - 0.002) * (1.0 - t_j) + (chin_z + 0.028) * t_j
                y = max(y, -0.025)
            elif ri == 0 and j <= 3:
                t_j = j / 4.0
                z_j = (chin_z + 0.008) * (1.0 - t_j) + (chin_z + 0.068) * t_j
                y = max(y, -0.024)
            nk_grid[ri, j] = len(verts)
            verts.append(np.array([x, y, z_j], dtype=np.float64))
    for ri in range(len(nk_specs) - 1):
        for ji in range(8):
            quads.append(
                (
                    int(nk_grid[ri, ji]),
                    int(nk_grid[ri + 1, ji]),
                    int(nk_grid[ri + 1, ji + 1]),
                    int(nk_grid[ri, ji + 1]),
                )
            )

    # 2. Full-width torso core from axilla down to hip (10 rows x 11 cols j=0..10 on +X half)
    crotch_z, core_specs = _torso_core_specs(chin_z, acrom_z, axilla_z, p)
    t_grid = np.zeros((len(core_specs), 11), dtype=np.int32)
    for ri, (z, rx, ryf, ryb, yc, opt) in enumerate(core_specs):
        zt = opt.get("zt", 0.0)
        for j in range(11):
            x, y = _ring_xy_n(j, 10, rx, ryf, ryb, yc, opt)
            z_j = z - (y - yc) * math.sin(zt)
            t_grid[ri, j] = len(verts)
            verts.append(np.array([x, y, z_j], dtype=np.float64))

    # 3. Connect neck row 4 <-> shoulder strap <-> upper chest/back <-> axilla row 0
    neck_r4 = [int(nk_grid[4, j]) for j in range(9)]
    row_ax = [int(t_grid[0, j]) for j in range(11)]
    arm_loop, relax_ids = build_shoulder_strap_and_upper_chest(
        verts,
        quads,
        neck_r4,
        row_ax,
        notch_z,
        acrom_z,
        axilla_z,
        p,
        arm_profile=arm_profile,
    )

    # 4. Torso core quads, leaving cols 1..3 x rows 1..3 open for concentric pure-quad breast loops!
    breast_quads = {(ri, ji) for ri in (1, 2) for ji in (1, 2)}
    for ri in range(len(core_specs) - 1):
        for ji in range(10):
            if (ri, ji) not in breast_quads:
                quads.append(
                    (
                        int(t_grid[ri, ji]),
                        int(t_grid[ri + 1, ji]),
                        int(t_grid[ri + 1, ji + 1]),
                        int(t_grid[ri, ji + 1]),
                    )
                )

    breast_loop = [
        int(t_grid[1, 1]),
        int(t_grid[2, 1]),
        int(t_grid[3, 1]),
        int(t_grid[3, 2]),
        int(t_grid[3, 3]),
        int(t_grid[2, 3]),
        int(t_grid[1, 3]),
        int(t_grid[1, 2]),
    ]
    bust_proj = max(0.018, p["bust_forward_m"] - p["chest_front_depth_m"])
    insert_concentric_breast_loops(verts, quads, breast_loop, bust_proj)

    # 5. Symmetric 8-quad V-apex inguinal crotch bridge: continuous front hip-flexor & angled V-arch
    # (eliminates anterior -12.6mm inguinal dent and boxy U-slot crotch!)
    pf_c = p["pelvis_front_depth_m"]
    pb_c = p["pelvis_back_depth_m"]
    crotch_pts = [
        [0.0, -pf_c * 1.01, crotch_z + 0.044],
        [0.0, +0.008, crotch_z - 0.004],
        [0.0, +pb_c * 0.92, crotch_z + 0.032],
        [0.016, -pf_c * 0.98, crotch_z + 0.038],
        [0.007, +0.008, crotch_z + 0.004],
        [0.014, +pb_c * 0.90, crotch_z + 0.032],
    ]
    v_pub, v_cr, v_gl, in_f, in_m, in_b = range(len(verts), len(verts) + 6)
    for cp in crotch_pts:
        verts.append(np.array(cp, dtype=np.float64))
    r_bot = [int(t_grid[-1, j]) for j in range(11)]
    # Bridge r_bot[0..2] (front pubis) and r_bot[8..10] (glute cleft) cleanly -> 7 outer + 3 inner = 10 leg verts!
    p_f1 = 0.5 * (verts[r_bot[1]] + verts[in_f]) + np.array([0.0, -0.004, -0.006])
    p_b1 = 0.5 * (verts[r_bot[9]] + verts[in_b]) + np.array([0.0, +0.004, -0.004])
    m_f = len(verts)
    verts.append(p_f1)
    m_b = len(verts)
    verts.append(p_b1)
    # Symmetric 8-quad V-apex crotch bridge: connects 11-col hip ring cleanly to 10-vert leg_loop!
    v_cf = len(verts)
    verts.append(np.array([0.0, -0.028, crotch_z + 0.012], dtype=np.float64))
    v_cb = len(verts)
    verts.append(np.array([0.0, +0.038, crotch_z + 0.012], dtype=np.float64))
    quads.extend(
        [
            (r_bot[0], v_pub, m_f, r_bot[1]),
            (r_bot[1], m_f, in_f, r_bot[2]),
            (v_pub, v_cf, in_f, m_f),
            (v_cf, v_cr, in_m, in_f),
            (v_cr, v_cb, in_b, in_m),
            (v_cb, v_gl, m_b, in_b),
            (v_gl, r_bot[10], r_bot[9], m_b),
            (m_b, r_bot[9], r_bot[8], in_b),
        ]
    )

    leg_loop = [
        r_bot[8],
        r_bot[7],
        r_bot[6],
        r_bot[5],
        r_bot[4],
        r_bot[3],
        r_bot[2],
        in_f,
        in_m,
        in_b,
    ]
    return verts, quads, arm_loop, leg_loop, relax_ids
