"""Generic HairRecipe evaluator: anatomical anchors, Y-split forks, tie bands, 3-level LOD."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from recipe import validate_recipe
from skull_fit import (
    SkullFrame,
    build_inner_cap,
    clear_curve_outside_body,
    clear_curve_outside_face,
    push_outside_face,
    skull_point,
)
from strand_loft import (
    StrandSpec,
    VertexOwnership,
    assemble_mesh,
    loft_strand,
    sample_adaptive_curve,
    width_envelope,
)


def _eval_one_tie(ta: dict[str, Any], skull: SkullFrame, part_x: float) -> np.ndarray:
    p = skull_point(
        skull,
        float(ta["az"]),
        float(ta["el"]),
        loft=float(ta["loft"]),
        part_x=part_x,
    )
    p[0] += float(ta.get("dx", 0.0))
    p[1] += float(ta.get("dy", 0.0))
    p[2] += float(ta.get("dz", 0.0))
    return p


def _eval_tie_anchors(
    recipe: dict[str, Any], skull: SkullFrame, part_x: float
) -> dict[str, np.ndarray]:
    out: dict[str, np.ndarray] = {}
    ta = recipe.get("tie_anchor")
    if ta:
        out["default"] = _eval_one_tie(ta, skull, part_x)
    for tname, tspec in (recipe.get("tie_anchors") or {}).items():
        out[str(tname)] = _eval_one_tie(tspec, skull, part_x)
    return out


def _eval_guide_point(
    pt: dict[str, Any],
    skull: SkullFrame,
    params: dict[str, float],
    tie_map: dict[str, np.ndarray],
) -> np.ndarray:
    mode = pt.get("mode", "skull")
    part_x = params["part_offset_m"]
    conv = params["crown_convergence"]
    sv = params["side_volume"]
    fl = params["side_flare"]

    if mode == "skull":
        loft = params["crown_loft_m"] + float(pt.get("loft_delta", 0.0))
        p = skull_point(
            skull, float(pt["az"]), float(pt["el"]), loft=loft, part_x=part_x
        )
        if pt.get("crown_root", False):
            # VRoid-style decoupled crown convergence along part_x
            w = 0.25 + 0.55 * conv
            p[0] = (1.0 - w) * p[0] + w * part_x
            p[1] += float(pt.get("part_y", 0.0)) * params["part_length"]
        p[0] += float(pt.get("dx", 0.0)) * (sv if pt.get("scale_sv") else 1.0)
        p[1] += float(pt.get("dy", 0.0))
        p[2] += float(pt.get("dz", 0.0))
        if pt.get("flare_x"):
            p[0] += float(pt["flare_x"]) * fl
    elif mode == "abs_rel":
        # Anchored to anatomical Face landmarks: center / brow / eye / chin
        ref_z = {
            "center": float(skull.center[2]),
            "brow": skull.brow_z,
            "eye": skull.eye_z,
            "chin": skull.chin_z,
        }[pt.get("z_ref", "center")]
        x = float(pt.get("x", 0.0)) * (sv if pt.get("scale_sv") else 1.0)
        x += float(pt.get("flare_x", 0.0)) * fl
        y = float(pt.get("y", 0.0))
        if pt.get("y_ref") == "forehead":
            y += skull.forehead_y
        z = ref_z + float(pt.get("z_off", 0.0))
        p = np.array([x, y, z], dtype=np.float64)
    else:  # tie_rel (ponytail / twin-tail / bun coordinates relative to named tie anchor)
        tkey = str(pt.get("tie", "default"))
        if tkey not in tie_map:
            raise ValueError(f"tie_rel point requires tie anchor {tkey!r}")
        p = tie_map[tkey] + np.array(
            [
                float(pt.get("dx", 0.0)),
                float(pt.get("dy", 0.0)),
                float(pt.get("dz", 0.0)),
            ],
            dtype=np.float64,
        )

    if pt.get("push_face", False):
        p = push_outside_face(
            p,
            skull,
            min_clearance=float(pt.get("clearance", 0.0055)),
            clear_ears=bool(pt.get("clear_ears", True)),
        )
    return p


def _build_fork_spec(
    parent: StrandSpec,
    parent_curve: np.ndarray,
    parent_arc_u: np.ndarray,
    fk: dict[str, Any],
    skull: SkullFrame,
) -> StrandSpec:
    """Create a C1 tangent-continuous Y-split child sub-tip branching smoothly off parent."""
    su = float(fk["split_u"])
    idx = int(np.clip(np.searchsorted(parent_arc_u, su), 1, len(parent_curve) - 2))
    p0 = parent_curve[idx].copy()
    tan = (
        parent_curve[min(idx + 1, len(parent_curve) - 1)]
        - parent_curve[max(idx - 1, 0)]
    )
    tlen = float(np.linalg.norm(tan))
    tan = tan / tlen if tlen > 1e-7 else np.array([0.0, 0.0, -1.0])
    rad = p0 - skull.center
    rlen = float(np.linalg.norm(rad))
    out = rad / rlen if rlen > 1e-6 else np.array([0.0, 1.0, 0.0])
    out = out - float(np.dot(out, tan)) * tan
    out /= max(float(np.linalg.norm(out)), 1e-9)
    side = np.cross(tan, out)
    side /= max(float(np.linalg.norm(side)), 1e-9)

    # Remaining length of parent from split point to tip
    rem = float(np.linalg.norm(parent_curve[-1] - p0))
    flen = max(0.025, rem * float(fk.get("length_ratio", 0.92)))
    splay = float(fk.get("splay_side_m", 0.016))
    lift = float(fk.get("splay_out_m", 0.006))
    drop_z = float(fk.get("drop_z_m", 0.0))

    # C1 takeoff: p0 -> p1 stays tangent to parent, then curves gracefully outward to tip p3
    p1 = p0 + tan * (0.28 * flen) + side * (0.18 * splay) + out * (0.25 * lift)
    p2 = p0 + tan * (0.66 * flen) + side * (0.62 * splay) + out * (0.70 * lift)
    p3 = p0 + tan * flen + side * splay + out * lift + np.array([0.0, 0.0, drop_z])

    env_at_split = width_envelope(su, parent.taper_root, parent.taper_tip_power)
    w_child = max(
        0.0045, parent.width_m * env_at_split * float(fk.get("width_ratio", 0.56))
    )
    th_child = max(
        0.0032,
        parent.thickness_m
        * max(0.25, env_at_split)
        * float(fk.get("thick_ratio", 0.72)),
    )
    return StrandSpec(
        points=np.vstack([p0, p1, p2, p3]),
        width_m=w_child,
        thickness_m=th_child,
        uv_band=int(fk.get("uv_band", parent.uv_band)),
        taper_root=0.88,
        taper_tip_power=float(fk.get("taper_tip_power", 0.95)),
        roll_deg=parent.roll_deg + float(fk.get("roll_delta", 0.0)),
        normal_blend=parent.normal_blend,
        samples=int(fk.get("samples", 12)),
        profile="lens",
        strand_id=str(fk["fork_id"]),
        region=parent.region,
        tier="accent",
        dynamic_group=parent.dynamic_group,
        align_u_weight=parent.align_u_weight,
        outline_interior_weight=parent.outline_interior_weight,
        adaptive_weight=parent.adaptive_weight,
        start_u_uv=su,
    )


def _build_tie_band_mesh(
    tb: dict[str, Any], tie_pos: np.ndarray, skull_center: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Generate a closed sculpted hair-tie / ribbon ring wrapping the ponytail necking."""
    axis = np.asarray(tb.get("axis", [0.6, 0.5, -0.6]), dtype=np.float64)
    axis /= max(float(np.linalg.norm(axis)), 1e-9)
    fb = np.array([0.0, 0.0, 1.0]) if abs(axis[2]) < 0.8 else np.array([1.0, 0.0, 0.0])
    u_vec = np.cross(axis, fb)
    u_vec /= max(float(np.linalg.norm(u_vec)), 1e-9)
    v_vec = np.cross(axis, u_vec)

    center = tie_pos + np.asarray(tb.get("offset", [0.0, 0.0, 0.0]), dtype=np.float64)
    r_major = float(tb.get("radius_m", 0.026))
    r_minor = float(tb.get("tube_m", 0.0068))
    n_seg, n_tube = 20, 8
    verts, uvs, tris = [], [], []
    for i in range(n_seg):
        th = 2.0 * math.pi * i / n_seg
        ring_dir = math.cos(th) * u_vec + math.sin(th) * v_vec
        ring_c = center + ring_dir * r_major
        for j in range(n_tube):
            ph = 2.0 * math.pi * j / n_tube
            pt = ring_c + (math.cos(ph) * ring_dir + math.sin(ph) * axis) * r_minor
            verts.append(pt)
            uvs.append((0.15 + 0.70 * (i / n_seg), 0.80 + 0.14 * (j / n_tube)))
    for i in range(n_seg):
        ni = (i + 1) % n_seg
        for j in range(n_tube):
            nj = (j + 1) % n_tube
            a, b = i * n_tube + j, ni * n_tube + j
            c, d = ni * n_tube + nj, i * n_tube + nj
            tris.append((a, b, c))
            tris.append((a, c, d))

    pos = np.asarray(verts, dtype=np.float64)
    uv0 = np.asarray(uvs, dtype=np.float64)
    tri_arr = np.asarray(tris, dtype=np.int32)
    # Outward winding check relative to tie_pos
    t0, t1, t2 = pos[tri_arr[:, 0]], pos[tri_arr[:, 1]], pos[tri_arr[:, 2]]
    fn = np.cross(t1 - t0, t2 - t0)
    if float(np.dot(fn[0], pos[tri_arr[0, 0]] - tie_pos)) < 0.0:
        tri_arr = tri_arr[:, [0, 2, 1]]
        fn = -fn
    nrm = np.zeros_like(pos)
    for c in range(3):
        np.add.at(nrm, tri_arr[:, c], fn)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
    out_n = pos - skull_center
    out_n /= np.maximum(np.linalg.norm(out_n, axis=1, keepdims=True), 1e-9)
    return pos, nrm, uv0, 0.5 * nrm + 0.5 * out_n, tri_arr


