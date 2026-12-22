"""Layered medium-short anime back tiers with unbroken crown-to-tip flow, ahoge & assembly."""

from __future__ import annotations

import math

import numpy as np
from layered_bangs import build_feathered_bangs, crown_root, curve_point
from layered_sides import build_side_locks_and_wings
from skull_fit import SkullFrame, skull_point
from strand_loft import StrandSpec


def _build_crown_and_back_tiers(
    skull: SkullFrame, params: dict[str, float]
) -> list[StrandSpec]:
    """Strictly radially-ordered back layers: zero mid-back intersection, unbroken crown-to-tip flow."""
    loft = params["crown_loft_m"]
    part_x = params["part_offset_m"]
    sv = params["side_volume"]
    fl = params["side_flare"]
    st = params["layer_stagger"]
    blen = params["back_length_m"]
    rd = params["ridge_depth"]
    nb = params["normal_sphere_blend"]

    strands: list[StrandSpec] = []

    # Tier A: 12 primary base back locks (az in [94..266]) forming the cohesive inner-outer base.
    # Slender crown roots (taper_root=0.34) fan smoothly without colliding at the top dome.
    for i in range(12):
        deg = 94.0 + (172.0 * i / 11.0)
        az = deg - 360.0 if deg > 180.0 else deg
        phase = i * 1.6180339
        center_w = math.cos(math.radians(abs(az) - 180.0))
        len_var = (0.011 * math.sin(phase * 2.1) + 0.006 * math.cos(phase * 3.5)) * st
        z_tip = skull.center[2] - blen * (0.91 + 0.10 * center_w) + len_var
        w_lock = (0.0295 + 0.0028 * math.sin(phase * 1.7)) * sv
        th_lock = (0.0102 + 0.0012 * math.cos(phase * 2.3)) * rd

        p0 = crown_root(skull, az, loft - 0.0005, part_x)
        p05 = curve_point(skull, az, 64.0, loft + 0.0025, part_x)
        p1 = curve_point(skull, az, 40.0, loft + 0.0050, part_x)
        p2 = curve_point(skull, az, 12.0, loft + 0.0065, part_x)
        p3 = curve_point(skull, az, -22.0, loft + 0.0055, part_x)
        az_rad = math.radians(az + 2.4 * math.sin(phase * 2.4))
        r_hem = (0.101 + 0.007 * fl * (0.5 + 0.5 * math.cos(phase * 1.9))) * sv
        p4 = np.array(
            [
                skull.center[0] + math.sin(az_rad) * r_hem,
                skull.center[1] - math.cos(az_rad) * (r_hem * 1.03),
                0.48 * p3[2] + 0.52 * z_tip,
            ]
        )
        r_tip = (0.091 + 0.011 * fl * (0.5 + 0.5 * math.sin(phase * 2.7))) * sv
        p5 = np.array(
            [
                skull.center[0] + math.sin(az_rad) * r_tip,
                skull.center[1] - math.cos(az_rad) * (r_tip * 1.01),
                z_tip,
            ]
        )
        strands.append(
            StrandSpec(
                points=np.vstack([p0, p05, p1, p2, p3, p4, p5]),
                width_m=w_lock,
                thickness_m=th_lock,
                uv_band=1,
                taper_root=0.34,
                taper_tip_power=0.92,
                roll_deg=3.0 * math.sin(phase),
                normal_blend=nb,
                samples=24,
            )
        )

    # Tier B: 10 sculpted outer layered locks staggered at half-step azimuths between Tier A.
    # STRICTLY OUTSIDE Tier A (+3..+5.5mm) at EVERY elevation from crown whorl (85 deg) to tip,
    # eliminating mid-head intersection cliffs and giving unbroken flowing crown-to-tip grooves!
    for i in range(10):
        deg = 102.0 + (156.0 * i / 9.0)
        az = deg - 360.0 if deg > 180.0 else deg
        phase = i * 2.39996 + 0.7
        center_w = math.cos(math.radians(abs(az) - 180.0))
        # Deep organic length stagger across [0.58..0.85] * blen so no horizontal tier line forms
        tier_frac = (
            0.66
            + 0.11 * center_w
            + (0.08 * math.sin(phase * 1.8) + 0.04 * math.cos(phase * 3.1)) * st
        )
        z_tip = skull.center[2] - blen * tier_frac

        sway1 = 1.6 * math.sin(phase * 1.5)
        sway2 = 3.2 * math.sin(phase * 1.5 + 0.5)
        p0 = crown_root(skull, az, loft + 0.0025, part_x)
        p05 = curve_point(skull, az + sway1 * 0.4, 64.0, loft + 0.0072, part_x)
        p1 = curve_point(skull, az + sway1, 38.0, loft + 0.0102, part_x)
        p2 = curve_point(skull, az + sway2 * 0.8, 10.0, loft + 0.0118, part_x)
        az_tip = math.radians(az + sway2)
        r_mid = (0.112 + 0.009 * fl) * sv
        p3 = np.array(
            [
                skull.center[0] + math.sin(az_tip) * r_mid,
                skull.center[1] - math.cos(az_tip) * (r_mid * 1.02),
                0.52 * p2[2] + 0.48 * z_tip,
            ]
        )
        r_tip = (0.111 + 0.014 * fl * (0.5 + 0.5 * math.cos(phase * 2.1))) * sv
        p4 = np.array(
            [
                skull.center[0] + math.sin(az_tip) * r_tip,
                skull.center[1] - math.cos(az_tip) * (r_tip * 1.03),
                z_tip,
            ]
        )
        strands.append(
            StrandSpec(
                points=np.vstack([p0, p05, p1, p2, p3, p4]),
                width_m=(0.0220 + 0.0028 * math.cos(phase * 1.9)) * sv,
                thickness_m=(0.0086 + 0.0010 * math.sin(phase * 2.3)) * rd,
                uv_band=2 if (i % 2 == 0) else 1,
                taper_root=0.30,
                taper_tip_power=0.95,
                roll_deg=4.5 * math.cos(phase),
                normal_blend=nb,
                samples=22,
            )
        )

    # Tier C: 6 velvety deep-cerulean inner nape locks tucked softly inward
    for i in range(6):
        deg = 122.0 + (116.0 * i / 5.0)
        az = deg - 360.0 if deg > 180.0 else deg
        az_rad = math.radians(az)
        z_tip = skull.center[2] - blen * 0.89 + 0.005 * math.sin(i * 1.9)
        p0 = skull_point(skull, az, 16.0, loft=loft - 0.004, part_x=part_x)
        p1 = skull_point(skull, az, -26.0, loft=loft - 0.003, part_x=part_x)
        p2 = np.array(
            [
                skull.center[0] + math.sin(az_rad) * (0.080 * sv),
                skull.center[1] - math.cos(az_rad) * (0.086 * sv),
                0.5 * p1[2] + 0.5 * z_tip,
            ]
        )
        p3 = np.array(
            [
                skull.center[0] + math.sin(az_rad) * (0.072 * sv),
                skull.center[1] - math.cos(az_rad) * (0.078 * sv),
                z_tip,
            ]
        )
        strands.append(
            StrandSpec(
                points=np.vstack([p0, p1, p2, p3]),
                width_m=0.032 * sv,
                thickness_m=0.0078 * rd,
                uv_band=3,
                taper_root=0.70,
                taper_tip_power=0.82,
                normal_blend=0.78,
                samples=14,
            )
        )
    return strands


