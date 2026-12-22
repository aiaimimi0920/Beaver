"""Style 5 declarative HairRecipe builder: Fluffy Layered Wolf-Cut Medium (wolfbob171)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from parameters import DEFAULT_PALETTE, validate
from recipe import save_recipe
from recipe_anchors import abs_pt as _abs
from recipe_anchors import sk as _sk
from style_wolf_bob_back import build_wolf_back_and_ahoge


def _wolf_bangs_and_wings() -> list[dict[str, Any]]:
    """Expressive criss-cross airy bangs + multi-tier outward-flicked shaggy feather wings."""
    bang_defs = [
        (
            "wf_bang_l2",
            -46.0,
            -52.0,
            -54.0,
            0.056,
            0.023,
            0.0074,
            0.0110,
            +15.0,
            +0.006,
            "bang_left",
        ),
        (
            "wf_bang_l1",
            -28.0,
            -33.0,
            -35.0,
            0.032,
            0.021,
            0.0070,
            0.0115,
            +10.0,
            +0.007,
            "bang_left",
        ),
        (
            "wf_bang_cl",
            -13.0,
            -16.0,
            -17.0,
            0.020,
            0.018,
            0.0068,
            0.0115,
            +5.0,
            +0.005,
            "bang_center",
        ),
        (
            "wf_bang_cr",
            +7.0,
            +13.0,
            +17.0,
            0.022,
            0.020,
            0.0070,
            0.0118,
            -8.0,
            +0.004,
            "bang_right",
        ),
        (
            "wf_bang_r1",
            +24.0,
            +33.0,
            +38.0,
            0.038,
            0.022,
            0.0072,
            0.0115,
            -12.0,
            -0.003,
            "bang_right",
        ),
        (
            "wf_bang_r2",
            +40.0,
            +48.0,
            +52.0,
            0.054,
            0.024,
            0.0076,
            0.0112,
            -16.0,
            -0.005,
            "bang_right",
        ),
    ]
    out: list[dict[str, Any]] = []
    for sid, az0, azm, az1, drop, w, th, pad, roll, tdx, dyn in bang_defs:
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
                "taper_root": 0.44,
                "taper_tip_power": 1.08,
                "roll_deg": roll,
                "samples": 18,
                "clear_ears": False,
                "scale_width_sv": False,
                "points": [
                    _sk(az0, 85.0, 0.001, crown_root=True, push_face=False),
                    _sk(
                        az0 * 0.6 + azm * 0.4,
                        58.0,
                        0.0042,
                        dy=-pad * 0.25,
                        clear_ears=False,
                    ),
                    _sk(
                        azm,
                        26.0,
                        0.0050,
                        dy=-pad * 0.78,
                        clear_ears=False,
                        clearance=0.0065,
                    ),
                    _sk(
                        az1,
                        4.0,
                        0.0038,
                        dy=-pad,
                        dz=-(0.34 * drop),
                        clear_ears=False,
                        clearance=0.0075,
                    ),
                    _abs(
                        0.098 * (az1 / 56.0) + tdx,
                        -pad - 0.006,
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

    # Signature bold diagonal nose-bridge crossing hero lock + sweeping upper crescent lock
    out.append(
        {
            "strand_id": "wf_diag_hero",
            "region": "bangs",
            "tier": "hero",
            "dynamic_group": "bang_center",
            "profile": "ridge",
            "uv_band": 0,
            "width_m": 0.0155,
            "thickness_m": 0.0068,
            "taper_root": 0.44,
            "taper_tip_power": 1.06,
            "roll_deg": -12.0,
            "samples": 18,
            "clear_ears": False,
            "scale_width_sv": False,
            "points": [
                _sk(-14.0, 85.0, 0.0030, crown_root=True, push_face=False),
                _sk(-12.0, 54.0, 0.0068, dy=-0.006, clear_ears=False),
                _sk(-5.0, 22.0, 0.0082, dy=-0.014, clear_ears=False, clearance=0.0080),
                _abs(
                    +0.008,
                    -0.018,
                    "brow",
                    -0.022,
                    y_ref="forehead",
                    clear_ears=False,
                    clearance=0.0088,
                    scale_sv=False,
                ),
                _abs(
                    +0.022,
                    -0.020,
                    "brow",
                    -0.058,
                    y_ref="forehead",
                    clear_ears=False,
                    clearance=0.0092,
                    scale_sv=False,
                ),
            ],
        }
    )
    out.append(
        {
            "strand_id": "wf_upper_crescent",
            "region": "bangs",
            "tier": "accent",
            "dynamic_group": "bang_right",
            "profile": "lens",
            "uv_band": 2,
            "width_m": 0.0135,
            "thickness_m": 0.0056,
            "taper_root": 0.46,
            "taper_tip_power": 1.04,
            "roll_deg": -18.0,
            "samples": 16,
            "clear_ears": False,
            "scale_width_sv": False,
            "points": [
                _sk(-2.0, 85.0, 0.0042, crown_root=True, push_face=False),
                _sk(+18.0, 62.0, 0.0088, dy=-0.008, clear_ears=False),
                _sk(+42.0, 38.0, 0.0115, dy=-0.011, clear_ears=False),
                _sk(+64.0, 22.0, 0.0140, dx=+0.014, dy=-0.006, clear_ears=False),
                _sk(+76.0, 14.0, 0.0160, dx=+0.028, dy=+0.002, clear_ears=False),
            ],
        }
    )

    # Multi-tier expressive outward-flicked shaggy feather wings on BOTH sides!
    for sign, tag, reg, dyn in (
        (-1.0, "l", "left_side", "side_left"),
        (+1.0, "r", "right_side", "side_right"),
    ):
        s = sign
        # 1. Cheek-framing inward C-curl with outward cheek wisp fork
        out.append(
            {
                "strand_id": f"wf_ccurl_{tag}",
                "region": reg,
                "tier": "hero",
                "dynamic_group": dyn,
                "profile": "bevel",
                "uv_band": 0,
                "width_m": 0.0235,
                "thickness_m": 0.0082,
                "taper_root": 0.44,
                "taper_tip_power": 1.02,
                "roll_deg": -s * 14.0,
                "samples": 20,
                "clear_ears": False,
                "min_clearance": 0.0090,
                "points": [
                    _sk(s * 56.0, 85.0, 0.0012, crown_root=True, push_face=False),
                    _sk(
                        s * 60.0,
                        48.0,
                        0.0058,
                        dx=s * 0.003,
                        scale_sv=True,
                        clear_ears=False,
                    ),
                    _sk(
                        s * 65.0,
                        12.0,
                        0.0072,
                        dx=s * 0.005,
                        dy=-0.011,
                        scale_sv=True,
                        clear_ears=False,
                        clearance=0.0085,
                    ),
                    _abs(
                        s * 0.092,
                        -0.056,
                        "eye",
                        -0.054,
                        clear_ears=False,
                        clearance=0.0090,
                    ),
                    _abs(
                        s * 0.068,
                        -0.048,
                        "chin",
                        -0.014,
                        clear_ears=False,
                        clearance=0.0092,
                    ),
                ],
                "forks": [
                    {
                        "fork_id": f"wf_ccurl_{tag}_flick",
                        "split_u": 0.54,
                        "length_ratio": 0.82,
                        "splay_side_m": s * 0.026,
                        "splay_out_m": 0.006,
                        "width_ratio": 0.46,
                        "uv_band": 2,
                    }
                ],
            }
        )
        # 2. Iconic wide outward-sweeping upper feather wing (ear/eye level!)
        out.append(
            {
                "strand_id": f"wf_wing_hi_{tag}",
                "region": reg,
                "tier": "hero",
                "dynamic_group": dyn,
                "profile": "ridge",
                "uv_band": 2,
                "width_m": 0.0260,
                "thickness_m": 0.0088,
                "taper_root": 0.38,
                "taper_tip_power": 0.86,
                "roll_deg": s * 16.0,
                "samples": 20,
                "clear_ears": True,
                "points": [
                    _sk(s * 72.0, 85.0, 0.0028, crown_root=True, push_face=False),
                    _sk(s * 78.0, 50.0, 0.0085, dx=s * 0.005, scale_sv=True),
                    _sk(
                        s * 84.0,
                        14.0,
                        0.0120,
                        dx=s * 0.010,
                        scale_sv=True,
                        clearance=0.007,
                    ),
                    _abs(s * 0.130, -0.010, "eye", -0.034, clearance=0.006),
                    _abs(
                        s * 0.156,
                        -0.006,
                        "eye",
                        -0.042,
                        push_face=False,
                        flare_x=s * 0.024,
                    ),
                ],
                "forks": [
                    {
                        "fork_id": f"wf_wing_hi_{tag}_fork",
                        "split_u": 0.56,
                        "length_ratio": 0.84,
                        "splay_side_m": s * 0.022,
                        "splay_out_m": 0.012,
                        "drop_z_m": +0.022,
                        "width_ratio": 0.48,
                        "uv_band": 2,
                    }
                ],
            }
        )
        # 3. Lower jaw-level staggered outward wolf wing
        out.append(
            {
                "strand_id": f"wf_wing_lo_{tag}",
                "region": reg,
                "tier": "secondary",
                "dynamic_group": dyn,
                "profile": "bevel",
                "uv_band": 1,
                "width_m": 0.0255,
                "thickness_m": 0.0086,
                "taper_root": 0.36,
                "taper_tip_power": 0.96,
                "roll_deg": s * 10.0,
                "samples": 20,
                "clear_ears": True,
                "points": [
                    _sk(s * 90.0, 85.0, 0.0020, crown_root=True, push_face=False),
                    _sk(s * 94.0, 48.0, 0.0074, dx=s * 0.004, scale_sv=True),
                    _sk(s * 98.0, 10.0, 0.0100, dx=s * 0.006, scale_sv=True),
                    _abs(s * 0.122, +0.018, "chin", +0.014, push_face=False),
                    _abs(
                        s * 0.146,
                        +0.014,
                        "chin",
                        -0.026,
                        push_face=False,
                        flare_x=s * 0.018,
                    ),
                ],
            }
        )
        # 4. Flowing collarbone wolf-tail front-neck tendril (frames collarbone in Front 0°!)
        out.append(
            {
                "strand_id": f"wf_collar_{tag}",
                "region": reg,
                "tier": "hero",
                "dynamic_group": f"drape_{'left' if s < 0 else 'right'}",
                "profile": "bevel",
                "uv_band": 1,
                "width_m": 0.0250,
                "thickness_m": 0.0084,
                "taper_root": 0.44,
                "taper_tip_power": 0.92,
                "roll_deg": -s * 12.0,
                "samples": 22,
                "clear_ears": True,
                "clear_body": True,
                "points": [
                    _sk(s * 104.0, 85.0, -0.0010, crown_root=True, push_face=False),
                    _sk(s * 106.0, 36.0, 0.0030, clear_ears=True),
                    _sk(s * 108.0, -12.0, 0.0045, clear_ears=True),
                    _abs(s * 0.108, +0.012, "chin", -0.028, push_face=False),
                    _abs(s * 0.112, -0.042, "chin", -0.108, push_face=False),
                    _abs(s * 0.122, -0.064, "chin", -0.168, push_face=False),
                ],
            }
        )
    return out


def make_fluffy_wolf_bob_recipe() -> dict[str, Any]:
    """Build Style 5 declarative HairRecipe: Fluffy Layered Wolf-Cut Medium (wolfbob171)."""
    return {
        "schema": 1,
        "style_id": "fluffy_wolf_bob_171",
        "description": "蓬松层次狼尾中长发（斜交叉空气刘海 + 多层外翘羽毛侧翼 + 锁骨层次狼尾与双色内层深影）",
        "params": validate(
            {
                "crown_loft_m": 0.019,
                "part_offset_m": -0.010,
                "group_highlight_align": 0.70,
            }
        ),
        "palette": {k: list(v) for k, v in DEFAULT_PALETTE.items()},
        "strands": [*_wolf_bangs_and_wings(), *build_wolf_back_and_ahoge()],
        "overrides": {},
    }


def write_default_recipe(out_path: Path | None = None) -> Path:
    target = out_path or (
        Path(__file__).resolve().parent / "recipes/fluffy_wolf_bob.json"
    )
    return save_recipe(make_fluffy_wolf_bob_recipe(), target)


if __name__ == "__main__":
    print("WROTE_RECIPE:", write_default_recipe())
