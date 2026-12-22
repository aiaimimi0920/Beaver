"""Back hero/secondary/nape locks and crown ahoge for Style 1 (hair167)."""

from __future__ import annotations

import math
from typing import Any

from recipe_anchors import abs_pt as _abs
from recipe_anchors import sk as _sk


def build_short_asym_back_strands() -> list[dict[str, Any]]:
    """Non-uniform 7:2:1 hero back volumes + strictly-outside layered locks + Y-split tips."""
    out: list[dict[str, Any]] = []
    # Tapered V/rounded-bob hem (center-back gently longer, sides curve cleanly toward jaw!)
    hero_specs = [
        ("back_hero_l3", -114.0, 0.033, 0.0100, 0.82, -2.5, 0.094, "back_left", 0.0),
        ("back_hero_l2", -134.0, 0.038, 0.0108, 0.91, +3.0, 0.090, "back_left", -0.018),
        (
            "back_hero_l1",
            -160.0,
            0.042,
            0.0114,
            1.00,
            -2.0,
            0.087,
            "back_center",
            +0.016,
        ),
        ("back_hero_c", 180.0, 0.036, 0.0110, 1.04, +2.5, 0.086, "back_center", 0.0),
        (
            "back_hero_r1",
            +158.0,
            0.043,
            0.0114,
            1.01,
            -3.0,
            0.088,
            "back_center",
            -0.017,
        ),
        (
            "back_hero_r2",
            +132.0,
            0.037,
            0.0106,
            0.90,
            +2.0,
            0.091,
            "back_right",
            +0.018,
        ),
        ("back_hero_r3", +114.0, 0.034, 0.0100, 0.81, +3.0, 0.095, "back_right", 0.0),
    ]
    blen = 0.188
    for sid, az, w, th, lf, sw, rtip, dyn, fsplay in hero_specs:
        az_r = math.radians(az + sw)
        z_tip = -blen * lf
        forks = []
        if abs(fsplay) > 1e-4:
            forks.append(
                {
                    "fork_id": sid + "_fork",
                    "split_u": 0.62,
                    "length_ratio": 0.90,
                    "splay_side_m": fsplay,
                    "splay_out_m": 0.007,
                    "width_ratio": 0.50,
                }
            )
        out.append(
            {
                "strand_id": sid,
                "region": "back",
                "tier": "hero",
                "dynamic_group": dyn,
                "profile": "bevel",
                "uv_band": 1,
                "width_m": w,
                "thickness_m": th,
                "taper_root": 0.36,
                "taper_tip_power": 0.92,
                "roll_deg": 0.8 * sw,
                "samples": 22,
                "points": [
                    _sk(az, 85.0, -0.0005, crown_root=True, push_face=False),
                    _sk(az, 64.0, 0.0025),
                    _sk(az + 0.4 * sw, 38.0, 0.0052),
                    _sk(az + 0.7 * sw, 10.0, 0.0068),
                    _sk(az + sw, -22.0, 0.0058),
                    _abs(
                        math.sin(az_r) * (rtip + 0.009),
                        0.008 - math.cos(az_r) * (rtip + 0.011),
                        "center",
                        0.68 * z_tip,
                        push_face=False,
                    ),
                    _abs(
                        math.sin(az_r) * rtip,
                        0.008 - math.cos(az_r) * (rtip + 0.002),
                        "center",
                        z_tip,
                        push_face=False,
                    ),
                ],
                "forks": forks,
            }
        )

    sec_specs = [
        ("back_sec_l2", -122.0, 0.025, 0.0088, 0.64, -3.5, 0.114, 2, "back_left"),
        ("back_sec_l1", -148.0, 0.029, 0.0094, 0.78, +4.0, 0.112, 1, "back_left"),
        ("back_sec_cl", -172.0, 0.026, 0.0090, 0.60, -2.5, 0.114, 2, "back_center"),
        ("back_sec_cr", +169.0, 0.030, 0.0095, 0.82, +3.5, 0.111, 1, "back_center"),
        ("back_sec_r1", +145.0, 0.025, 0.0088, 0.58, -4.0, 0.116, 2, "back_right"),
        ("back_sec_r2", +120.0, 0.028, 0.0090, 0.74, +4.5, 0.115, 2, "back_right"),
    ]
    for sid, az, w, th, lf, sw, rtip, band, dyn in sec_specs:
        az_r = math.radians(az + sw)
        z_tip = -blen * lf
        out.append(
            {
                "strand_id": sid,
                "region": "back",
                "tier": "secondary",
                "dynamic_group": dyn,
                "profile": "ridge" if band == 2 else "bevel",
                "uv_band": band,
                "width_m": w,
                "thickness_m": th,
                "taper_root": 0.30,
                "taper_tip_power": 0.96,
                "roll_deg": 1.2 * sw,
                "samples": 20,
                "points": [
                    _sk(az, 85.0, 0.0028, crown_root=True, push_face=False),
                    _sk(az + 0.3 * sw, 64.0, 0.0075),
                    _sk(az + 0.6 * sw, 38.0, 0.0105),
                    _sk(az + 0.85 * sw, 10.0, 0.0122),
                    _abs(
                        math.sin(az_r) * (rtip - 0.004),
                        0.008 - math.cos(az_r) * (rtip - 0.002),
                        "center",
                        0.66 * z_tip,
                        push_face=False,
                    ),
                    _abs(
                        math.sin(az_r) * rtip,
                        0.008 - math.cos(az_r) * (rtip + 0.003),
                        "center",
                        z_tip,
                        push_face=False,
                    ),
                ],
            }
        )

    for i, az in enumerate((-134.0, -164.0, +164.0, +134.0)):
        az_r = math.radians(az)
        z_tip = -blen * 0.81
        out.append(
            {
                "strand_id": f"back_nape_{i}",
                "region": "back",
                "tier": "inner",
                "dynamic_group": "fixed",
                "profile": "lens",
                "uv_band": 3,
                "width_m": 0.036,
                "thickness_m": 0.0076,
                "taper_root": 0.68,
                "taper_tip_power": 0.82,
                "normal_blend": 0.78,
                "samples": 12,
                "clear_ears": False,
                "points": [
                    _sk(az, 16.0, -0.004, push_face=False),
                    _sk(az, -26.0, -0.003, push_face=False),
                    _abs(
                        math.sin(az_r) * 0.078,
                        0.008 - math.cos(az_r) * 0.084,
                        "center",
                        0.72 * z_tip,
                        push_face=False,
                    ),
                    _abs(
                        math.sin(az_r) * 0.072,
                        0.008 - math.cos(az_r) * 0.078,
                        "center",
                        z_tip,
                        push_face=False,
                    ),
                ],
            }
        )

    out.append(
        {
            "strand_id": "crown_ahoge",
            "region": "ahoge",
            "tier": "accent",
            "dynamic_group": "ahoge",
            "profile": "lens",
            "uv_band": 2,
            "width_m": 0.0088,
            "thickness_m": 0.0045,
            "taper_root": 0.48,
            "taper_tip_power": 0.95,
            "normal_blend": 0.45,
            "samples": 14,
            "clear_ears": False,
            "scale_width_sv": False,
            "points": [
                _sk(-10.0, 86.0, 0.003, dz=-0.004, crown_root=True, push_face=False),
                _sk(
                    -10.0,
                    86.0,
                    0.003,
                    dx=+0.006,
                    dy=-0.004,
                    dz=+0.013,
                    crown_root=True,
                    push_face=False,
                ),
                _sk(
                    -10.0,
                    86.0,
                    0.003,
                    dx=+0.022,
                    dy=-0.008,
                    dz=+0.023,
                    crown_root=True,
                    push_face=False,
                ),
                _sk(
                    -10.0,
                    86.0,
                    0.003,
                    dx=+0.043,
                    dy=-0.010,
                    dz=+0.025,
                    crown_root=True,
                    push_face=False,
                ),
                _sk(
                    -10.0,
                    86.0,
                    0.003,
                    dx=+0.058,
                    dy=-0.009,
                    dz=+0.028,
                    crown_root=True,
                    push_face=False,
                ),
            ],
        }
    )
    out.append(
        {
            "strand_id": "crown_ahoge_sub",
            "region": "ahoge",
            "tier": "accent",
            "dynamic_group": "ahoge",
            "profile": "lens",
            "uv_band": 2,
            "width_m": 0.0062,
            "thickness_m": 0.0036,
            "taper_root": 0.45,
            "taper_tip_power": 1.0,
            "normal_blend": 0.45,
            "samples": 12,
            "clear_ears": False,
            "scale_width_sv": False,
            "points": [
                _sk(-12.0, 86.0, 0.002, dz=-0.004, crown_root=True, push_face=False),
                _sk(
                    -12.0,
                    86.0,
                    0.002,
                    dx=-0.006,
                    dy=-0.002,
                    dz=+0.011,
                    crown_root=True,
                    push_face=False,
                ),
                _sk(
                    -12.0,
                    86.0,
                    0.002,
                    dx=-0.019,
                    dy=-0.004,
                    dz=+0.017,
                    crown_root=True,
                    push_face=False,
                ),
                _sk(
                    -12.0,
                    86.0,
                    0.002,
                    dx=-0.032,
                    dy=-0.004,
                    dz=+0.015,
                    crown_root=True,
                    push_face=False,
                ),
            ],
        }
    )
    return out
