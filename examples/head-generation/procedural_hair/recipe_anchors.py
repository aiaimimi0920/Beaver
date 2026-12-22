"""Shared anatomical anchor builders for declarative HairRecipe JSON files."""

from __future__ import annotations

from typing import Any


def sk(
    az: float,
    el: float,
    loft_delta: float = 0.0,
    *,
    dx: float = 0.0,
    dy: float = 0.0,
    dz: float = 0.0,
    crown_root: bool = False,
    part_y: float = 0.0,
    push_face: bool = True,
    clear_ears: bool = True,
    clearance: float = 0.0055,
    scale_sv: bool = False,
    flare_x: float = 0.0,
) -> dict[str, Any]:
    """Create a skull-surface spherical anchor point (azimuth/elevation in degrees)."""
    pt: dict[str, Any] = {"mode": "skull", "az": az, "el": el, "loft_delta": loft_delta}
    if dx:
        pt["dx"] = dx
    if dy:
        pt["dy"] = dy
    if dz:
        pt["dz"] = dz
    if crown_root:
        pt["crown_root"] = True
    if part_y:
        pt["part_y"] = part_y
    if push_face:
        pt["push_face"] = True
        pt["clearance"] = clearance
        pt["clear_ears"] = clear_ears
    if scale_sv:
        pt["scale_sv"] = True
    if flare_x:
        pt["flare_x"] = flare_x
    return pt


def abs_pt(
    x: float,
    y: float,
    z_ref: str,
    z_off: float,
    *,
    y_ref: str = "",
    push_face: bool = True,
    clear_ears: bool = True,
    clearance: float = 0.007,
    scale_sv: bool = True,
    flare_x: float = 0.0,
) -> dict[str, Any]:
    """Create an anatomical landmark-relative Cartesian anchor point."""
    pt: dict[str, Any] = {
        "mode": "abs_rel",
        "x": x,
        "y": y,
        "z_ref": z_ref,
        "z_off": z_off,
        "scale_sv": scale_sv,
    }
    if y_ref:
        pt["y_ref"] = y_ref
    if push_face:
        pt["push_face"] = True
        pt["clearance"] = clearance
        pt["clear_ears"] = clear_ears
    if flare_x:
        pt["flare_x"] = flare_x
    return pt


def tie_pt(
    dx: float = 0.0, dy: float = 0.0, dz: float = 0.0, *, tie: str = ""
) -> dict[str, Any]:
    """Create an anchor offset relative to recipe.tie_anchor or tie_anchors[tie]."""
    pt: dict[str, Any] = {"mode": "tie_rel", "dx": dx, "dy": dy, "dz": dz}
    if tie:
        pt["tie"] = tie
    return pt
