"""Face-framing jaw-cupping C-curls, deep inner jaw locks, and feathered side wings."""

from __future__ import annotations

import numpy as np
from layered_bangs import crown_root, curve_point
from skull_fit import SkullFrame, push_outside_face
from strand_loft import StrandSpec


def build_side_locks_and_wings(
    skull: SkullFrame, params: dict[str, float]
) -> list[StrandSpec]:
    """Jaw-cupping C-curl face-framers + rich dark inner locks + sweeping teardrop side wings."""
    loft = params["crown_loft_m"]
    part_x = params["part_offset_m"]
    sv = params["side_volume"]
    fl = params["side_flare"]
    rd = params["ridge_depth"]
    nb = params["normal_sphere_blend"]

    strands: list[StrandSpec] = []
    for sign in (-1.0, 1.0):
        asym = 0.006 if sign > 0 else -0.004

        # 1. Lush primary C-curl cheek/jaw-framing lock (sweeps smoothly inward toward chin)
        p0 = crown_root(skull, sign * 58.0, loft, part_x)
        p1 = curve_point(
            skull, sign * 62.0, 48.0, loft + 0.005, part_x, dx=sign * 0.004 * sv
        )
        p2 = curve_point(
            skull,
            sign * 65.0,
            8.0,
            loft + 0.006,
            part_x,
            dx=sign * 0.005 * sv,
            dy=-0.010,
        )
        p3 = push_outside_face(
            np.array([sign * (0.090 * sv), -0.056, skull.eye_z - 0.055 + asym]),
            skull,
            min_clearance=0.007,
        )
        p4 = push_outside_face(
            np.array([sign * (0.064 * sv), -0.048, skull.chin_z - 0.008 + asym]),
            skull,
            min_clearance=0.008,
        )
        strands.append(
            StrandSpec(
                points=np.vstack([p0, p1, p2, p3, p4]),
                width_m=0.0245 * sv,
                thickness_m=0.0088 * rd,
                uv_band=0,
                taper_root=0.46,
                taper_tip_power=0.92,
                roll_deg=-sign * 16.0,
                normal_blend=nb,
                samples=20,
            )
        )

        # 2. Delicate inner cheek-hugging sub-wisp
        q0 = crown_root(skull, sign * 54.0, loft - 0.001, part_x)
        q1 = curve_point(skull, sign * 58.0, 34.0, loft + 0.003, part_x, dy=-0.006)
        q2 = push_outside_face(
            np.array([sign * (0.084 * sv), -0.062, skull.eye_z - 0.036]),
            skull,
            min_clearance=0.007,
        )
        q3 = push_outside_face(
            np.array([sign * (0.062 * sv), -0.054, skull.chin_z + 0.020 - asym]),
            skull,
            min_clearance=0.0075,
        )
        strands.append(
            StrandSpec(
                points=np.vstack([q0, q1, q2, q3]),
                width_m=0.0110 * sv,
                thickness_m=0.0056 * rd,
                uv_band=0,
                taper_root=0.55,
                taper_tip_power=1.00,
                roll_deg=-sign * 10.0,
                normal_blend=nb,
                samples=16,
            )
        )

        # 3. Deep-cerulean inner jaw/neck under-lock (uv_band=3) rooted BEHIND the ear
        # (y > +0.032) and curving softly inward under the jawline: zero ear touch, zero side poke!
        u0 = crown_root(skull, sign * 108.0, loft - 0.003, part_x)
        u1 = curve_point(
            skull,
            sign * 108.0,
            18.0,
            loft - 0.001,
            part_x,
            dy=+0.012,
            clear_ears=False,
            clearance=0.004,
        )
        u2 = np.array([sign * (0.086 * sv), +0.032, skull.eye_z - 0.066])
        u3 = np.array([sign * (0.068 * sv), +0.006, skull.chin_z - 0.024 + asym])
        strands.append(
            StrandSpec(
                points=np.vstack([u0, u1, u2, u3]),
                width_m=0.0230 * sv,
                thickness_m=0.0074 * rd,
                uv_band=3,
                taper_root=0.45,
                taper_tip_power=0.88,
                roll_deg=-sign * 8.0,
                normal_blend=0.76,
                samples=16,
            )
        )

        # 4. Three smooth sweeping teardrop-arc feathered side wings
        wing_defs = [
            (
                68.0,
                74.0,
                skull.eye_z - 0.018 + asym,
                skull.eye_z - 0.044 + asym,
                0.118 * sv,
                (0.134 + 0.014 * fl) * sv,
                -0.024,
                0.0205,
                0.0078,
                2,
                +14.0,
            ),
            (
                80.0,
                86.0,
                skull.eye_z - 0.056 - asym,
                skull.chin_z + 0.014 - asym,
                0.122 * sv,
                (0.138 + 0.018 * fl) * sv,
                +0.002,
                0.0240,
                0.0088,
                2,
                +12.0,
            ),
            (
                92.0,
                97.0,
                skull.chin_z + 0.018 + asym,
                skull.chin_z - 0.026 + asym,
                0.116 * sv,
                (0.126 + 0.014 * fl) * sv,
                +0.032,
                0.0250,
                0.0090,
                1,
                +8.0,
            ),
        ]
        for az_r, az_m, zm, zt, xm, xt, yt, w, th, band, rdeg in wing_defs:
            r0 = crown_root(skull, sign * az_r, loft + 0.001, part_x)
            r1 = curve_point(
                skull, sign * az_r, 50.0, loft + 0.006, part_x, dx=sign * 0.004 * sv
            )
            r2 = curve_point(
                skull,
                sign * az_m,
                12.0,
                loft + 0.008,
                part_x,
                dx=sign * 0.006 * sv,
                clearance=0.007,
            )
            r3 = push_outside_face(
                np.array([sign * xm, 0.55 * r2[1] + 0.45 * yt, zm], dtype=np.float64),
                skull,
                min_clearance=0.006,
            )
            r4 = np.array([sign * xt, yt, zt], dtype=np.float64)
            strands.append(
                StrandSpec(
                    points=np.vstack([r0, r1, r2, r3, r4]),
                    width_m=w * sv,
                    thickness_m=th * rd,
                    uv_band=band,
                    taper_root=0.44,
                    taper_tip_power=0.92,
                    roll_deg=sign * rdeg,
                    normal_blend=nb,
                    samples=20,
                )
            )
    return strands
