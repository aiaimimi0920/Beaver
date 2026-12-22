"""Procedural anime hair textures: unbroken crown-to-tip flow grooves, AO, and angel ring."""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

import numpy as np


def _write_rgba_png(path: Path, rgba: np.ndarray) -> None:
    """Write an (H, W, 4) uint8 RGBA array as PNG using only stdlib zlib/struct."""
    h, w, c = rgba.shape
    if c != 4 or rgba.dtype != np.uint8:
        raise ValueError("Expected (H, W, 4) uint8 RGBA image")
    rows = b"".join(b"\x00" + rgba[y].tobytes() for y in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(rows, level=6))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(png)


def _smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / max(edge1 - edge0, 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _silk_flow_grooves(
    u: np.ndarray, v: np.ndarray, seed_phase: float = 0.0
) -> tuple[np.ndarray, np.ndarray]:
    """Generate clean, unbroken crown-to-tip anime sub-strand grooves and silk ridges.

    Returns (grooves in [0, 1] where 1 = crisp dark valley, ribbons in [-1, 1] silk sheen).
    """
    # Gentle organic drift of internal sub-lock channels along u (root -> tip)
    v_w = v + 0.018 * np.sin(u * 4.2 + seed_phase)
    # Two clean sculpted internal sub-strand valleys + one delicate center-side accent
    g1 = np.exp(-(((v_w - 0.30) / 0.052) ** 2))
    g2 = np.exp(-(((v_w - 0.70) / 0.052) ** 2))
    g3 = 0.55 * np.exp(-(((v_w - 0.14) / 0.036) ** 2))
    g4 = 0.55 * np.exp(-(((v_w - 0.86) / 0.036) ** 2))
    # Active continuously from near crown root (u=0.02) smoothly down to tip (u=0.95)
    u_env = _smoothstep(0.01, 0.08, u) * (1.0 - 0.65 * _smoothstep(0.78, 0.99, u))
    grooves = np.clip((g1 + g2 + g3 + g4) * u_env, 0.0, 1.0)

    ribbons = (
        0.52 * np.sin(v_w * 2.0 * math.pi * 3.0 + seed_phase)
        + 0.34 * np.sin(v_w * 2.0 * math.pi * 6.0 + 1.3 + seed_phase)
        + 0.14 * np.cos(v_w * 2.0 * math.pi * 11.0 - 0.25 * u + 2.4 + seed_phase)
    )
    return grooves, ribbons


def generate_hair_textures(
    palette: dict[str, tuple[float, float, float]],
    params: dict[str, float],
    size: int = 1024,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Generate (hair_base_rgba, hair_ilm_rgba, hair_effects_rgba) uint8 arrays.

    UV convention (matching hair_base_common.gdshaderinc frag_uv = vec2(UV.x, 1 - UV.y)):
    - x-axis (u in [0, 1]): hair root (0) -> hair tip (1) along each strand.
    - y-axis (v in [0, 1]): 4 horizontal hair-role bands:
        [0.00, 0.25]: bangs & front face-framing locks
        [0.25, 0.50]: outer crown & primary back locks
        [0.50, 0.75]: secondary layered / outward-flared wisps
        [0.75, 1.00]: inner scalp cap & deep shadowed nape layers
    """
    us = (np.arange(size, dtype=np.float32) + 0.5) / size
    vs = (np.arange(size, dtype=np.float32) + 0.5) / size
    u, v = np.meshgrid(us, vs)

    band_idx = np.clip((v * 4.0).astype(np.int32), 0, 3)
    v_loc = (v * 4.0) - band_idx  # [0, 1] across each lock width
    edge_dist = np.abs(v_loc - 0.5) * 2.0  # 0 at ridge center, 1 at edge

    grooves, ribbons = _silk_flow_grooves(u, v_loc, seed_phase=band_idx * 1.15)

    base_c = np.array(palette["base_rgb"], dtype=np.float32)
    root_c = np.array(palette["root_rgb"], dtype=np.float32)
    tip_c = np.array(palette["tip_rgb"], dtype=np.float32)
    inner_c = np.array(palette["inner_rgb"], dtype=np.float32)

    # 1. hair_base.png: silky root -> mid -> tip gradient + continuous crown-to-tip flow grooves
    root_w = (1.0 - _smoothstep(0.0, 0.18, u)) * (params["root_darken"] / 0.14) * 0.60
    root_w = np.clip(root_w, 0.0, 0.85)
    tip_w = _smoothstep(0.46, 0.96, u) * (params["tip_lighten"] / 0.16)
    tip_w = np.clip(tip_w, 0.0, 0.95)

    albedo = np.broadcast_to(base_c, (size, size, 3)).copy()
    albedo = albedo * (1.0 - root_w[..., None]) + root_c * root_w[..., None]
    albedo = albedo * (1.0 - tip_w[..., None]) + tip_c * tip_w[..., None]

    # Soft luminous sheen along lock center crest & sub-ridges (broken cleanly by grooves!)
    crown_glow = (
        np.exp(-(((u - 0.27) / 0.18) ** 2))
        * (1.0 - 0.40 * edge_dist**2)
        * (1.0 - 0.55 * grooves)
    )
    albedo = albedo + 0.052 * crown_glow[..., None]

    # Band-specific artistic depth
    m0 = band_idx == 0
    albedo[m0] = albedo[m0] * (1.0 + 0.045 * _smoothstep(0.32, 0.92, u[m0])[..., None])
    m2 = band_idx == 2
    albedo[m2] = albedo[m2] * (1.0 + 0.070 * _smoothstep(0.28, 0.95, u[m2])[..., None])
    m3 = band_idx == 3
    inner_grad = 0.78 + 0.28 * _smoothstep(0.25, 0.95, u[m3])
    albedo[m3] = inner_c * inner_grad[..., None]

    # Crisp silky longitudinal flow grooves + smooth edge-seam shading from root -> tip
    stroke = 0.026 * ribbons * (0.45 + 0.55 * _smoothstep(0.03, 0.25, u))
    groove_shade = 1.0 - 0.095 * grooves
    edge_shade = 1.0 - 0.145 * (edge_dist**2.1)
    albedo = np.clip(
        (albedo + stroke[..., None]) * groove_shade[..., None] * edge_shade[..., None],
        0.02,
        0.99,
    )

    base_rgba = np.empty((size, size, 4), dtype=np.uint8)
    base_rgba[..., :3] = np.round(albedo * 255.0).astype(np.uint8)
    base_rgba[..., 3] = 255

    # 2. hair_ilm.png:
    #   R = feathered jagged anime angel-ring highlight ribbon mask
    #   G = baked AO with continuous longitudinal lock-seam & sub-strand valleys!
    #   B = subtle specular core
    #   A = ramp slot 0 (10/255 -> floor(a*8)=0)
    jag = (
        0.045 * np.sin(v_loc * 2.0 * math.pi * 4.0 + 0.5)
        + 0.024 * np.sin(v_loc * 2.0 * math.pi * 9.0 + 1.8)
        + 0.012 * np.cos(v_loc * 2.0 * math.pi * 17.0 + 0.9)
    )
    ring_center = np.where(band_idx == 0, 0.36, 0.28) + jag
    ring_half_w = np.where(band_idx == 0, 0.095, 0.110)
    ring_dist = np.abs(u - ring_center) / ring_half_w
    ring_primary = np.clip(1.0 - _smoothstep(0.30, 1.0, ring_dist), 0.0, 1.0)
    ring_secondary = 0.48 * np.clip(
        1.0 - _smoothstep(0.28, 1.0, np.abs(u - (ring_center + 0.20)) / 0.068), 0.0, 1.0
    )
    ilm_r = np.clip(
        (ring_primary + ring_secondary)
        * (1.0 - 0.30 * edge_dist**2)
        * (1.0 - 0.45 * grooves),
        0.0,
        1.0,
    )
    ilm_r[m3] = 0.0

    # Continuous longitudinal AO flow: bright silky crests (0.55..0.60), clean dark lock
    # valleys along edges and internal sub-grooves from crown root all the way to tips!
    ao_root = 0.46 + 0.12 * _smoothstep(0.0, 0.14, u)
    ao_edge = 1.0 - 0.16 * (edge_dist**2.0)
    ao_groove = 1.0 - 0.105 * grooves
    ao_silk = 1.0 + 0.024 * ribbons
    ilm_g = np.clip(ao_root * ao_edge * ao_groove * ao_silk, 0.34, 0.62)
    ilm_g[m3] = np.clip(0.22 + 0.10 * _smoothstep(0.25, 0.95, u[m3]), 0.20, 0.33)

    ilm_b = np.clip(
        0.18
        * np.clip(1.0 - _smoothstep(0.12, 0.60, ring_dist), 0.0, 1.0)
        * (1.0 - edge_dist**1.8)
        * (1.0 - 0.5 * grooves),
        0.0,
        0.22,
    )
    ilm_b[m3] = 0.0

    ilm_rgba = np.empty((size, size, 4), dtype=np.uint8)
    ilm_rgba[..., 0] = np.round(ilm_r * 255.0).astype(np.uint8)
    ilm_rgba[..., 1] = np.round(ilm_g * 255.0).astype(np.uint8)
    ilm_rgba[..., 2] = np.round(ilm_b * 255.0).astype(np.uint8)
    ilm_rgba[..., 3] = 10

    # 3. hair_effects.png:
    #   R = feathered jagged Kajiya-Kay angel-ring mask broken cleanly by strand flow grooves
    #   G = subtle cool silhouette rim tint mask
    aniso_base = _smoothstep(0.06, 0.18, u) * (1.0 - 0.80 * _smoothstep(0.48, 0.88, u))
    aniso_mask = (
        (0.14 * aniso_base + 0.95 * ring_primary + 0.34 * ring_secondary)
        * (0.90 + 0.10 * ribbons)
        * (1.0 - 0.30 * edge_dist**2)
        * (1.0 - 0.55 * grooves)
    )
    aniso_mask = np.clip(aniso_mask, 0.0, 1.0)
    aniso_mask[m3] = 0.0

    sil_mask = _smoothstep(0.15, 0.80, u) * (0.85 - 0.20 * edge_dist)
    sil_mask = np.clip(sil_mask, 0.0, 1.0)
    sil_mask[m3] = 0.12

    fx_rgba = np.empty((size, size, 4), dtype=np.uint8)
    fx_rgba[..., 0] = np.round(aniso_mask * 255.0).astype(np.uint8)
    fx_rgba[..., 1] = np.round(sil_mask * 255.0).astype(np.uint8)
    fx_rgba[..., 2] = 0
    fx_rgba[..., 3] = 255

    return base_rgba, ilm_rgba, fx_rgba


def save_hair_textures(
    out_dir: Path,
    palette: dict[str, tuple[float, float, float]],
    params: dict[str, float],
    size: int = 1024,
) -> dict[str, Path]:
    """Generate and save hair_base.png, hair_ilm.png, and hair_effects.png."""
    out_dir.mkdir(parents=True, exist_ok=True)
    base_a, ilm_a, fx_a = generate_hair_textures(palette, params, size=size)
    paths = {}
    for name, arr in (
        ("hair_base.png", base_a),
        ("hair_ilm.png", ilm_a),
        ("hair_effects.png", fx_a),
    ):
        p = out_dir / name
        _write_rgba_png(p, arr)
        paths[name] = p
    return paths
