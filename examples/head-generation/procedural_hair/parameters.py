"""Bounded numeric controls for procedural anime layered hair generation."""

from __future__ import annotations

import math

# (default, min, max)
LIMITS: dict[str, tuple[float, float, float]] = {
    "crown_loft_m": (0.019, 0.008, 0.032),
    "side_volume": (1.0, 0.80, 1.25),
    "back_length_m": (0.188, 0.155, 0.340),
    "bang_length_m": (0.098, 0.065, 0.130),
    "side_flare": (1.0, 0.35, 1.50),
    "part_offset_m": (-0.012, -0.035, 0.035),
    "layer_stagger": (1.0, 0.40, 1.40),
    "ridge_depth": (0.95, 0.45, 1.50),
    "normal_sphere_blend": (0.56, 0.20, 0.90),
    "anisotropy_strength": (1.08, 0.0, 2.50),
    "anisotropy_roughness": (0.18, 0.08, 0.80),
    "anisotropy_shift": (-0.16, -0.80, 0.80),
    "silhouette_strength": (0.22, 0.0, 0.80),
    "tip_lighten": (0.16, 0.0, 0.32),
    "root_darken": (0.14, 0.0, 0.35),
    "ahoge_scale": (0.90, 0.0, 1.50),
    # VRoid-style decoupled part/convergence & 4-layer visual controls
    "part_length": (0.65, 0.15, 1.00),
    "crown_convergence": (0.60, 0.15, 1.00),
    "ear_reveal_side": (1.0, -1.0, 1.0),
    "group_highlight_align": (0.72, 0.0, 1.0),
    "interior_outline_weight": (0.28, 0.0, 1.0),
    "adaptive_curvature_weight": (0.62, 0.0, 0.90),
}

# Chic silver-mist slate-blue outer silk + rich deep cerulean inner under-layer,
# harmonizing effortlessly with Aster's emerald eyes and warm porcelain skin.
DEFAULT_PALETTE: dict[str, tuple[float, float, float]] = {
    "base_rgb": (0.53, 0.62, 0.69),
    "root_rgb": (0.37, 0.46, 0.56),
    "tip_rgb": (0.69, 0.77, 0.84),
    "inner_rgb": (0.21, 0.33, 0.47),
    "highlight_rgb": (0.96, 0.98, 1.00),
    "silhouette_rgb": (0.76, 0.84, 0.96),
    "outline_rgb": (0.15, 0.21, 0.31),
}


def validate(overrides: dict[str, float] | None = None) -> dict[str, float]:
    """Validate and return complete bounded hair parameters."""
    params = {k: v[0] for k, v in LIMITS.items()}
    if overrides is None:
        return params
    if not isinstance(overrides, dict):
        raise TypeError("Hair overrides must be a dictionary")
    unknown = set(overrides) - set(LIMITS)
    if unknown:
        raise ValueError("Unknown hair controls: " + ", ".join(sorted(unknown)))
    for key, raw in overrides.items():
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise TypeError(f"Hair control must be numeric: {key}")
        val = float(raw)
        if not math.isfinite(val):
            raise ValueError(f"Hair control must be finite: {key}")
        _, lo, hi = LIMITS[key]
        if not (lo <= val <= hi):
            raise ValueError(f"Hair control out of range [{lo}, {hi}]: {key}={val}")
        params[key] = val
    return params


def resolve_palette(
    overrides: dict[str, tuple[float, float, float]] | None = None,
) -> dict[str, tuple[float, float, float]]:
    """Validate and return RGB palette entries in [0, 1]."""
    palette = dict(DEFAULT_PALETTE)
    if overrides is None:
        return palette
    if not isinstance(overrides, dict):
        raise TypeError("Palette overrides must be a dictionary")
    unknown = set(overrides) - set(DEFAULT_PALETTE)
    if unknown:
        raise ValueError("Unknown palette keys: " + ", ".join(sorted(unknown)))
    for key, rgb in overrides.items():
        if not isinstance(rgb, (list, tuple)) or len(rgb) != 3:
            raise ValueError(f"Palette entry must be 3-tuple RGB: {key}")
        vals = tuple(float(c) for c in rgb)
        if any(not math.isfinite(c) or not (0.0 <= c <= 1.0) for c in vals):
            raise ValueError(f"Palette RGB must be finite in [0, 1]: {key}")
        palette[key] = vals
    return palette
