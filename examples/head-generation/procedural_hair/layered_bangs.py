"""Front bangs, temple-curtain bridges, diagonal center wisp, and upper crescent swoop."""

from __future__ import annotations

import numpy as np
from skull_fit import SkullFrame, push_outside_face, skull_point
from strand_loft import StrandSpec


def curve_point(
    skull: SkullFrame,
    az: float,
    el: float,
    loft: float,
    part_x: float,
    *,
    dx: float = 0.0,
    dy: float = 0.0,
    dz: float = 0.0,
    clear_ears: bool = True,
    clearance: float = 0.0045,
) -> np.ndarray:
    """Evaluate a shifted cranial guide point pushed safely outside Face skin and ears."""
    p = skull_point(skull, az, el, loft=loft, part_x=part_x)
    p[0] += dx
    p[1] += dy
    p[2] += dz
    return push_outside_face(p, skull, min_clearance=clearance, clear_ears=clear_ears)


def crown_root(skull: SkullFrame, az: float, loft: float, part_x: float) -> np.ndarray:
    """Converge strand roots cleanly at the crown parting above the inner cap."""
    p = skull_point(skull, az, 85.0, loft=loft + 0.001, part_x=part_x)
    p[0] = 0.42 * p[0] + 0.58 * part_x
    return p


