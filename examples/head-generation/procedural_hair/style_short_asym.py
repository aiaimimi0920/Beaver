"""Style 1 declarative HairRecipe builder: Asymmetric Ear-Reveal Layered Short Hair (hair167)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from parameters import DEFAULT_PALETTE, validate
from recipe import save_recipe
from recipe_anchors import abs_pt as _abs
from recipe_anchors import sk as _sk
from style_short_asym_back import build_short_asym_back_strands
from style_short_asym_sides import build_short_asym_side_strands


def _bang_strands() -> list[dict[str, Any]]:
    # 6 unequal-width overlapping bangs (zero barcode regularity, zero forehead/temple gaps)
    defs = [
        # (id, az0, azm, az1, drop_z, w, th, pad, roll, tip_dx, tpow, dyn, forks)
        (
            "bang_l_temple",
            -47.0,
            -54.0,
            -55.0,
            0.054,
            0.0240,
            0.0078,
            0.0110,
            +14.0,
            +0.005,
            0.96,
            "bang_left",
            [],
        ),
        (
            "bang_l_outer",
            -31.0,
            -37.0,
            -38.0,
            0.032,
            0.0220,
            0.0074,
            0.0115,
            +9.0,
            +0.006,
            1.02,
            "bang_left",
            [
                {
                    "fork_id": "bang_l_outer_fork",
                    "split_u": 0.62,
                    "length_ratio": 0.86,
                    "splay_side_m": -0.012,
                    "splay_out_m": 0.003,
                    "width_ratio": 0.46,
                }
            ],
        ),
        (
            "bang_l_mid",
            -15.5,
            -19.0,
            -20.0,
            0.019,
            0.0195,
            0.0070,
            0.0112,
            +5.0,
            +0.004,
            1.04,
            "bang_center",
            [],
        ),
        (
            "bang_c_main",
            -4.5,
            -4.0,
            -1.5,
            0.041,
            0.0210,
            0.0074,
            0.0125,
            -4.0,
            +0.008,
            1.02,
            "bang_center",
            [],
        ),
        (
            "bang_r_mid",
            +11.0,
            +17.0,
            +21.0,
            0.021,
            0.0225,
            0.0074,
            0.0115,
            -8.0,
            +0.004,
            1.04,
            "bang_right",
            [
                {
                    "fork_id": "bang_r_mid_fork",
                    "split_u": 0.60,
                    "length_ratio": 0.90,
                    "splay_side_m": +0.013,
                    "splay_out_m": 0.003,
                    "width_ratio": 0.44,
                }
            ],
        ),
        (
            "bang_r_temple",
            +31.0,
            +41.5,
            +47.0,
            0.046,
            0.0250,
            0.0078,
            0.0118,
            -13.0,
            -0.003,
            0.96,
            "bang_right",
            [],
        ),
    ]
    out: list[dict[str, Any]] = []
    for sid, az0, azm, az1, drop, w, th, pad, roll, tdx, tpow, dyn, forks in defs:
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
                "taper_root": 0.46,
                "taper_tip_power": tpow,
                "roll_deg": roll,
                "samples": 18,
                "clear_ears": False,
                "scale_width_sv": False,
                "points": [
                    _sk(az0, 85.0, 0.001, crown_root=True, push_face=False),
                    _sk(
                        az0 * 0.65 + azm * 0.35,
                        58.0,
                        0.004,
                        dy=-pad * 0.25,
                        clear_ears=False,
                    ),
                    _sk(
                        azm,
                        26.0,
                        0.0045,
                        dy=-pad * 0.78,
                        clear_ears=False,
                        clearance=0.006,
                    ),
                    _sk(
                        az1,
                        4.0,
                        0.0035,
                        dy=-pad,
                        dz=-(0.32 * drop),
                        clear_ears=False,
                        clearance=0.007,
                    ),
                    _abs(
                        0.098 * (az1 / 56.0) + tdx,
                        -pad - 0.005,
                        "brow",
                        -drop,
                        y_ref="forehead",
                        clear_ears=False,
                        clearance=0.0078,
                        scale_sv=False,
                    ),
                ],
                "forks": forks,
            }
        )

    # Signature diagonal glabella-to-nose crossing lock
    out.append(
        {
            "strand_id": "bang_diag_hero",
            "region": "bangs",
            "tier": "hero",
            "dynamic_group": "bang_center",
            "profile": "ridge",
            "uv_band": 0,
            "width_m": 0.0138,
            "thickness_m": 0.0064,
            "taper_root": 0.48,
            "taper_tip_power": 0.96,
            "roll_deg": -10.0,
            "samples": 18,
            "clear_ears": False,
            "scale_width_sv": False,
            "points": [
                _sk(-10.5, 85.0, 0.0025, crown_root=True, push_face=False),
                _sk(-9.5, 54.0, 0.006, dy=-0.005, clear_ears=False),
                _sk(-4.0, 22.0, 0.007, dy=-0.013, clear_ears=False, clearance=0.007),
                _abs(
                    +0.006,
                    -0.016,
                    "brow",
                    -0.016,
                    y_ref="forehead",
                    clear_ears=False,
                    clearance=0.008,
                    scale_sv=False,
                ),
                _abs(
                    +0.018,
                    -0.017,
                    "brow",
                    -0.049,
                    y_ref="forehead",
                    clear_ears=False,
                    clearance=0.0085,
                    scale_sv=False,
                ),
            ],
        }
    )

    # Upper-right crescent swoop connecting bangs naturally toward tucked-behind-ear side!
    out.append(
        {
            "strand_id": "bang_upper_swoop",
            "region": "bangs",
            "tier": "accent",
            "dynamic_group": "bang_right",
            "profile": "lens",
            "uv_band": 2,
            "width_m": 0.0115,
            "thickness_m": 0.0054,
            "taper_root": 0.50,
            "taper_tip_power": 0.96,
            "roll_deg": -16.0,
            "samples": 16,
            "clear_ears": False,
            "scale_width_sv": False,
            "points": [
                _sk(-4.0, 85.0, 0.0035, crown_root=True, push_face=False),
                _sk(+15.0, 62.0, 0.0075, dy=-0.007, clear_ears=False),
                _sk(+38.0, 40.0, 0.0095, dy=-0.010, clear_ears=False),
                _sk(+58.0, 22.0, 0.0105, dx=+0.005, dy=-0.005, clear_ears=False),
                _sk(+70.0, 10.0, 0.0120, dx=+0.012, dy=+0.004, clear_ears=False),
            ],
        }
    )
    return out


def make_short_asym_ear_recipe() -> dict[str, Any]:
    """Build the declarative Style 1 HairRecipe (Asymmetric Ear-Reveal Layered Short Hair)."""
    return {
        "schema": 1,
        "style_id": "short_asym_ear_hair167",
        "description": "不对称微露单耳层次短发（7:2:1 破型主束 + Y-Split 末端分叉 + 跨束连续天使环）",
        "params": validate({"crown_loft_m": 0.0175}),
        "palette": {k: list(v) for k, v in DEFAULT_PALETTE.items()},
        "strands": [
            *_bang_strands(),
            *build_short_asym_side_strands(),
            *build_short_asym_back_strands(),
        ],
        "overrides": {},
    }


def write_default_recipe(out_path: Path | None = None) -> Path:
    target = out_path or (
        Path(__file__).resolve().parent / "recipes/short_asym_ear.json"
    )
    return save_recipe(make_short_asym_ear_recipe(), target)


if __name__ == "__main__":
    p = write_default_recipe()
    print("WROTE_RECIPE:", p)
