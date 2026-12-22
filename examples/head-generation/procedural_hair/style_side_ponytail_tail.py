"""Weighted S-wave long side ponytail tail strands and crown ahoge for Style 2 (ponytail168)."""

from __future__ import annotations

from typing import Any

from recipe_anchors import sk as _sk
from recipe_anchors import tie_pt as _tie


def build_ponytail_tail_strands() -> list[dict[str, Any]]:
    """Weighted S-wave long side ponytail arching smoothly over right shoulder (+X)."""
    tail_defs: list[tuple[Any, ...]] = [
        (
            "pt_tail_core",
            "hero",
            "tail_main",
            "ridge",
            1,
            0.042,
            0.0155,
            +12.0,
            [
                _tie(0.000, 0.000, 0.000),
                _tie(+0.052, +0.010, -0.022),
                _tie(+0.094, -0.020, -0.088),
                _tie(+0.096, -0.088, -0.178),
                _tie(+0.072, -0.146, -0.272),
                _tie(+0.092, -0.166, -0.358),
            ],
            [
                {
                    "fork_id": "pt_tail_core_fork",
                    "split_u": 0.66,
                    "length_ratio": 0.92,
                    "splay_side_m": +0.026,
                    "splay_out_m": 0.012,
                    "width_ratio": 0.52,
                    "uv_band": 2,
                }
            ],
        ),
        (
            "pt_tail_outer_top",
            "hero",
            "tail_main",
            "bevel",
            2,
            0.033,
            0.0120,
            +22.0,
            [
                _tie(0.000, 0.000, +0.004),
                _tie(+0.058, -0.002, -0.006),
                _tie(+0.104, -0.040, -0.068),
                _tie(+0.108, -0.106, -0.154),
                _tie(+0.086, -0.156, -0.242),
                _tie(+0.106, -0.172, -0.316),
            ],
            [
                {
                    "fork_id": "pt_tail_outer_fork",
                    "split_u": 0.62,
                    "length_ratio": 0.85,
                    "splay_side_m": +0.024,
                    "splay_out_m": 0.014,
                    "width_ratio": 0.48,
                    "uv_band": 2,
                }
            ],
        ),
        (
            "pt_tail_rear",
            "hero",
            "tail_main",
            "bevel",
            1,
            0.035,
            0.0125,
            -14.0,
            [
                _tie(0.000, +0.004, 0.000),
                _tie(+0.048, +0.026, -0.032),
                _tie(+0.090, +0.002, -0.106),
                _tie(+0.096, -0.064, -0.196),
                _tie(+0.080, -0.120, -0.288),
                _tie(+0.100, -0.142, -0.376),
            ],
            [
                {
                    "fork_id": "pt_tail_rear_fork",
                    "split_u": 0.68,
                    "length_ratio": 0.88,
                    "splay_side_m": -0.022,
                    "splay_out_m": 0.010,
                    "width_ratio": 0.48,
                    "uv_band": 2,
                }
            ],
        ),
        (
            "pt_tail_front_wave",
            "secondary",
            "tail_main",
            "bevel",
            2,
            0.028,
            0.0105,
            +18.0,
            [
                _tie(0.000, -0.004, 0.000),
                _tie(+0.056, -0.022, -0.026),
                _tie(+0.094, -0.066, -0.096),
                _tie(+0.084, -0.126, -0.182),
                _tie(+0.060, -0.162, -0.262),
            ],
            [],
        ),
        (
            "pt_tail_inner_shadow",
            "inner",
            "tail_main",
            "lens",
            3,
            0.034,
            0.0110,
            -8.0,
            [
                _tie(0.000, 0.000, -0.005),
                _tie(+0.044, +0.008, -0.044),
                _tie(+0.082, -0.026, -0.118),
                _tie(+0.082, -0.090, -0.206),
                _tie(+0.068, -0.136, -0.308),
            ],
            [],
        ),
        (
            "pt_tail_wisp_upper",
            "accent",
            "tail_accent",
            "lens",
            2,
            0.015,
            0.0064,
            +28.0,
            [
                _tie(0.000, 0.000, +0.006),
                _tie(+0.054, -0.006, +0.004),
                _tie(+0.102, -0.034, -0.054),
                _tie(+0.114, -0.080, -0.138),
                _tie(+0.132, -0.106, -0.206),
            ],
            [],
        ),
        (
            "pt_tail_wisp_lower",
            "accent",
            "tail_accent",
            "lens",
            2,
            0.016,
            0.0068,
            -20.0,
            [
                _tie(0.000, +0.004, -0.002),
                _tie(+0.042, +0.036, -0.046),
                _tie(+0.084, +0.024, -0.132),
                _tie(+0.098, -0.022, -0.226),
                _tie(+0.116, -0.044, -0.308),
            ],
            [],
        ),
    ]

    out: list[dict[str, Any]] = []
    for sid, tier, dyn, prof, band, w, th, roll, pts, forks in tail_defs:
        out.append(
            {
                "strand_id": sid,
                "region": "tail",
                "tier": tier,
                "dynamic_group": dyn,
                "profile": prof,
                "uv_band": band,
                "width_m": w,
                "thickness_m": th,
                "taper_root": 0.36,
                "taper_tip_power": 0.90,
                "roll_deg": roll,
                "samples": 24 if tier == "hero" else 18,
                "clear_ears": False,
                "clear_body": True,
                "align_u_weight": 0.0,
                "points": pts,
                "forks": forks,
            }
        )

    out.append(
        {
            "strand_id": "pt_crown_ahoge",
            "region": "ahoge",
            "tier": "accent",
            "dynamic_group": "ahoge",
            "profile": "lens",
            "uv_band": 2,
            "width_m": 0.0085,
            "thickness_m": 0.0044,
            "taper_root": 0.48,
            "taper_tip_power": 0.95,
            "normal_blend": 0.45,
            "samples": 14,
            "clear_ears": False,
            "scale_width_sv": False,
            "points": [
                _sk(-8.0, 86.0, 0.003, dz=-0.004, crown_root=True, push_face=False),
                _sk(
                    -8.0,
                    86.0,
                    0.003,
                    dx=+0.005,
                    dy=-0.004,
                    dz=+0.013,
                    crown_root=True,
                    push_face=False,
                ),
                _sk(
                    -8.0,
                    86.0,
                    0.003,
                    dx=+0.020,
                    dy=-0.007,
                    dz=+0.022,
                    crown_root=True,
                    push_face=False,
                ),
                _sk(
                    -8.0,
                    86.0,
                    0.003,
                    dx=+0.040,
                    dy=-0.009,
                    dz=+0.024,
                    crown_root=True,
                    push_face=False,
                ),
                _sk(
                    -8.0,
                    86.0,
                    0.003,
                    dx=+0.054,
                    dy=-0.008,
                    dz=+0.027,
                    crown_root=True,
                    push_face=False,
                ),
            ],
        }
    )
    return out
