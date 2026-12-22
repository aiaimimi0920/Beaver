"""Style 4 declarative HairRecipe builder: Classic Long Straight Hime-Cut (himecut170)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from parameters import DEFAULT_PALETTE, validate
from recipe import save_recipe
from recipe_anchors import abs_pt as _abs
from recipe_anchors import sk as _sk


def _hime_bangs_and_sidelocks() -> list[dict[str, Any]]:
    """Level feathered Hime bangs + signature cheek-length blunt-tapered princess sidelocks."""
    # 7 full level bangs across the forehead with delicate feathered brow-glint splits
    bang_defs = [
        ("hm_bang_l3", -44.0, -49.0, -50.0, 0.036, 0.021, 0.0072, +8.0, "bang_left"),
        ("hm_bang_l2", -30.0, -34.0, -35.0, 0.028, 0.020, 0.0070, +5.0, "bang_left"),
        ("hm_bang_l1", -16.0, -18.0, -18.5, 0.027, 0.019, 0.0068, +2.0, "bang_center"),
        ("hm_bang_c", -1.0, 0.0, +0.5, 0.031, 0.020, 0.0070, 0.0, "bang_center"),
        ("hm_bang_r1", +15.0, +17.5, +18.5, 0.027, 0.019, 0.0068, -2.0, "bang_center"),
        ("hm_bang_r2", +29.0, +33.5, +35.0, 0.028, 0.020, 0.0070, -5.0, "bang_right"),
        ("hm_bang_r3", +43.0, +48.5, +50.0, 0.036, 0.021, 0.0072, -8.0, "bang_right"),
    ]
    out: list[dict[str, Any]] = []
    for sid, az0, azm, az1, drop, w, th, roll, dyn in bang_defs:
        pad = 0.0115
        out.append(
            {
                "strand_id": sid,
                "region": "bangs",
                "tier": "hero",
                "dynamic_group": dyn,
                "profile": "bevel",
                "uv_band": 0,
                "width_m": w,
                "thickness_m": th,
                "taper_root": 0.56,
                "taper_tip_power": 0.62,
                "roll_deg": roll,
                "samples": 18,
                "clear_ears": False,
                "scale_width_sv": False,
                "points": [
                    _sk(az0, 85.0, 0.0005, crown_root=True, push_face=False),
                    _sk(
                        az0 * 0.6 + azm * 0.4,
                        58.0,
                        0.0035,
                        dy=-pad * 0.25,
                        clear_ears=False,
                    ),
                    _sk(
                        azm,
                        26.0,
                        0.0040,
                        dy=-pad * 0.78,
                        clear_ears=False,
                        clearance=0.0065,
                    ),
                    _sk(
                        az1,
                        4.0,
                        0.0032,
                        dy=-pad,
                        dz=-(0.32 * drop),
                        clear_ears=False,
                        clearance=0.0075,
                    ),
                    _abs(
                        0.096 * (az1 / 56.0),
                        -pad - 0.005,
                        "brow",
                        -drop,
                        y_ref="forehead",
                        clear_ears=False,
                        clearance=0.0085,
                        scale_sv=False,
                    ),
                ],
            }
        )

    # Signature cheek-level square-cut Hime sidelocks + graceful front-shoulder drape on both sides
    for sign, tag, reg, dyn in (
        (-1.0, "l", "left_side", "side_left"),
        (+1.0, "r", "right_side", "side_right"),
    ):
        out.append(
            {
                "strand_id": f"hm_side_{tag}_front",
                "region": reg,
                "tier": "hero",
                "dynamic_group": dyn,
                "profile": "bevel",
                "uv_band": 0,
                "width_m": 0.0255,
                "thickness_m": 0.0082,
                "taper_root": 0.56,
                "taper_tip_power": 0.44,
                "roll_deg": -sign * 10.0,
                "samples": 20,
                "clear_ears": False,
                "min_clearance": 0.0090,
                "points": [
                    _sk(sign * 56.0, 85.0, 0.0010, crown_root=True, push_face=False),
                    _sk(sign * 60.0, 48.0, 0.0052, dy=-0.005, clear_ears=False),
                    _sk(
                        sign * 64.0,
                        12.0,
                        0.0065,
                        dy=-0.010,
                        clear_ears=False,
                        clearance=0.0085,
                    ),
                    _abs(
                        sign * 0.092,
                        -0.056,
                        "eye",
                        -0.052,
                        clear_ears=False,
                        clearance=0.0090,
                    ),
                    _abs(
                        sign * 0.084,
                        -0.048,
                        "chin",
                        -0.014,
                        clear_ears=False,
                        clearance=0.0090,
                    ),
                ],
            }
        )
        out.append(
            {
                "strand_id": f"hm_side_{tag}_outer",
                "region": reg,
                "tier": "hero",
                "dynamic_group": dyn,
                "profile": "bevel",
                "uv_band": 1,
                "width_m": 0.0245,
                "thickness_m": 0.0082,
                "taper_root": 0.54,
                "taper_tip_power": 0.46,
                "roll_deg": -sign * 6.0,
                "samples": 20,
                "clear_ears": True,
                "points": [
                    _sk(sign * 72.0, 85.0, 0.0018, crown_root=True, push_face=False),
                    _sk(sign * 76.0, 48.0, 0.0064, scale_sv=True),
                    _sk(sign * 80.0, 12.0, 0.0082, scale_sv=True, clearance=0.0075),
                    _abs(sign * 0.108, -0.024, "eye", -0.054, clearance=0.0075),
                    _abs(sign * 0.104, -0.022, "chin", -0.022, push_face=False),
                ],
            }
        )
        # Sleek long front-shoulder waterfall drape (independent chain avoiding neck averaging!)
        out.append(
            {
                "strand_id": f"hm_drape_{tag}",
                "region": reg,
                "tier": "secondary",
                "dynamic_group": f"drape_{'left' if sign < 0 else 'right'}",
                "profile": "ridge",
                "uv_band": 2,
                "width_m": 0.0270,
                "thickness_m": 0.0088,
                "taper_root": 0.40,
                "taper_tip_power": 0.88,
                "roll_deg": -sign * 8.0,
                "samples": 24,
                "clear_ears": True,
                "clear_body": True,
                "points": [
                    _sk(sign * 88.0, 85.0, 0.0022, crown_root=True, push_face=False),
                    _sk(sign * 92.0, 48.0, 0.0072, scale_sv=True),
                    _sk(sign * 96.0, 12.0, 0.0092, scale_sv=True),
                    _abs(sign * 0.126, -0.016, "chin", +0.012, push_face=False),
                    _abs(sign * 0.148, -0.072, "chin", -0.095, push_face=False),
                    _abs(sign * 0.138, -0.106, "chin", -0.220, push_face=False),
                    _abs(sign * 0.128, -0.118, "chin", -0.320, push_face=False),
                ],
            }
        )
    return out


def _hime_long_back_waterfall() -> list[dict[str, Any]]:
    """Silky waist-length 2-tier straight Hime back waterfall curtain + panoramic angel ring."""
    out: list[dict[str, Any]] = []
    # 9 wide overlapping hero straight waterfall panels clearing shoulders & back cleanly
    hero_defs = [
        ("hm_back_l4", -104.0, 0.036, 0.0102, 0.90, 0.124, "long_back_left", 0.0),
        ("hm_back_l3", -122.0, 0.039, 0.0108, 0.95, 0.128, "long_back_left", -0.016),
        ("hm_back_l2", -142.0, 0.042, 0.0112, 0.98, 0.130, "long_back_left", 0.0),
        ("hm_back_l1", -162.0, 0.044, 0.0114, 1.00, 0.132, "long_back_center", +0.016),
        ("hm_back_c", 180.0, 0.042, 0.0114, 1.02, 0.132, "long_back_center", 0.0),
        ("hm_back_r1", +162.0, 0.044, 0.0114, 1.00, 0.132, "long_back_center", -0.016),
        ("hm_back_r2", +142.0, 0.042, 0.0112, 0.98, 0.130, "long_back_right", 0.0),
        ("hm_back_r3", +122.0, 0.039, 0.0108, 0.95, 0.128, "long_back_right", +0.016),
        ("hm_back_r4", +104.0, 0.036, 0.0102, 0.90, 0.124, "long_back_right", 0.0),
    ]
    full_len = 0.430
    for sid, az, w, th, lf, r_bot, dyn, fsplay in hero_defs:
        az_r = math.radians(az)
        z_tip = -full_len * lf
        forks = (
            [
                {
                    "fork_id": sid + "_fork",
                    "split_u": 0.72,
                    "length_ratio": 0.92,
                    "splay_side_m": fsplay,
                    "splay_out_m": 0.008,
                    "width_ratio": 0.48,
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
                "taper_root": 0.38,
                "taper_tip_power": 0.86,
                "samples": 24,
                "clear_ears": True,
                "clear_body": True,
                "points": [
                    _sk(az, 85.0, -0.0004, crown_root=True, push_face=False),
                    _sk(az, 60.0, 0.0024),
                    _sk(az, 30.0, 0.0052),
                    _sk(az, 0.0, 0.0068),
                    _abs(
                        math.sin(az_r) * 0.112,
                        0.040 - math.cos(az_r) * 0.118,
                        "center",
                        -0.15,
                        push_face=False,
                    ),
                    _abs(
                        math.sin(az_r) * (r_bot - 0.004),
                        0.048 - math.cos(az_r) * (r_bot + 0.010),
                        "center",
                        0.66 * z_tip,
                        push_face=False,
                    ),
                    _abs(
                        math.sin(az_r) * r_bot,
                        0.050 - math.cos(az_r) * (r_bot + 0.014),
                        "center",
                        z_tip,
                        push_face=False,
                    ),
                ],
                "forks": forks,
            }
        )

    # 6 strictly-outside gloss overlay ribbons catching continuous panoramic angel-ring sheen
    sec_defs = [
        ("hm_sec_l3", -114.0, 0.028, 0.72, "long_back_left"),
        ("hm_sec_l2", -136.0, 0.030, 0.82, "long_back_left"),
        ("hm_sec_l1", -164.0, 0.031, 0.78, "long_back_center"),
        ("hm_sec_r1", +164.0, 0.031, 0.80, "long_back_center"),
        ("hm_sec_r2", +136.0, 0.030, 0.84, "long_back_right"),
        ("hm_sec_r3", +114.0, 0.028, 0.74, "long_back_right"),
    ]
    for sid, az, w, lf, dyn in sec_defs:
        az_r = math.radians(az)
        z_tip = -full_len * lf
        out.append(
            {
                "strand_id": sid,
                "region": "back",
                "tier": "secondary",
                "dynamic_group": dyn,
                "profile": "ridge",
                "uv_band": 2,
                "width_m": w,
                "thickness_m": 0.0086,
                "taper_root": 0.30,
                "taper_tip_power": 0.94,
                "samples": 20,
                "clear_ears": True,
                "clear_body": True,
                "points": [
                    _sk(az, 85.0, 0.0028, crown_root=True, push_face=False),
                    _sk(az, 60.0, 0.0074),
                    _sk(az, 30.0, 0.0104),
                    _sk(az, 0.0, 0.0120),
                    _abs(
                        math.sin(az_r) * 0.126,
                        0.046 - math.cos(az_r) * 0.130,
                        "center",
                        0.56 * z_tip,
                        push_face=False,
                    ),
                    _abs(
                        math.sin(az_r) * 0.140,
                        0.052 - math.cos(az_r) * 0.144,
                        "center",
                        z_tip,
                        push_face=False,
                    ),
                ],
            }
        )

    # 4 deep-cerulean inner nape shadow locks
    for idx, az in enumerate((-132.0, -162.0, +162.0, +132.0)):
        az_r = math.radians(az)
        out.append(
            {
                "strand_id": f"hm_inner_{idx}",
                "region": "back",
                "tier": "inner",
                "dynamic_group": "long_back_center",
                "profile": "lens",
                "uv_band": 3,
                "width_m": 0.038,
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
                        math.sin(az_r) * 0.098,
                        0.036 - math.cos(az_r) * 0.104,
                        "center",
                        -0.18,
                        push_face=False,
                    ),
                    _abs(
                        math.sin(az_r) * 0.112,
                        0.044 - math.cos(az_r) * 0.116,
                        "center",
                        -0.29,
                        push_face=False,
                    ),
                ],
            }
        )
    return out


def make_long_hime_straight_recipe() -> dict[str, Any]:
    """Build Style 4 declarative HairRecipe: Classic Long Straight Hime-Cut (himecut170)."""
    return {
        "schema": 1,
        "style_id": "long_hime_straight_170",
        "description": "优雅长直姬发式（齐眉微透刘海 + 颊侧切齐公主切 + 垂顺长直发瀑与宽幅连续天使环）",
        "params": validate(
            {
                "crown_loft_m": 0.0165,
                "part_offset_m": 0.0,
                "group_highlight_align": 0.80,
            }
        ),
        "palette": {k: list(v) for k, v in DEFAULT_PALETTE.items()},
        "strands": [*_hime_bangs_and_sidelocks(), *_hime_long_back_waterfall()],
        "overrides": {},
    }


def write_default_recipe(out_path: Path | None = None) -> Path:
    target = out_path or (
        Path(__file__).resolve().parent / "recipes/long_hime_straight.json"
    )
    return save_recipe(make_long_hime_straight_recipe(), target)


if __name__ == "__main__":
    print("WROTE_RECIPE:", write_default_recipe())
