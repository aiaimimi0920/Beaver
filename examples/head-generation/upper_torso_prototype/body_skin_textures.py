"""Anatomical anime skin texture & AO/ILM generator calibrated to frozen Face skin color.

Preserves exact Face-matched porcelain skin color on the neck and upper chest (v >= 0.78 ->
0-3 RGB seam continuity) while painting subtle commercial-anime warm joint tints (knees,
shoulders, elbows, fingertips, glutes) and soft crevice AO (clavicle hollow, under-bust,
navel, sub-gluteal crease, behind-knee) so NPR toon rendering reads with rich 3D form.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from textures import _write_rgba_png as write_png_rgba


def _g2(
    u: np.ndarray, v: np.ndarray, u0: float, v0: float, su: float, sv: float
) -> np.ndarray:
    """Periodic-u 2D Gaussian in cylindrical UV space (u=0.5 front, u=0/1 back, v=height)."""
    du = np.abs(u - u0)
    du = np.minimum(du, 1.0 - du)
    return np.exp(-0.5 * ((du / su) ** 2 + ((v - v0) / sv) ** 2))


def write_prototype_skin_textures(
    out_dir: Path,
    skin_rgb: tuple[int, int, int] = (251, 228, 221),
    size: int = 512,
) -> None:
    """Write anatomical skin base, ILM (ramp_level=0 skin slot), and Face-matched skin ramps."""
    # UV grid: u in [0, 1] (0.5 = front -Y, 0.0/1.0 = back +Y, 0.25/0.75 = sides)
    # v in [0, 1] (0 = bottom soles Z=0, 1 = top occiput Z~1.60m; image row 0 = v=1 top!)
    u = np.linspace(0.0, 1.0, size, dtype=np.float64)[None, :]
    v = np.linspace(1.0, 0.0, size, dtype=np.float64)[:, None]

    # Normalized anatomical heights on ~1.60m Body Z-span (0.0 -> 1.595m):
    # notch ~ 0.925, clavicle ~ 0.915, bust_under ~ 0.798, navel ~ 0.733,
    # sub-glute ~ 0.568, knee ~ 0.311, ankle ~ 0.060
    r = np.full((size, size), float(skin_rgb[0]), dtype=np.float64)
    g = np.full((size, size), float(skin_rgb[1]), dtype=np.float64)
    b = np.full((size, size), float(skin_rgb[2]), dtype=np.float64)

    # 1. Subtle commercial-anime warm rosy skin tint on joints & contours (neck v > 0.93 UNTOUCHED!)
    blush = (
        0.72 * _g2(u, v, 0.50, 0.307, 0.14, 0.036)  # soft rosy anime knees (front)
        + 0.45 * _g2(u, v, 0.26, 0.892, 0.08, 0.030)  # right shoulder cap warmth
        + 0.45 * _g2(u, v, 0.74, 0.892, 0.08, 0.030)  # left shoulder cap warmth
        + 0.38 * _g2(u, v, 0.50, 0.914, 0.13, 0.012)  # delicate clavicle line warmth
        + 0.48 * _g2(u, v, 0.00, 0.605, 0.18, 0.050)  # warm peach glute tint
        + 0.36 * _g2(u, v, 0.50, 0.530, 0.08, 0.040)  # soft inner-thigh warmth
        + 0.38 * _g2(u, v, 0.50, 0.055, 0.18, 0.025)  # subtle ankle/foot warmth
    )
    blush = np.clip(blush, 0.0, 1.0)
    # Apply MiHoYo/Kuro-style luminous warm peach tint (never muddy, strictly unlocks 3D form under NPR!)
    r = np.clip(r + 1.5 * blush, 0.0, 255.0)
    g = np.clip(g - 9.5 * blush, 0.0, 255.0)
    b = np.clip(b - 7.0 * blush, 0.0, 255.0)

    # Subtle soft shading accent inside delicate crevices (clavicle hollow, under-bust, navel, sub-gluteal fold)
    crease_tint = (
        0.65 * _g2(u, v, 0.50, 0.920, 0.032, 0.010)  # suprasternal notch
        + 0.42 * _g2(u, v, 0.50, 0.822, 0.018, 0.026)  # soft sternum cleavage valley
        + 0.55 * _g2(u, v, 0.50, 0.733, 0.017, 0.010)  # delicate navel hint
        + 0.60 * _g2(u, v, 0.43, 0.789, 0.058, 0.013)  # soft right under-bust shadow
        + 0.60 * _g2(u, v, 0.57, 0.789, 0.058, 0.013)  # soft left under-bust shadow
        + 0.62 * _g2(u, v, 0.06, 0.568, 0.085, 0.015)  # right sub-gluteal smile fold
        + 0.62 * _g2(u, v, 0.94, 0.568, 0.085, 0.015)  # left sub-gluteal smile fold
        + 0.48 * _g2(u, v, 0.00, 0.610, 0.020, 0.046)  # soft gluteal cleft
        + 0.34 * _g2(u, v, 0.00, 0.770, 0.018, 0.095)  # delicate spinal furrow (美人沟)
    )
    crease_tint = np.clip(crease_tint, 0.0, 1.0)
    r = np.clip(r - 8.5 * crease_tint, 0.0, 255.0)
    g = np.clip(g - 16.0 * crease_tint, 0.0, 255.0)
    b = np.clip(b - 12.0 * crease_tint, 0.0, 255.0)

    # Strictly preserve untouched Face-matched porcelain skin on neck (v >= 0.935)
    neck_lock = np.clip((v - 0.930) / 0.018, 0.0, 1.0)
    r = r * (1.0 - neck_lock) + float(skin_rgb[0]) * neck_lock
    g = g * (1.0 - neck_lock) + float(skin_rgb[1]) * neck_lock
    b = b * (1.0 - neck_lock) + float(skin_rgb[2]) * neck_lock

    base = np.zeros((size, size, 4), dtype=np.uint8)
    base[..., 0] = np.round(r).astype(np.uint8)
    base[..., 1] = np.round(g).astype(np.uint8)
    base[..., 2] = np.round(b).astype(np.uint8)
    base[..., 3] = 255

    # 2. ILM map: green = luminous skin AO (0.985 on neck, soft 0.83-0.94 in anatomical crevices!)
    # alpha = 16 -> floor(16/255 * 8) == 0 -> body_npr.gdshader is_skin = true!
    ao = 0.975 + 0.012 * np.sin(math.pi * v)
    ao_dip = (
        0.11 * _g2(u, v, 0.50, 0.920, 0.036, 0.011)  # clavicle notch
        + 0.07 * _g2(u, v, 0.50, 0.822, 0.020, 0.028)  # sternum valley
        + 0.11 * _g2(u, v, 0.43, 0.789, 0.060, 0.014)  # under-bust R
        + 0.11 * _g2(u, v, 0.57, 0.789, 0.060, 0.014)  # under-bust L
        + 0.10 * _g2(u, v, 0.50, 0.733, 0.020, 0.011)  # navel
        + 0.12 * _g2(u, v, 0.06, 0.568, 0.090, 0.016)  # sub-glute R
        + 0.12 * _g2(u, v, 0.94, 0.568, 0.090, 0.016)  # sub-glute L
        + 0.08 * _g2(u, v, 0.00, 0.307, 0.120, 0.030)  # behind knee popliteal
    )
    ao = np.clip(ao - ao_dip * (1.0 - neck_lock), 0.82, 0.99)
    ao = ao * (1.0 - neck_lock) + 0.985 * neck_lock

    ilm = np.zeros((size, size, 4), dtype=np.uint8)
    ilm[..., 0] = 16  # gentle matte anime skin spec
    ilm[..., 1] = np.round(ao * 255.0).astype(np.uint8)
    ilm[..., 2] = 14
    ilm[..., 3] = 16  # is_skin = true!
    write_png_rgba(out_dir / "body_proto_base.png", base)
    write_png_rgba(out_dir / "body_proto_ilm.png", ilm)

    # 3. Calibrated prototype-local skin ramps matching Face's rosy-porcelain shadow ([239, 204, 206])
    t = np.linspace(0.0, 1.0, 64, dtype=np.float64)[None, :, None]
    warm_lo = np.array([236.0, 217.0, 224.0])[None, None, :]
    cool_lo = np.array([231.0, 215.0, 229.0])[None, None, :]
    hi = np.array([255.0, 255.0, 255.0])[None, None, :]
    for fname, lo in (
        ("body_proto_ramp.png", warm_lo),
        ("body_proto_cool_ramp.png", cool_lo),
    ):
        rgb = np.round(lo + (hi - lo) * t).astype(np.uint8)
        rgba = np.zeros((16, 64, 4), dtype=np.uint8)
        rgba[..., :3] = rgb
        rgba[..., 3] = 255
        write_png_rgba(out_dir / fname, rgba)