def _strand_arc_u_per_vertex(
    n_verts: int, arc_u: np.ndarray, profile_len: int, start_u: float = 0.0
) -> np.ndarray:
    """True monotonic [start_u, 1] per-vertex strand arc-length u for smooth bone weights."""
    out = np.empty(n_verts, dtype=np.float64)
    out[0] = start_u
    n_rings = len(arc_u) - 1
    for k in range(n_rings):
        val = start_u + (1.0 - start_u) * float(arc_u[k])
        out[1 + k * profile_len : 1 + (k + 1) * profile_len] = val
    out[-1] = 1.0
    return out


def evaluate_recipe(
    recipe: dict[str, Any],
    skull: SkullFrame,
    *,
    body_points: np.ndarray | None = None,
    lod_level: int = 0,
) -> tuple[
    np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, VertexOwnership, dict
]:
    """Evaluate a HairRecipe at LOD 0 (Near), 1 (Mid), or 2 (Far) with full vertex ownership."""
    if lod_level not in (0, 1, 2):
        raise ValueError(f"lod_level must be 0, 1, or 2 (got {lod_level})")
    clean = validate_recipe(recipe)
    params = clean["params"]
    overrides = clean.get("overrides", {})
    tie_map = _eval_tie_anchors(clean, skull, params["part_offset_m"])

    # Volume-preserving LOD rules
    allowed_tiers = {
        0: {"hero", "secondary", "inner", "accent"},
        1: {"hero", "secondary", "inner"},
        2: {"hero"},
    }[lod_level]
    sample_scale = {0: 1.0, 1: 0.70, 2: 0.48}[lod_level]
    width_boost = {0: 1.0, 1: 1.04, 2: 1.18}[lod_level]

    cap = build_inner_cap(
        skull,
        params["crown_loft_m"],
        params["part_offset_m"],
        bright_min_el=float(clean.get("cap_bright_min_el", 22.0)),
    )
    parts = [cap]
    own_ids = ["inner_cap"] * len(cap[0])
    own_reg = ["back"] * len(cap[0])
    own_tier = ["inner"] * len(cap[0])
    own_dyn = ["fixed"] * len(cap[0])
    own_u = [cap[2][:, 0].copy()]
    strand_count = 0
    fork_count = 0

    for st in clean["strands"]:
        sid = st["strand_id"]
        ov = overrides.get(sid, {})
        if not ov.get("enabled", True):
            continue
        tier = st.get("tier", "hero")
        if tier not in allowed_tiers:
            continue

        pts = np.vstack(
            [_eval_guide_point(p, skull, params, tie_map) for p in st["points"]]
        )
        # Apply non-destructive per-strand local translation override if provided
        if any(k in ov for k in ("dx", "dy", "dz")):
            delta = np.array(
                [
                    float(ov.get("dx", 0.0)),
                    float(ov.get("dy", 0.0)),
                    float(ov.get("dz", 0.0)),
                ]
            )
            # Ramp smoothly from root (0) -> tip (1) so roots stay anchored!
            ramp = np.linspace(0.0, 1.0, len(pts))[:, None]
            pts = pts + ramp * delta[None, :]

        prof = "lens" if lod_level >= 1 else st.get("profile", "bevel")
        n_samp = max(7, round(int(st.get("samples", 18)) * sample_scale))
        spec = StrandSpec(
            points=pts,
            width_m=float(st["width_m"])
            * float(ov.get("width_scale", 1.0))
            * width_boost
            * (params["side_volume"] if st.get("scale_width_sv", True) else 1.0),
            thickness_m=float(st["thickness_m"])
            * float(ov.get("thickness_scale", 1.0))
            * params["ridge_depth"],
            uv_band=int(st.get("uv_band", 1)),
            taper_root=float(st.get("taper_root", 0.38)),
            taper_tip_power=float(st.get("taper_tip_power", 0.90)),
            roll_deg=float(st.get("roll_deg", 0.0)) + float(ov.get("roll_delta", 0.0)),
            normal_blend=float(st.get("normal_blend", params["normal_sphere_blend"])),
            samples=n_samp,
            profile=prof,
            strand_id=sid,
            region=st.get("region", "back"),
            tier=tier,
            dynamic_group=st.get("dynamic_group", "fixed"),
            align_u_weight=float(
                st.get("align_u_weight", params["group_highlight_align"])
            ),
            outline_interior_weight=params["interior_outline_weight"],
            adaptive_weight=params["adaptive_curvature_weight"],
        )

        raw_curve, arc_u = sample_adaptive_curve(
            spec.points, spec.samples, spec.adaptive_weight
        )
        clear_ear = bool(st.get("clear_ears", spec.uv_band != 3))
        min_cl = float(st.get("min_clearance", 0.0050 if spec.uv_band != 3 else 0.0030))
        safe_curve = clear_curve_outside_face(
            raw_curve,
            skull,
            spec.thickness_m,
            min_clearance=min_cl,
            clear_ears=clear_ear,
        )
        if spec.region == "tail" or st.get("clear_body", False):
            safe_curve = clear_curve_outside_body(
                safe_curve, body_points, spec.thickness_m, min_clearance=0.010
            )
        part = loft_strand(
            spec, skull.center, curve_override=safe_curve, arc_u_override=arc_u
        )
        parts.append(part)
        nv = len(part[0])
        plen = 6 if prof == "lens" else 8
        own_ids.extend([sid] * nv)
        own_reg.extend([spec.region] * nv)
        own_tier.extend([spec.tier] * nv)
        own_dyn.extend([spec.dynamic_group] * nv)
        own_u.append(_strand_arc_u_per_vertex(nv, arc_u, plen, 0.0))
        strand_count += 1

        # Y-Split forked child tips (LOD 0 only — dropped cleanly at Mid/Far LOD!)
        if lod_level == 0:
            for fk in st.get("forks", []):
                fid = str(fk["fork_id"])
                fov = overrides.get(fid, {})
                if not fov.get("enabled", True):
                    continue
                fspec = _build_fork_spec(spec, safe_curve, arc_u, fk, skull)
                fc, fu = sample_adaptive_curve(
                    fspec.points, fspec.samples, fspec.adaptive_weight
                )
                fc = clear_curve_outside_face(
                    fc,
                    skull,
                    fspec.thickness_m,
                    min_clearance=0.0050,
                    clear_ears=clear_ear,
                )
                if fspec.region == "tail":
                    fc = clear_curve_outside_body(
                        fc, body_points, fspec.thickness_m, min_clearance=0.010
                    )
                fpart = loft_strand(
                    fspec, skull.center, curve_override=fc, arc_u_override=fu
                )
                parts.append(fpart)
                fnv = len(fpart[0])
                own_ids.extend([fid] * fnv)
                own_reg.extend([fspec.region] * fnv)
                own_tier.extend([fspec.tier] * fnv)
                own_dyn.extend([fspec.dynamic_group] * fnv)
                own_u.append(_strand_arc_u_per_vertex(fnv, fu, 6, fspec.start_u_uv))
                fork_count += 1

    # Optional sculpted hair-tie rings (single ponytail or multi-tie twin tails / buns)
    for tb in clean.get("tie_bands", []):
        tkey = str(tb.get("tie", "default"))
        if tkey not in tie_map:
            continue
        tb_part = _build_tie_band_mesh(tb, tie_map[tkey], skull.center)
        parts.append(tb_part)
        tnv = len(tb_part[0])
        tname = str(tb.get("band_id", "tie_band"))
        own_ids.extend([tname] * tnv)
        own_reg.extend(["tie"] * tnv)
        own_tier.extend(["hero"] * tnv)
        own_dyn.extend(["fixed"] * tnv)
        own_u.append(np.zeros(tnv, dtype=np.float64))

    pos, nrm, uv0, _, tris = assemble_mesh(parts)
    geo_nrm = np.vstack([p[3] for p in parts])
    ownership = VertexOwnership(
        strand_ids=tuple(own_ids),
        regions=tuple(own_reg),
        tiers=tuple(own_tier),
        dynamic_groups=tuple(own_dyn),
        u_coords=np.concatenate(own_u),
    )
    info = {
        "style_id": clean["style_id"],
        "lod_level": lod_level,
        "primary_strand_count": strand_count,
        "fork_count": fork_count,
        "total_lock_count": strand_count + fork_count,
    }
    return pos, nrm, uv0, geo_nrm, tris, ownership, info
