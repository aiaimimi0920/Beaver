"""Style 2 declarative HairRecipe builder: Long Side Ponytail (ponytail168) using identical engine."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from parameters import DEFAULT_PALETTE, validate
from recipe import save_recipe
from recipe_anchors import abs_pt as _abs
from recipe_anchors import sk as _sk
from style_side_ponytail_dome import build_ponytail_crown_dome
from style_side_ponytail_tail import build_ponytail_tail_strands


def _ponytail_bangs_and_tendrils() -> list[dict[str, Any]]:
    """Airy swept bangs + elegant long cheek tendrils leaving ears cleanly visible."""
    bang_defs = [
        (
            "pt_bang_l2",
            -44.0,
            -50.0,
            -50.5,
            0.044,
            0.025,
            0.0076,
            0.0110,
            +12.0,
            +0.004,
            "bang_left",
        ),
        (
            "pt_bang_l1",
            -25.0,
            -29.0,
            -30.5,
            0.028,
            0.024,
            0.0074,
            0.0115,
            +7.0,
            +0.005,
            "bang_left",
        ),
        (
            "pt_bang_c",
            -8.0,
            -7.0,
            -3.5,
            0.035,
            0.023,
            0.0076,
            0.0122,
            -4.0,
            +0.007,
            "bang_center",
        ),
        (
            "pt_bang_r1",
            +11.0,
            +17.5,
            +22.0,
            0.026,
            0.025,
            0.0076,
            0.0115,
            -8.0,
            +0.004,
            "bang_right",
        ),
        (
            "pt_bang_r2",
            +32.0,
            +42.0,
            +46.0,
            0.042,
            0.026,
            0.0080,
            0.0115,
            -12.0,
            -0.003,
            "bang_right",
        ),
    ]
    out: list[dict[str, Any]] = []
    for sid, az0, azm, az1, drop, w, th, pad, roll, tdx, dyn in bang_defs:
        forks = []
        if sid == "pt_bang_c":
            forks.append(
                {
                    "fork_id": "pt_bang_c_fork",
                    "split_u": 0.60,
                    "length_ratio": 0.94,
                    "splay_side_m": +0.014,
                    "splay_out_m": 0.003,
                    "width_ratio": 0.45,
                }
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
                "taper_root": 0.50,
                "taper_tip_power": 0.94,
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
                        clearance=0.008,
                        scale_sv=False,
                    ),
                ],
                "forks": forks,
            }
        )

    # Pair of graceful long face-framing cheek tendrils (asymmetric subtle length difference)
    for sign, sid, reg, dyn, z_end in (
        (-1.0, "pt_tendril_l", "left_side", "side_left", -0.056),
        (+1.0, "pt_tendril_r", "right_side", "side_right", -0.042),
    ):
        out.append(
            {
                "strand_id": sid,
                "region": reg,
                "tier": "hero",
                "dynamic_group": dyn,
                "profile": "bevel",
                "uv_band": 0,
                "width_m": 0.0175,
                "thickness_m": 0.0072,
                "taper_root": 0.52,
                "taper_tip_power": 0.96,
                "roll_deg": -sign * 14.0,
                "samples": 20,
                "clear_ears": False,
                "min_clearance": 0.007,
                "points": [
                    _sk(sign * 52.0, 85.0, 0.0015, crown_root=True, push_face=False),
                    _sk(sign * 56.0, 48.0, 0.0055, dy=-0.006, clear_ears=False),
                    _sk(
                        sign * 60.0,
                        16.0,
                        0.0065,
                        dy=-0.011,
                        clear_ears=False,
                        clearance=0.007,
                    ),
                    _abs(
                        sign * 0.088,
                        -0.054,
                        "eye",
                        -0.058,
                        clear_ears=False,
                        clearance=0.0075,
                    ),
                    _abs(
                        sign * 0.072,
                        -0.046,
                        "chin",
                        z_end * 0.45,
                        clear_ears=False,
                        clearance=0.008,
                    ),
                    _abs(
                        sign * 0.064,
                        -0.036,
                        "chin",
                        z_end,
                        clear_ears=False,
                        push_face=False,
                    ),
                ],
            }
        )
    return out


def make_long_side_ponytail_recipe() -> dict[str, Any]:
    """Build Style 2 declarative HairRecipe: Long Side Ponytail (ponytail168)."""
    return {
        "schema": 1,
        "style_id": "long_side_ponytail_168",
        "description": "长侧马尾（冠顶汇流 + 扎口发圈颈缩 + S 波浪垂尾 + 肩颈避让，同引擎零硬编码生成）",
        "params": validate({"crown_loft_m": 0.0175, "group_highlight_align": 0.65}),
        "cap_bright_min_el": -64.0,
        "palette": {k: list(v) for k, v in DEFAULT_PALETTE.items()},
        "tie_anchor": {"az": 134.0, "el": -14.0, "loft": 0.028},
        "tie_bands": [
            {
                "band_id": "pt_hair_tie_ring",
                "axis": [0.74, 0.08, -0.66],
                "radius_m": 0.021,
                "tube_m": 0.0072,
            },
            {
                "band_id": "pt_hair_tie_ring_2",
                "axis": [0.74, 0.08, -0.66],
                "radius_m": 0.0225,
                "tube_m": 0.0056,
                "offset": [0.005, 0.001, -0.0045],
            },
        ],
        "strands": [
            *_ponytail_bangs_and_tendrils(),
            *build_ponytail_crown_dome(),
            *build_ponytail_tail_strands(),
        ],
        "overrides": {},
    }


def write_default_recipe(out_path: Path | None = None) -> Path:
    target = out_path or (
        Path(__file__).resolve().parent / "recipes/long_side_ponytail.json"
    )
    return save_recipe(make_long_side_ponytail_recipe(), target)


if __name__ == "__main__":
    p = write_default_recipe()
    print("WROTE_RECIPE:", p)