def build_feathered_bangs(
    skull: SkullFrame, params: dict[str, float]
) -> list[StrandSpec]:
    """Cohesive overlapping upper-forehead curtain -> slender diagonal anime tips + temple bridge."""
    loft = params["crown_loft_m"]
    part_x = params["part_offset_m"]
    bl = params["bang_length_m"] / 0.098
    rd = params["ridge_depth"]
    nb = params["normal_sphere_blend"]

    # (az_root, az_mid, az_tip, drop_z, half_w, thick, front_pad, band, roll, tip_dx, tip_pow)
    base_bangs = [
        # Left temple-curtain bridge (completely seals left temple at 0 deg & +/-45 deg)
        (
            -48.0,
            -54.5,
            -55.0,
            0.058 * bl,
            0.0245,
            0.0080 * rd,
            0.0110,
            0,
            +14.0,
            +0.005,
            0.90,
        ),
        # Left outer & mid feathered bangs
        (
            -33.0,
            -39.0,
            -39.5,
            0.036 * bl,
            0.0225,
            0.0076 * rd,
            0.0115,
            0,
            +10.0,
            +0.006,
            0.95,
        ),
        (
            -18.0,
            -22.0,
            -23.0,
            0.024 * bl,
            0.0220,
            0.0074 * rd,
            0.0110,
            0,
            +6.0,
            +0.004,
            0.92,
        ),
        # Center-left broad diagonal curtain sweeping gently toward center
        (
            -6.0,
            -6.5,
            -4.0,
            0.035 * bl,
            0.0205,
            0.0074 * rd,
            0.0120,
            0,
            -4.0,
            +0.007,
            0.95,
        ),
        # Right-of-part broad sweeping bangs
        (
            +8.0,
            +14.0,
            +17.5,
            0.022 * bl,
            0.0230,
            0.0076 * rd,
            0.0115,
            0,
            -7.0,
            +0.005,
            0.92,
        ),
        (
            +24.0,
            +32.0,
            +35.0,
            0.034 * bl,
            0.0235,
            0.0078 * rd,
            0.0120,
            0,
            -10.0,
            -0.004,
            0.95,
        ),
        # Right temple-curtain bridge (completely seals right temple)
        (
            +43.0,
            +52.5,
            +54.0,
            0.056 * bl,
            0.0250,
            0.0082 * rd,
            0.0115,
            0,
            -14.0,
            -0.005,
            0.90,
        ),
    ]

    strands: list[StrandSpec] = []
    for az0, azm, az1, drop_z, w, th, pad, band, roll, tip_dx, tpow in base_bangs:
        p0 = crown_root(skull, az0, loft, part_x)
        p1 = curve_point(
            skull,
            az0 * 0.65 + azm * 0.35,
            58.0,
            loft + 0.004,
            part_x,
            dy=-pad * 0.25,
            clear_ears=False,
        )
        p2 = curve_point(
            skull,
            azm,
            26.0,
            loft + 0.004,
            part_x,
            dy=-pad * 0.78,
            clear_ears=False,
            clearance=0.006,
        )
        p3 = curve_point(
            skull,
            az1,
            4.0,
            loft + 0.003,
            part_x,
            dy=-pad,
            clear_ears=False,
            clearance=0.007,
        )
        p3[2] = skull.brow_z + 0.015 - 0.36 * drop_z
        p3 = push_outside_face(p3, skull, min_clearance=0.007, clear_ears=False)
        p4 = p3.copy()
        p4[0] += tip_dx
        p4[1] -= 0.0020
        p4[2] = skull.brow_z - drop_z
        p4 = push_outside_face(p4, skull, min_clearance=0.0075, clear_ears=False)
        strands.append(
            StrandSpec(
                points=np.vstack([p0, p1, p2, p3, p4]),
                width_m=w,
                thickness_m=th,
                uv_band=band,
                taper_root=0.48,
                taper_tip_power=tpow,
                roll_deg=roll,
                normal_blend=nb,
                samples=20,
            )
        )

    # Signature diagonal crossing center lock sweeping smoothly across glabella -> nose bridge
    c0 = crown_root(skull, -11.0, loft + 0.002, part_x)
    c1 = curve_point(
        skull, -10.0, 54.0, loft + 0.006, part_x, dy=-0.005, clear_ears=False
    )
    c2 = curve_point(
        skull,
        -4.5,
        22.0,
        loft + 0.007,
        part_x,
        dy=-0.013,
        clear_ears=False,
        clearance=0.007,
    )
    c3 = push_outside_face(
        np.array([+0.005, skull.forehead_y - 0.016, skull.brow_z - 0.015 * bl]),
        skull,
        min_clearance=0.008,
        clear_ears=False,
    )
    c4 = push_outside_face(
        np.array([+0.018, skull.forehead_y - 0.017, skull.brow_z - 0.048 * bl]),
        skull,
        min_clearance=0.0085,
        clear_ears=False,
    )
    strands.append(
        StrandSpec(
            points=np.vstack([c0, c1, c2, c3, c4]),
            width_m=0.0135,
            thickness_m=0.0064 * rd,
            uv_band=0,
            taper_root=0.58,
            taper_tip_power=0.95,
            roll_deg=-10.0,
            normal_blend=nb,
            samples=18,
        )
    )

    # Fine counter-wisp gently grazing right inner eyebrow corner
    d0 = crown_root(skull, +5.0, loft + 0.001, part_x)
    d1 = curve_point(
        skull, +6.0, 48.0, loft + 0.005, part_x, dy=-0.006, clear_ears=False
    )
    d2 = curve_point(
        skull,
        +1.0,
        18.0,
        loft + 0.006,
        part_x,
        dy=-0.012,
        clear_ears=False,
        clearance=0.007,
    )
    d3 = push_outside_face(
        np.array([-0.014, skull.forehead_y - 0.015, skull.brow_z - 0.040 * bl]),
        skull,
        min_clearance=0.008,
        clear_ears=False,
    )
    strands.append(
        StrandSpec(
            points=np.vstack([d0, d1, d2, d3]),
            width_m=0.0095,
            thickness_m=0.0052 * rd,
            uv_band=2,
            taper_root=0.52,
            taper_tip_power=1.05,
            roll_deg=+8.0,
            normal_blend=nb,
            samples=16,
        )
    )

    # Graceful upper-right forehead crescent swoop nestled flush along crown contour
    s0 = crown_root(skull, -4.0, loft + 0.003, part_x)
    s1 = curve_point(
        skull, +14.0, 62.0, loft + 0.007, part_x, dy=-0.007, clear_ears=False
    )
    s2 = curve_point(
        skull, +36.0, 40.0, loft + 0.009, part_x, dy=-0.011, clear_ears=False
    )
    s3 = curve_point(
        skull, +54.0, 22.0, loft + 0.010, part_x, dx=+0.006, dy=-0.006, clear_ears=False
    )
    s4 = np.array([s3[0] + 0.011, s3[1] + 0.008, s3[2] - 0.008], dtype=np.float64)
    strands.append(
        StrandSpec(
            points=np.vstack([s0, s1, s2, s3, s4]),
            width_m=0.0112,
            thickness_m=0.0054 * rd,
            uv_band=2,
            taper_root=0.55,
            taper_tip_power=0.95,
            roll_deg=-16.0,
            normal_blend=0.58,
            samples=18,
        )
    )
    return strands
