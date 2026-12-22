"""Center-parted twin-convergence crown dome, twin S-wave tails, and ahoge for Style 3."""

from __future__ import annotations

import math
from typing import Any

from recipe_anchors import abs_pt as _abs
from recipe_anchors import sk as _sk
from recipe_anchors import tie_pt as _tie


def build_twintail_crown_and_tails() -> list[dict[str, Any]]:
    """Center-parted twin-convergence dome + twin energetic high S-wave tails."""
    out: list[dict[str, Any]] = []
    half_dome = [
        ("temple", 56.0, 85.0, 74.0, 46.0, 96.0, 32.0, 0.032, 0.0084, 1),
        ("over_ear", 54.0, 85.0, 68.0, 26.0, 96.0, 14.0, 0.030, 0.0082, 0),
        ("upper", 84.0, 85.0, 96.0, 56.0, 106.0, 34.0, 0.035, 0.0088, 1),
        ("back_hi", 136.0, 85.0, 134.0, 54.0, 122.0, 32.0, 0.037, 0.0092, 1),
        ("back_mid", 173.0, 85.0, 162.0, 44.0, 134.0, 28.0, 0.044, 0.0094, 1),
        ("occip_mid", 179.0, 6.0, 160.0, 18.0, 132.0, 22.0, 0.050, 0.0090, 1),
        ("nape_in", 175.0, -60.0, 156.0, -26.0, 130.0, 6.0, 0.046, 0.0088, 1),
        ("nape_out", 128.0, -56.0, 126.0, -24.0, 122.0, 10.0, 0.038, 0.0086, 1),
    ]
    for sign, tag, tkey in ((-1.0, "l", "left"), (+1.0, "r", "right")):
        for idx, (nm, a0, e0, a1, e1, a2, e2, w, th, band) in enumerate(half_dome):
            is_nape = e0 < 0.0
            lift = 0.0012 * (idx % 3)
            out.append(
                {
                    "strand_id": f"tt_dome_{tag}_{nm}",
                    "region": "back",
                    "tier": "hero",
                    "dynamic_group": "fixed",
                    "profile": "bevel",
                    "uv_band": band,
                    "width_m": w,
                    "thickness_m": th,
                    "taper_root": 0.78 if is_nape else 0.48,
                    "taper_tip_power": 0.66,
                    "samples": 16,
                    "clear_ears": not is_nape,
                    "points": [
                        _sk(
                            sign * a0,
                            e0,
                            (0.001 if is_nape else 0.0005) + 0.4 * lift,
                            crown_root=(e0 > 80.0),
                            push_face=False,
                        ),
                        _sk(
                            sign * a1,
                            e1,
                            (0.0038 if is_nape else 0.0050) + lift,
                            clear_ears=not is_nape,
                        ),
                        _sk(
                            sign * a2,
                            e2,
                            (0.0054 if is_nape else 0.0066) + lift,
                            clear_ears=not is_nape,
                        ),
                        _tie(0.0, 0.0, 0.0, tie=tkey),
                    ],
                }
            )

        dyn_m, dyn_a = f"tail_{tkey}_main", f"tail_{tkey}_accent"
        s = sign
        tail_defs = [
            (
                f"tt_core_{tag}",
                "hero",
                dyn_m,
                "ridge",
                1,
                0.040,
                0.0150,
                s * 14.0,
                [
                    _tie(0, 0, 0, tie=tkey),
                    _tie(s * 0.056, +0.012, +0.012, tie=tkey),
                    _tie(s * 0.104, +0.014, -0.064, tie=tkey),
                    _tie(s * 0.112, -0.008, -0.185, tie=tkey),
                    _tie(s * 0.088, -0.022, -0.310, tie=tkey),
                    _tie(s * 0.116, -0.012, -0.425, tie=tkey),
                ],
                [
                    {
                        "fork_id": f"tt_core_{tag}_fork",
                        "split_u": 0.64,
                        "length_ratio": 0.90,
                        "splay_side_m": s * 0.028,
                        "splay_out_m": 0.014,
                        "width_ratio": 0.50,
                        "uv_band": 2,
                    }
                ],
            ),
            (
                f"tt_top_{tag}",
                "hero",
                dyn_m,
                "bevel",
                2,
                0.032,
                0.0115,
                s * 22.0,
                [
                    _tie(0, 0, +0.004, tie=tkey),
                    _tie(s * 0.064, +0.002, +0.030, tie=tkey),
                    _tie(s * 0.118, +0.004, -0.042, tie=tkey),
                    _tie(s * 0.128, -0.018, -0.156, tie=tkey),
                    _tie(s * 0.106, -0.030, -0.270, tie=tkey),
                    _tie(s * 0.134, -0.022, -0.365, tie=tkey),
                ],
                [
                    {
                        "fork_id": f"tt_top_{tag}_fork",
                        "split_u": 0.60,
                        "length_ratio": 0.84,
                        "splay_side_m": s * 0.026,
                        "splay_out_m": 0.014,
                        "width_ratio": 0.48,
                        "uv_band": 2,
                    }
                ],
            ),
            (
                f"tt_front_{tag}",
                "hero",
                dyn_m,
                "bevel",
                1,
                0.030,
                0.0110,
                s * 18.0,
                [
                    _tie(0, -0.004, 0, tie=tkey),
                    _tie(s * 0.056, -0.016, +0.006, tie=tkey),
                    _tie(s * 0.098, -0.038, -0.082, tie=tkey),
                    _tie(s * 0.094, -0.056, -0.205, tie=tkey),
                    _tie(s * 0.078, -0.058, -0.335, tie=tkey),
                ],
                [],
            ),
            (
                f"tt_rear_{tag}",
                "secondary",
                dyn_m,
                "bevel",
                1,
                0.033,
                0.0118,
                -s * 12.0,
                [
                    _tie(0, +0.005, 0, tie=tkey),
                    _tie(s * 0.050, +0.032, +0.004, tie=tkey),
                    _tie(s * 0.092, +0.044, -0.088, tie=tkey),
                    _tie(s * 0.096, +0.034, -0.220, tie=tkey),
                    _tie(s * 0.086, +0.024, -0.385, tie=tkey),
                ],
                [],
            ),
            (
                f"tt_inner_{tag}",
                "inner",
                dyn_m,
                "lens",
                3,
                0.032,
                0.0105,
                -s * 6.0,
                [
                    _tie(0, 0, -0.005, tie=tkey),
                    _tie(s * 0.044, +0.014, -0.022, tie=tkey),
                    _tie(s * 0.082, +0.012, -0.115, tie=tkey),
                    _tie(s * 0.084, -0.002, -0.245, tie=tkey),
                    _tie(s * 0.074, -0.008, -0.370, tie=tkey),
                ],
                [],
            ),
            (
                f"tt_wisp_{tag}",
                "accent",
                dyn_a,
                "lens",
                2,
                0.016,
                0.0066,
                s * 28.0,
                [
                    _tie(0, 0, +0.006, tie=tkey),
                    _tie(s * 0.072, -0.004, +0.036, tie=tkey),
                    _tie(s * 0.136, -0.006, -0.034, tie=tkey),
                    _tie(s * 0.156, -0.022, -0.148, tie=tkey),
                    _tie(s * 0.172, -0.018, -0.258, tie=tkey),
                ],
                [],
            ),
        ]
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
                    "taper_root": 0.34,
                    "taper_tip_power": 0.92,
                    "roll_deg": roll,
                    "samples": 24 if tier == "hero" else 18,
                    "clear_ears": False,
                    "clear_body": True,
                    "align_u_weight": 0.0,
                    "points": pts,
                    "forks": forks,
                }
            )

    for idx, az in enumerate((-122.0, -140.0, -166.0, +166.0, +140.0, +122.0)):
        az_r = math.radians(az)
        is_edge = abs(az) < 125.0
        out.append(
            {
                "strand_id": f"tt_nape_seal_{idx}",
                "region": "back",
                "tier": "inner",
                "dynamic_group": "fixed",
                "profile": "lens",
                "uv_band": 1,
                "width_m": 0.034 if not is_edge else 0.028,
                "thickness_m": 0.0052,
                "taper_root": 0.86,
                "taper_tip_power": 1.08,
                "normal_blend": 0.76,
                "samples": 10,
                "clear_ears": is_edge,
                "points": [
                    _sk(az, -28.0, -0.0005, push_face=False),
                    _sk(az, -58.0, 0.0005, clear_ears=is_edge, push_face=is_edge),
                    _abs(
                        math.sin(az_r) * (0.068 if not is_edge else 0.076),
                        0.016 - math.cos(az_r) * (0.066 if not is_edge else 0.072),
                        "chin",
                        +0.010,
                        push_face=False,
                    ),
                    _abs(
                        math.sin(az_r) * (0.064 if not is_edge else 0.070),
                        0.016 - math.cos(az_r) * (0.062 if not is_edge else 0.066),
                        "chin",
                        -0.012,
                        push_face=False,
                    ),
                ],
            }
        )

    out.append(
        {
            "strand_id": "tt_crown_ahoge",
            "region": "ahoge",
            "tier": "accent",
            "dynamic_group": "ahoge",
            "profile": "lens",
            "uv_band": 2,
            "width_m": 0.0082,
            "thickness_m": 0.0042,
            "taper_root": 0.48,
            "taper_tip_power": 0.96,
            "normal_blend": 0.45,
            "samples": 14,
            "clear_ears": False,
            "scale_width_sv": False,
            "points": [
                _sk(0.0, 86.0, 0.003, dz=-0.004, crown_root=True, push_face=False),
                _sk(
                    0.0,
                    86.0,
                    0.003,
                    dx=+0.008,
                    dy=-0.003,
                    dz=+0.016,
                    crown_root=True,
                    push_face=False,
                ),
                _sk(
                    0.0,
                    86.0,
                    0.003,
                    dx=+0.025,
                    dy=-0.005,
                    dz=+0.028,
                    crown_root=True,
                    push_face=False,
                ),
                _sk(
                    0.0,
                    86.0,
                    0.003,
                    dx=+0.044,
                    dy=-0.006,
                    dz=+0.024,
                    crown_root=True,
                    push_face=False,
                ),
            ],
        }
    )
    return out
