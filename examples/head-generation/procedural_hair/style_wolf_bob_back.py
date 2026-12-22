"""Shaggy upper crown puff, collarbone wolf-tail curtain, and twin ahoges for Style 5."""

from __future__ import annotations

import math
from typing import Any

from recipe_anchors import abs_pt as _abs
from recipe_anchors import sk as _sk


def build_wolf_back_and_ahoge() -> list[dict[str, Any]]:
    """Rounded shaggy upper puff + flared collarbone-length layered wolf tail + twin ahoges."""
    out: list[dict[str, Any]] = []
    tail_len = 0.278
    lower_defs = [
        ("wf_tail_l3", -117.0, 0.034, 0.0100, 0.86, -4.0, 0.118, "wolf_left", 0.0),
        ("wf_tail_l2", -136.0, 0.038, 0.0106, 0.94, +3.5, 0.116, "wolf_left", -0.020),
        ("wf_tail_l1", -160.0, 0.041, 0.0110, 1.00, -3.0, 0.114, "wolf_center", +0.018),
        ("wf_tail_c", 180.0, 0.038, 0.0110, 1.03, +2.5, 0.114, "wolf_center", 0.0),
        ("wf_tail_r1", +160.0, 0.041, 0.0110, 1.00, -3.0, 0.114, "wolf_center", -0.018),
        ("wf_tail_r2", +136.0, 0.038, 0.0106, 0.94, +3.5, 0.116, "wolf_right", +0.020),
        ("wf_tail_r3", +117.0, 0.034, 0.0100, 0.86, +4.0, 0.118, "wolf_right", 0.0),
    ]
    for sid, az, w, th, lf, sw, rtip, dyn, fsplay in lower_defs:
        az_r = math.radians(az + sw)
        z_tip = -tail_len * lf
        forks = (
            [
                {
                    "fork_id": sid + "_fork",
                    "split_u": 0.64,
                    "length_ratio": 0.90,
                    "splay_side_m": fsplay,
                    "splay_out_m": 0.010,
                    "width_ratio": 0.48,
                    "uv_band": 2,
                }
            ]
            if abs(fsplay) > 1e-4
            else []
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
                "taper_tip_power": 0.94,
                "roll_deg": 0.9 * sw,
                "samples": 24,
                "clear_ears": True,
                "clear_body": True,
                "points": [
                    _sk(az, 85.0, -0.0005, crown_root=True, push_face=False),
                    _sk(az, 62.0, 0.0028),
                    _sk(az + 0.4 * sw, 34.0, 0.0056),
                    _sk(az + 0.7 * sw, 6.0, 0.0072),
                    _sk(az + sw, -26.0, 0.0052),
                    _abs(
                        math.sin(az_r) * 0.094,
                        0.014 - math.cos(az_r) * 0.096,
                        "center",
                        0.62 * z_tip,
                        push_face=False,
                    ),
                    _abs(
                        math.sin(az_r) * rtip,
                        0.018 - math.cos(az_r) * (rtip + 0.008),
                        "center",
                        z_tip,
                        push_face=False,
                    ),
                ],
                "forks": forks,
            }
        )

    upper_defs = [
        ("wf_up_l3", -110.0, 0.024, 0.50, -5.0, 0.130, 2, "wolf_left"),
        ("wf_up_l2", -128.0, 0.027, 0.60, +4.5, 0.126, 2, "wolf_left"),
        ("wf_up_l1", -150.0, 0.028, 0.54, -4.0, 0.124, 1, "wolf_left"),
        ("wf_up_cl", -170.0, 0.027, 0.64, +3.5, 0.120, 2, "wolf_center"),
        ("wf_up_cr", +170.0, 0.028, 0.58, -3.5, 0.122, 1, "wolf_center"),
        ("wf_up_r1", +150.0, 0.027, 0.64, +4.0, 0.124, 2, "wolf_right"),
        ("wf_up_r2", +128.0, 0.026, 0.52, -4.5, 0.128, 2, "wolf_right"),
        ("wf_up_r3", +110.0, 0.024, 0.56, +5.0, 0.130, 2, "wolf_right"),
    ]
    for sid, az, w, lf, sw, rtip, band, dyn in upper_defs:
        az_r = math.radians(az + sw)
        z_tip = -tail_len * lf
        out.append(
            {
                "strand_id": sid,
                "region": "back",
                "tier": "secondary",
                "dynamic_group": dyn,
                "profile": "ridge" if band == 2 else "bevel",
                "uv_band": band,
                "width_m": w,
                "thickness_m": 0.0088,
                "taper_root": 0.28,
                "taper_tip_power": 1.00,
                "roll_deg": 1.4 * sw,
                "samples": 20,
                "clear_ears": True,
                "points": [
                    _sk(az, 85.0, 0.0032, crown_root=True, push_face=False),
                    _sk(az + 0.3 * sw, 62.0, 0.0085),
                    _sk(az + 0.6 * sw, 36.0, 0.0118),
                    _sk(az + 0.85 * sw, 8.0, 0.0135),
                    _abs(
                        math.sin(az_r) * (rtip - 0.008),
                        0.012 - math.cos(az_r) * (rtip - 0.004),
                        "center",
                        0.68 * z_tip,
                        push_face=False,
                    ),
                    _abs(
                        math.sin(az_r) * rtip,
                        0.014 - math.cos(az_r) * (rtip + 0.008),
                        "center",
                        z_tip,
                        push_face=False,
                    ),
                ],
            }
        )

    for idx, az in enumerate((-134.0, -162.0, +162.0, +134.0)):
        az_r = math.radians(az)
        out.append(
            {
                "strand_id": f"wf_inner_{idx}",
                "region": "back",
                "tier": "inner",
                "dynamic_group": "wolf_center",
                "profile": "lens",
                "uv_band": 3,
                "width_m": 0.036,
                "thickness_m": 0.0076,
                "taper_root": 0.70,
                "taper_tip_power": 0.84,
                "normal_blend": 0.78,
                "samples": 12,
                "clear_ears": False,
                "clear_body": True,
                "points": [
                    _sk(az, 14.0, -0.004, push_face=False),
                    _sk(az, -28.0, -0.003, push_face=False),
                    _abs(
                        math.sin(az_r) * 0.082,
                        0.014 - math.cos(az_r) * 0.086,
                        "center",
                        -0.17,
                        push_face=False,
                    ),
                    _abs(
                        math.sin(az_r) * 0.094,
                        0.016 - math.cos(az_r) * 0.098,
                        "center",
                        -0.24,
                        push_face=False,
                    ),
                ],
            }
        )
    for sid, s, dz1, dz2, dx2 in (
        ("wf_ahoge_1", +1.0, 0.016, 0.030, 0.056),
        ("wf_ahoge_2", -1.0, 0.012, 0.020, -0.036),
    ):
        out.append(
            {
                "strand_id": sid,
                "region": "ahoge",
                "tier": "accent",
                "dynamic_group": "ahoge",
                "profile": "lens",
                "uv_band": 2,
                "width_m": 0.0080 if s > 0 else 0.0064,
                "thickness_m": 0.0042,
                "taper_root": 0.46,
                "taper_tip_power": 0.98,
                "normal_blend": 0.45,
                "samples": 12,
                "clear_ears": False,
                "scale_width_sv": False,
                "points": [
                    _sk(-8.0, 86.0, 0.003, dz=-0.004, crown_root=True, push_face=False),
                    _sk(
                        -8.0,
                        86.0,
                        0.003,
                        dx=0.25 * dx2,
                        dy=-0.004,
                        dz=dz1,
                        crown_root=True,
                        push_face=False,
                    ),
                    _sk(
                        -8.0,
                        86.0,
                        0.003,
                        dx=0.68 * dx2,
                        dy=-0.007,
                        dz=dz2,
                        crown_root=True,
                        push_face=False,
                    ),
                    _sk(
                        -8.0,
                        86.0,
                        0.003,
                        dx=dx2,
                        dy=-0.008,
                        dz=dz2 * 0.88,
                        crown_root=True,
                        push_face=False,
                    ),
                ],
            }
        )
    return out
