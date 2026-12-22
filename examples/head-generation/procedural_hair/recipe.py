"""Declarative JSON-serializable HairRecipe contract with stable strand IDs & local overrides."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from parameters import resolve_palette, validate

VALID_REGIONS = frozenset(
    {"bangs", "left_side", "right_side", "back", "tail", "tie", "ahoge"}
)
VALID_TIERS = frozenset({"hero", "secondary", "inner", "accent"})
VALID_PROFILES = frozenset({"bevel", "lens", "ridge"})
VALID_ANCHOR_MODES = frozenset({"skull", "abs_rel", "tie_rel"})


def _check_finite_num(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f"{label} must be numeric")
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"{label} must be finite")
    return f


def validate_recipe(recipe: dict[str, Any]) -> dict[str, Any]:
    """Strictly validate a HairRecipe dictionary and normalize defaults."""
    if not isinstance(recipe, dict):
        raise TypeError("HairRecipe must be a dictionary")
    schema = recipe.get("schema", 1)
    if schema != 1:
        raise ValueError(f"Unsupported HairRecipe schema: {schema}")
    style_id = recipe.get("style_id")
    if not isinstance(style_id, str) or not style_id.strip():
        raise ValueError("HairRecipe requires a nonempty string style_id")

    params = validate(recipe.get("params"))
    palette_raw = recipe.get("palette")
    palette = resolve_palette(
        {k: tuple(v) for k, v in palette_raw.items()} if palette_raw else None
    )

    strands = recipe.get("strands")
    if not isinstance(strands, list) or not strands:
        raise ValueError("HairRecipe requires a nonempty strands list")

    seen_ids: set[str] = set()
    for idx, st in enumerate(strands):
        if not isinstance(st, dict):
            raise TypeError(f"strands[{idx}] must be a dictionary")
        sid = st.get("strand_id")
        if not isinstance(sid, str) or not sid.strip():
            raise ValueError(f"strands[{idx}] requires nonempty strand_id")
        if sid in seen_ids:
            raise ValueError(f"Duplicate strand_id in recipe: {sid}")
        seen_ids.add(sid)
        region = st.get("region", "back")
        if region not in VALID_REGIONS:
            raise ValueError(f"{sid}: invalid region {region!r}")
        tier = st.get("tier", "hero")
        if tier not in VALID_TIERS:
            raise ValueError(f"{sid}: invalid tier {tier!r}")
        prof = st.get("profile", "bevel")
        if prof not in VALID_PROFILES:
            raise ValueError(f"{sid}: invalid profile {prof!r}")
        band = st.get("uv_band", 1)
        if not isinstance(band, int) or isinstance(band, bool) or not (0 <= band <= 3):
            raise ValueError(f"{sid}: uv_band must be int in [0, 3]")
        w = _check_finite_num(st.get("width_m"), f"{sid}.width_m")
        th = _check_finite_num(st.get("thickness_m"), f"{sid}.thickness_m")
        if w <= 0.0 or th <= 0.0:
            raise ValueError(f"{sid}: width_m and thickness_m must be positive")
        pts = st.get("points")
        if not isinstance(pts, list) or len(pts) < 2:
            raise ValueError(f"{sid}: requires at least 2 guide points")
        for p_i, pt in enumerate(pts):
            if not isinstance(pt, dict):
                raise TypeError(f"{sid}.points[{p_i}] must be a dictionary")
            mode = pt.get("mode", "skull")
            if mode not in VALID_ANCHOR_MODES:
                raise ValueError(f"{sid}.points[{p_i}]: invalid mode {mode!r}")
        for f_i, fk in enumerate(st.get("forks", [])):
            su = _check_finite_num(fk.get("split_u"), f"{sid}.forks[{f_i}].split_u")
            if not (0.25 <= su <= 0.85):
                raise ValueError(f"{sid}.forks[{f_i}]: split_u must be in [0.25, 0.85]")
            fid = fk.get("fork_id")
            if not isinstance(fid, str) or not fid.strip() or fid in seen_ids:
                raise ValueError(
                    f"{sid}.forks[{f_i}]: unique nonempty fork_id required"
                )
            seen_ids.add(fid)

    # Validate optional tie_anchor, multi-tie tie_anchors, and cap_bright_min_el
    tie_anchor = recipe.get("tie_anchor")
    if tie_anchor is not None:
        if not isinstance(tie_anchor, dict):
            raise TypeError("tie_anchor must be a dictionary")
        for k in ("az", "el", "loft"):
            _check_finite_num(tie_anchor.get(k), f"tie_anchor.{k}")
    tie_anchors = recipe.get("tie_anchors")
    if tie_anchors is not None:
        if not isinstance(tie_anchors, dict):
            raise TypeError("tie_anchors must be a dictionary keyed by tie name")
        for tname, tval in tie_anchors.items():
            if not isinstance(tname, str) or not tname.strip():
                raise ValueError("tie_anchors keys must be nonempty strings")
            if not isinstance(tval, dict):
                raise TypeError(f"tie_anchors[{tname}] must be a dictionary")
            for k in ("az", "el", "loft"):
                _check_finite_num(tval.get(k), f"tie_anchors[{tname}].{k}")
    if "cap_bright_min_el" in recipe:
        _check_finite_num(recipe["cap_bright_min_el"], "cap_bright_min_el")

    # Validate optional per-strand non-destructive local overrides
    overrides = recipe.get("overrides", {})
    if not isinstance(overrides, dict):
        raise TypeError("overrides must be a dictionary keyed by strand_id")
    for oid, ov in overrides.items():
        if oid not in seen_ids:
            raise ValueError(f"Local override targets unknown strand_id: {oid}")
        if not isinstance(ov, dict):
            raise TypeError(f"overrides[{oid}] must be a dictionary")

    out = dict(recipe)
    out["schema"] = 1
    out["params"] = params
    out["palette"] = {k: list(v) for k, v in palette.items()}
    return out


def load_recipe(path: Path) -> dict[str, Any]:
    """Load and strictly validate a HairRecipe JSON file."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return validate_recipe(raw)


def save_recipe(recipe: dict[str, Any], path: Path) -> Path:
    """Validate and save a deterministic UTF-8 HairRecipe JSON file."""
    clean = validate_recipe(recipe)
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps(clean, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return p
