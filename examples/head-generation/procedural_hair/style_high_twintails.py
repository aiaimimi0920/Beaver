"""Style 3 declarative HairRecipe builder: Energetic High Anime Twin Tails (twintails169)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from parameters import DEFAULT_PALETTE, validate
from recipe import save_recipe
from recipe_anchors import abs_pt as _abs
from recipe_anchors import sk as _sk
from style_high_twintails_tails import build_twintail_crown_and_tails


def _twintail_bangs_and_tendrils() -> list[dict[str, Any]]:
    """Airy M-shaped bangs with clean eye-reveal negative space + twin cheek tendrils."""
    bang_defs = [
        (
            "tt_bang_l2",
            -45.0,
            -51.0,
            -52.0,
            0.044,
            0.024,
            0.0074,
            0.0110,
            +13.0,
            +0.004,
            "bang_left",
        ),
        (
            "tt_bang_l1",
            -24.0,
            -29.0,
            -31.0,
            0.022,
            0.021,
            0.0070,
            0.0115,
            +7.0,
            +0.005,
            "bang_left",
        ),
        (
            "tt_bang_c",
            -4.0,
            -2.5,
            +0.5,
            0.039,
            0.021,
            0.0074,
            0.0124,
            -3.0,
            +0.004,
            "bang_center",
        ),
        (
            "tt_bang_r1",
            +16.0,
            +22.0,
            +26.0,
            0.021,
            0.021,
            0.0070,
            0.0115,
            -7.0,
            -0.003,
            "bang_right",
        ),
        (
            "tt_bang_r2",
            +35.0,
            +44.0,
            +49.0,
            0.044,
            0.024,
            0.0074,
            0.0115,
            -13.0,
            -0.004,
            "bang_right",
        ),
    ]
    out: list[dict[str, Any]] = []
    for sid, az0, azm, az1, drop, w, th, pad, roll, tdx, dyn in bang_defs:
        forks = (
            [
                {
                    "fork_id": "tt_bang_c_fork",
                    "split_u": 0.58,
                    "length_ratio": 0.88,
                    "splay_side_m": -0.012,
                    "splay_out_m": 0.003,
                    "width_ratio": 0.44,
                }
            ]
            if sid == "tt_bang_c"
            else []
        )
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
                "taper_root": 0.48,
                "taper_tip_power": 1.02,
                "roll_deg": roll,
                "samples": 18,
                "clear_ears": False,
                "scale_width_sv": False,
                "points": [
                    _sk(az0, 85.0, 0.001, crown_root=True, push_face=False),
                    _sk(
                        az0 * 0.6 + azm * 0.4,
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
                        clearance=0.0065,
                    ),
                    _sk(
                        az1,
                        4.0,
                        0.0035,
                        dy=-pad,
                        dz=-(0.32 * drop),
                        clear_ears=False,
                        clearance=0.0075,
                    ),
                    _abs(
                        0.098 * (az1 / 56.0) + tdx,
                        -pad - 0.005,
                        "brow",
                        -drop,
                        y_ref="forehead",
                        clear_ears=False,
                        clearance=0.0085,
                        scale_sv=False,
                    ),
                ],
                "forks": forks,
            }
        )

    for sign, tag, reg, dyn in (
        (-1.0, "l", "left_side", "side_left"),
        (+1.0, "r", "right_side", "side_right"),
    ):
        out.append(
            {
                "strand_id": f"tt_tendril_{tag}",
                "region": reg,
                "tier": "hero",
                "dynamic_group": dyn,
                "profile": "bevel",
                "uv_band": 0,
                "width_m": 0.0170,
                "thickness_m": 0.0068,
                "taper_root": 0.52,
                "taper_tip_power": 1.02,
                "roll_deg": -sign * 14.0,
                "samples": 20,
                "clear_ears": False,
                "min_clearance": 0.0090,
                "points": [
                    _sk(sign * 52.0, 85.0, 0.0015, crown_root=True, push_face=False),
                    _sk(sign * 57.0, 48.0, 0.0058, dy=-0.006, clear_ears=False),
                    _sk(
                        sign * 62.0,
                        16.0,
                        0.0070,
                        dy=-0.012,
                        clear_ears=False,
                        clearance=0.0085,
                    ),
                    _abs(
                        sign * 0.090,
                        -0.056,
                        "eye",
                        -0.056,
                        clear_ears=False,
                        clearance=0.0090,
                    ),
                    _abs(
                        sign * 0.072,
                        -0.048,
                        "chin",
                        -0.022,
                        clear_ears=False,
                        clearance=0.0090,
                    ),
                    _abs(
                        sign * 0.064,
                        -0.036,
                        "chin",
                        -0.054,
                        clear_ears=False,
                        push_face=False,
                    ),
                ],
            }
        )
    return out


def make_high_twintails_recipe() -> dict[str, Any]:
    """Build Style 3 declarative HairRecipe: Energetic High Anime Twin Tails (twintails169)."""
    return {
        "schema": 1,
        "style_id": "high_twintails_169",
        "description": "元气高双马尾（中分双侧冠顶汇流 + 双扎点双发圈 + 左右独立物理 S 波浪长双马尾）",
        "params": validate(
            {
                "crown_loft_m": 0.0175,
                "part_offset_m": 0.0,
                "group_highlight_align": 0.68,
            }
        ),
        "cap_bright_min_el": -64.0,
        "palette": {k: list(v) for k, v in DEFAULT_PALETTE.items()},
        "tie_anchors": {
            "left": {"az": -110.0, "el": 22.0, "loft": 0.028},
            "right": {"az": +110.0, "el": 22.0, "loft": 0.028},
        },
        "tie_bands": [
            {
                "band_id": "tt_ring_l1",
                "tie": "left",
                "axis": [-0.86, 0.24, -0.44],
                "radius_m": 0.020,
                "tube_m": 0.0072,
            },
            {
                "band_id": "tt_ring_l2",
                "tie": "left",
                "axis": [-0.86, 0.24, -0.44],
                "radius_m": 0.0215,
                "tube_m": 0.0054,
                "offset": [-0.005, 0.0015, -0.0025],
            },
            {
                "band_id": "tt_ring_r1",
                "tie": "right",
                "axis": [+0.86, 0.24, -0.44],
                "radius_m": 0.020,
                "tube_m": 0.0072,
            },
            {
                "band_id": "tt_ring_r2",
                "tie": "right",
                "axis": [+0.86, 0.24, -0.44],
                "radius_m": 0.0215,
                "tube_m": 0.0054,
                "offset": [+0.005, 0.0015, -0.0025],
            },
        ],
        "strands": [
            *_twintail_bangs_and_tendrils(),
            *build_twintail_crown_and_tails(),
        ],
        "overrides": {},
    }


def write_default_recipe(out_path: Path | None = None) -> Path:
    target = out_path or (
        Path(__file__).resolve().parent / "recipes/high_twintails.json"
    )
    return save_recipe(make_high_twintails_recipe(), target)


if __name__ == "__main__":
    print("WROTE_RECIPE:", write_default_recipe())
