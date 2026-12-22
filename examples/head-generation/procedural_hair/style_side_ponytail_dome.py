"""Pulled-back crown convergence sheets and occipital nape baby-hair locks for Style 2 (ponytail168)."""

from __future__ import annotations

import math
from typing import Any

from recipe_anchors import abs_pt as _abs
from recipe_anchors import sk as _sk
from recipe_anchors import tie_pt as _tie


def build_ponytail_crown_dome() -> list[dict[str, Any]]:
    """16 pulled-back crown, over-ear & nape sheets + 3 occipital baby-hair locks."""
    dome_defs = [
        (
            "pt_dome_l_temple",
            -56.0,
            85.0,
            -72.0,
            44.0,
            -118.0,
            14.0,
            0.032,
            0.0086,
            1,
            "hero",
        ),
        (
            "pt_dome_l_over_ear",
            -54.0,
            85.0,
            -68.0,
            22.0,
            -124.0,
            -4.0,
            0.030,
            0.0084,
            0,
            "hero",
        ),
        (
            "pt_dome_l_side",
            -78.0,
            85.0,
            -104.0,
            32.0,
            -152.0,
            4.0,
            0.033,
            0.0090,
            1,
            "hero",
        ),
        (
            "pt_dome_l_low",
            -104.0,
            62.0,
            -130.0,
            4.0,
            -172.0,
            -16.0,
            0.034,
            0.0088,
            1,
            "hero",
        ),
        (
            "pt_dome_back_l",
            -138.0,
            85.0,
            -158.0,
            36.0,
            +164.0,
            6.0,
            0.036,
            0.0094,
            1,
            "hero",
        ),
        (
            "pt_dome_back_cl",
            -168.0,
            85.0,
            -178.0,
            44.0,
            +154.0,
            12.0,
            0.037,
            0.0096,
            1,
            "hero",
        ),
        (
            "pt_dome_back_cr",
            +162.0,
            85.0,
            +152.0,
            46.0,
            +140.0,
            14.0,
            0.037,
            0.0096,
            1,
            "hero",
        ),
        (
            "pt_dome_back_r",
            +132.0,
            85.0,
            +126.0,
            46.0,
            +128.0,
            14.0,
            0.035,
            0.0092,
            1,
            "hero",
        ),
        (
            "pt_dome_r_side",
            +96.0,
            85.0,
            +104.0,
            40.0,
            +116.0,
            10.0,
            0.034,
            0.0090,
            1,
            "hero",
        ),
        (
            "pt_dome_r_temple",
            +60.0,
            85.0,
            +76.0,
            44.0,
            +106.0,
            16.0,
            0.033,
            0.0088,
            1,
            "hero",
        ),
        (
            "pt_dome_r_over_ear",
            +54.0,
            85.0,
            +70.0,
            22.0,
            +104.0,
            0.0,
            0.030,
            0.0084,
            0,
            "hero",
        ),
        (
            "pt_nape_l2",
            -110.0,
            -52.0,
            -140.0,
            -38.0,
            -176.0,
            -24.0,
            0.036,
            0.0086,
            1,
            "hero",
        ),
        (
            "pt_nape_l1",
            -144.0,
            -60.0,
            -172.0,
            -44.0,
            +164.0,
            -26.0,
            0.038,
            0.0088,
            1,
            "hero",
        ),
        (
            "pt_nape_c",
            180.0,
            -64.0,
            +164.0,
            -46.0,
            +148.0,
            -26.0,
            0.040,
            0.0088,
            1,
            "hero",
        ),
        (
            "pt_nape_r1",
            +148.0,
            -62.0,
            +140.0,
            -44.0,
            +136.0,
            -24.0,
            0.038,
            0.0086,
            1,
            "hero",
        ),
        (
            "pt_nape_r2",
            +122.0,
            -56.0,
            +128.0,
            -38.0,
            +134.0,
            -22.0,
            0.038,
            0.0086,
            1,
            "hero",
        ),
    ]
    out: list[dict[str, Any]] = []
    for idx_d, (sid, az0, el0, az1, el1, az2, el2, w, th, band, tier) in enumerate(
        dome_defs
    ):
        is_nape = el0 < 0.0
        # Gentle monotonic layer stagger prevents flat clay-pass ridge creases
        layer_lift = 0.0012 * (idx_d % 3)
        p0 = _sk(
            az0,
            el0,
            (0.001 if is_nape else 0.0005) + 0.4 * layer_lift,
            crown_root=(el0 > 80.0),
            push_face=False,
        )
        p1 = _sk(
            az1,
            el1,
            (0.0038 if is_nape else 0.0052) + layer_lift,
            clear_ears=not is_nape,
        )
        p2 = _sk(
            az2,
            el2,
            (0.0056 if is_nape else 0.0070) + layer_lift,
            clear_ears=not is_nape,
        )
        out.append(
            {
                "strand_id": sid,
                "region": "back",
                "tier": tier,
                "dynamic_group": "fixed",
                "profile": "bevel" if tier == "hero" else "lens",
                "uv_band": band,
                "width_m": w,
                "thickness_m": th,
                "taper_root": 0.78 if is_nape else 0.48,
                "taper_tip_power": 0.68,
                "samples": 16,
                "clear_ears": not is_nape,
                "points": [p0, p1, p2, _tie(0.0, 0.0, 0.0)],
            }
        )

    # 6 soft overlapping silver-blue occipital hairline wisps (seals +135° behind-ear rim cleanly!)
    for idx, az in enumerate((-118.0, -138.0, -166.0, +166.0, +138.0, +118.0)):
        az_r = math.radians(az)
        is_edge = abs(az) < 125.0
        out.append(
            {
                "strand_id": f"pt_nape_baby_{idx}",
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
    return out