def _build_ahoge(skull: SkullFrame, params: dict[str, float]) -> list[StrandSpec]:
    """Playful open feather-curved anime ahoge rising organically from the parted crown."""
    ahoge = params["ahoge_scale"]
    if ahoge <= 0.01:
        return []
    loft = params["crown_loft_m"]
    part_x = params["part_offset_m"]
    rd = params["ridge_depth"]
    root = skull_point(skull, -10.0, 86.0, loft=loft + 0.003, part_x=part_x)
    root[0] = part_x
    s = ahoge
    pts = np.vstack(
        [
            root + np.array([0.0, 0.0, -0.004]),
            root + np.array([+0.006 * s, -0.004 * s, +0.014 * s]),
            root + np.array([+0.022 * s, -0.008 * s, +0.024 * s]),
            root + np.array([+0.044 * s, -0.010 * s, +0.026 * s]),
            root + np.array([+0.060 * s, -0.009 * s, +0.030 * s]),
        ]
    )
    return [
        StrandSpec(
            points=pts,
            width_m=0.0088 * min(1.2, s),
            thickness_m=0.0045 * rd,
            uv_band=2,
            taper_root=0.48,
            taper_tip_power=0.95,
            normal_blend=0.45,
            samples=16,
        )
    ]


def generate_layered_strands(
    skull: SkullFrame, params: dict[str, float]
) -> list[StrandSpec]:
    """Assemble all sculptural strand groups for the layered medium-short anime style."""
    return [
        *build_feathered_bangs(skull, params),
        *build_side_locks_and_wings(skull, params),
        *_build_crown_and_back_tiers(skull, params),
        *_build_ahoge(skull, params),
    ]
