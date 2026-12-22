"""3D sculpted anime hair lofting: curvature-adaptive sampling, parallel-transport frames,
multi-profile ribbons, group-aligned angel-ring UV, UV2_OCT outlines, and vertex ownership."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class StrandSpec:
    """One procedural 3D hair lock defined by control points, profile, and metadata."""

    points: np.ndarray  # (K, 3) guide control points (root -> tip)
    width_m: float  # peak half-width at mid-upper strand
    thickness_m: float  # peak center-ridge thickness
    uv_band: int  # 0=bangs, 1=crown/back primary, 2=layered/flared, 3=inner/tie
    taper_root: float = 0.45  # width multiplier at root
    taper_tip_power: float = 0.65  # tip taper exponent
    roll_deg: float = 0.0  # cross-section twist bias around tangent
    normal_blend: float = 0.56  # weight of cranial spherical normal vs strand geometry
    samples: int = 18  # longitudinal rings along curve
    profile: str = "bevel"  # "bevel" (8-pt), "lens" (6-pt), "ridge" (8-pt hero crest)
    strand_id: str = ""  # stable ID for recipe overrides, LOD, and Schema 3 dynamics
    region: str = "back"  # bangs | left_side | right_side | back | tail | tie | ahoge
    tier: str = "hero"  # hero | secondary | inner | accent
    dynamic_group: str = "fixed"  # dynamic bone-chain ownership key
    align_u_weight: float = (
        0.0  # blend toward shared cranial latitude UV.u (angel ring!)
    )
    outline_interior_weight: float = (
        0.28  # lower = cleaner interior, crisp outer contour
    )
    adaptive_weight: float = 0.62  # curvature-adaptive ring allocation weight [0, 0.9]
    start_u_uv: float = 0.0  # starting UV.u (nonzero for Y-split forked child tips!)


@dataclass(frozen=True)
class VertexOwnership:
    """Per-vertex provenance enabling automatic LOD filtering and Schema 3 dynamics."""

    strand_ids: tuple[str, ...]
    regions: tuple[str, ...]
    tiers: tuple[str, ...]
    dynamic_groups: tuple[str, ...]
    u_coords: np.ndarray  # (V,) normalized [0, 1] root -> tip coordinate along lock


# Closed sculpted anime cross-sections: (side_frac, out_frac, v_local)
_PROFILES: dict[str, tuple[tuple[float, float, float], ...]] = {
    "bevel": (
        (-1.00, -0.16, 0.03),
        (-0.70, +0.34, 0.17),
        (-0.34, +0.78, 0.34),
        (0.00, +1.00, 0.50),
        (+0.34, +0.78, 0.66),
        (+0.70, +0.34, 0.83),
        (+1.00, -0.16, 0.97),
        (0.00, -0.36, 0.50),
    ),
    "ridge": (
        (-1.00, -0.12, 0.04),
        (-0.66, +0.28, 0.18),
        (-0.28, +0.72, 0.36),
        (0.00, +1.12, 0.50),
        (+0.28, +0.72, 0.64),
        (+0.66, +0.28, 0.82),
        (+1.00, -0.12, 0.96),
        (0.00, -0.38, 0.50),
    ),
    "lens": (
        (-1.00, -0.06, 0.05),
        (-0.56, +0.58, 0.25),
        (0.00, +1.00, 0.50),
        (+0.56, +0.58, 0.75),
        (+1.00, -0.06, 0.95),
        (0.00, -0.32, 0.50),
    ),
}
_PROFILE_CREST_QUAD = {"bevel": 6, "ridge": 6, "lens": 4}
_UV_BANDS = (
    (0.02, 0.23),  # 0: bangs & front face-framing locks
    (0.26, 0.49),  # 1: primary crown & back volumetric locks
    (0.52, 0.74),  # 2: secondary layered & outward-flared wisps
    (0.77, 0.98),  # 3: inner scalp cap, deep shadowed nape, & hair tie
)


def oct_encode(normals: np.ndarray) -> np.ndarray:
    """Encode unit 3D normals into [0, 1]^2 matching npr_math.gdshaderinc npr_oct_decode."""
    n = np.asarray(normals, dtype=np.float64)
    n = n / np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-9)
    l1 = np.abs(n[..., 0]) + np.abs(n[..., 1]) + np.abs(n[..., 2])
    p = n[..., :2] / np.maximum(l1[..., None], 1e-9)
    neg = n[..., 2] < 0.0
    if np.any(neg):
        px, py = p[neg, 0].copy(), p[neg, 1].copy()
        p[neg, 0] = (1.0 - np.abs(py)) * np.where(px >= 0.0, 1.0, -1.0)
        p[neg, 1] = (1.0 - np.abs(px)) * np.where(py >= 0.0, 1.0, -1.0)
    return np.clip(p * 0.5 + 0.5, 0.0, 1.0)


def oct_decode(uv2: np.ndarray) -> np.ndarray:
    """Exact CPU mirror of npr_math.gdshaderinc npr_oct_decode for verification."""
    e = np.asarray(uv2, dtype=np.float64) * 2.0 - 1.0
    z = 1.0 - np.abs(e[..., 0]) - np.abs(e[..., 1])
    x, y = e[..., 0].copy(), e[..., 1].copy()
    neg = z < 0.0
    if np.any(neg):
        ox, oy = x[neg].copy(), y[neg].copy()
        x[neg] = (1.0 - np.abs(oy)) * np.where(ox >= 0.0, 1.0, -1.0)
        y[neg] = (1.0 - np.abs(ox)) * np.where(oy >= 0.0, 1.0, -1.0)
    v = np.stack([x, y, z], axis=-1)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def sample_catmull_rom(points: np.ndarray, n_samples: int) -> np.ndarray:
    """Evaluate a smooth Catmull-Rom spline uniformly through control points."""
    pts = np.asarray(points, dtype=np.float64)
    if len(pts) < 2:
        raise ValueError("Strand requires at least 2 control points")
    p_start = 2.0 * pts[0] - pts[1]
    p_end = 2.0 * pts[-1] - pts[-2]
    ext = np.vstack([p_start[None, :], pts, p_end[None, :]])
    n_seg = len(pts) - 1
    out = np.zeros((n_samples, 3), dtype=np.float64)
    for k in range(n_samples):
        u_global = k / (n_samples - 1) * n_seg
        seg = min(n_seg - 1, int(u_global))
        t = u_global - seg
        p0, p1, p2, p3 = ext[seg], ext[seg + 1], ext[seg + 2], ext[seg + 3]
        t2, t3 = t * t, t * t * t
        out[k] = 0.5 * (
            (2.0 * p1)
            + (-p0 + p2) * t
            + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
            + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
        )
    return out


def sample_adaptive_curve(
    points: np.ndarray, n_samples: int, curvature_weight: float = 0.62
) -> tuple[np.ndarray, np.ndarray]:
    """Curvature-adaptive arc-length resampling concentrating rings at sharp hair bends.

    Returns (sampled_points (n_samples, 3), arc_u (n_samples,) in [0, 1]).
    """
    dense_n = max(48, n_samples * 4)
    dense = sample_catmull_rom(points, dense_n)
    seg = dense[1:] - dense[:-1]
    ds = np.linalg.norm(seg, axis=1)
    total_len = float(ds.sum())
    if total_len < 1e-9:
        return dense[:n_samples], np.linspace(0.0, 1.0, n_samples)

    arc = np.concatenate([[0.0], np.cumsum(ds) / total_len])
    if curvature_weight <= 1e-4:
        targets = np.linspace(0.0, 1.0, n_samples)
    else:
        tdir = seg / np.maximum(ds[:, None], 1e-9)
        # Discrete turning angle between adjacent dense segments
        turn = np.zeros(len(ds), dtype=np.float64)
        if len(ds) > 1:
            dots = np.clip(np.einsum("ij,ij->i", tdir[:-1], tdir[1:]), -1.0, 1.0)
            angles = np.arccos(dots)
            turn[:-1] += 0.5 * angles
            turn[1:] += 0.5 * angles
        # Density = uniform arc length + curvature weight (normalized so integral=1)
        w_arc = ds / total_len
        turn_sum = float(turn.sum())
        w_curv = turn / turn_sum if turn_sum > 1e-6 else w_arc
        density = (1.0 - curvature_weight) * w_arc + curvature_weight * w_curv
        cdf = np.concatenate([[0.0], np.cumsum(density)])
        cdf /= max(float(cdf[-1]), 1e-9)
        targets = np.interp(np.linspace(0.0, 1.0, n_samples), cdf, arc)

    out = np.column_stack([np.interp(targets, arc, dense[:, c]) for c in range(3)])
    return out, targets


def _parallel_transport_frames(
    curve: np.ndarray, skull_center: np.ndarray, roll_deg: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Bishop parallel-transport frames with gentle cranial outward stabilization (zero flips)."""
    n = len(curve)
    tangents = np.zeros((n, 3), dtype=np.float64)
    tangents[0] = curve[1] - curve[0]
    tangents[-1] = curve[-1] - curve[-2]
    if n > 2:
        tangents[1:-1] = curve[2:] - curve[:-2]
    tangents /= np.maximum(np.linalg.norm(tangents, axis=1, keepdims=True), 1e-9)

    sides = np.zeros((n, 3), dtype=np.float64)
    outs = np.zeros((n, 3), dtype=np.float64)
    roll = math.radians(roll_deg)
    cr, sr = math.cos(roll), math.sin(roll)

    # Initialize outward frame from cranial radial at root
    t0 = tangents[0]
    rad0 = curve[0] - skull_center
    rlen0 = float(np.linalg.norm(rad0))
    ref0 = rad0 / rlen0 if rlen0 > 1e-6 else np.array([0.0, -1.0, 0.0])
    out = ref0 - float(np.dot(ref0, t0)) * t0
    if float(np.linalg.norm(out)) < 1e-5:
        fb = (
            np.array([1.0, 0.0, 0.0]) if abs(t0[0]) < 0.8 else np.array([0.0, 1.0, 0.0])
        )
        out = np.cross(t0, fb)
    out /= max(float(np.linalg.norm(out)), 1e-9)

    for k in range(n):
        t = tangents[k]
        if k > 0:
            # Parallel-transport previous outward vector across minimal rotation t_prev -> t
            tp = tangents[k - 1]
            axis = np.cross(tp, t)
            sin_a = float(np.linalg.norm(axis))
            cos_a = float(np.clip(np.dot(tp, t), -1.0, 1.0))
            if sin_a > 1e-7:
                ax = axis / sin_a
                # Rodrigues rotation of `out` around `ax` by angle atan2(sin_a, cos_a)
                out = (
                    out * cos_a
                    + np.cross(ax, out) * sin_a
                    + ax * float(np.dot(ax, out)) * (1.0 - cos_a)
                )
            # Soft cranial outward re-centering so long curved ribbons face outward gracefully
            rad = curve[k] - skull_center
            rlen = float(np.linalg.norm(rad))
            if rlen > 1e-6:
                rdir = rad / rlen
                r_perp = rdir - float(np.dot(rdir, t)) * t
                rplen = float(np.linalg.norm(r_perp))
                if rplen > 0.25:
                    out = 0.82 * out + 0.18 * (r_perp / rplen)
            out = out - float(np.dot(out, t)) * t
            out /= max(float(np.linalg.norm(out)), 1e-9)

        side = np.cross(t, out)
        side /= max(float(np.linalg.norm(side)), 1e-9)
        outs[k] = cr * out + sr * side
        sides[k] = -sr * out + cr * side
    return tangents, sides, outs


def width_envelope(u: float, taper_root: float, tip_power: float) -> float:
    """Continuous crown-to-tip ribbon width matching spherical crown circumference -> sharp tip."""
    if u <= 0.0:
        return taper_root
    if u >= 1.0:
        return 0.0
    if u < 0.34:
        t = u / 0.34
        return taper_root + (1.0 - taper_root) * (t * t * (3.0 - 2.0 * t))
    if u < 0.48:
        return 1.0 + 0.03 * math.sin(math.pi * (u - 0.34) / 0.14)
    tip_u = (u - 0.48) / 0.52
    return max(0.0, (1.0 - tip_u * tip_u * (1.25 - 0.25 * tip_u)) ** tip_power)


def _cranial_uv_u(point: np.ndarray, skull_center: np.ndarray) -> float:
    """Map world point to a shared head-space elevation UV.u in [0, 1] for continuous angel ring."""
    rel = point - skull_center
    rlen = float(np.linalg.norm(rel))
    if rlen < 1e-6:
        return 0.5
    elev_deg = math.degrees(math.asin(max(-1.0, min(1.0, float(rel[2]) / rlen))))
    # Crown apex (+90 deg) -> u=0.02, equator (0 deg) -> u=0.45, lower nape (-70 deg) -> u=0.96
    return float(np.clip((90.0 - elev_deg) / 168.0, 0.02, 0.98))


def loft_strand(
    spec: StrandSpec,
    skull_center: np.ndarray,
    *,
    curve_override: np.ndarray | None = None,
    arc_u_override: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Loft one closed 3D anime hair lock.

    Returns (positions, shading_normals, uv0, outline_normals, triangles).
    """
    if curve_override is not None:
        curve = np.asarray(curve_override, dtype=np.float64)
        arc_u = (
            np.asarray(arc_u_override, dtype=np.float64)
            if arc_u_override is not None
            else np.linspace(0.0, 1.0, len(curve))
        )
    else:
        curve, arc_u = sample_adaptive_curve(
            spec.points, spec.samples, spec.adaptive_weight
        )

    _, sides, outs = _parallel_transport_frames(curve, skull_center, spec.roll_deg)
    profile = _PROFILES.get(spec.profile, _PROFILES["bevel"])
    n_rings = len(curve) - 1
    n_prof = len(profile)
    v_lo, v_hi = _UV_BANDS[spec.uv_band]
    align_w = (
        spec.align_u_weight if spec.region not in ("tail", "tie", "ahoge") else 0.0
    )

    def _uv_u(u_local: float, pt: np.ndarray) -> float:
        u_eff = spec.start_u_uv + (1.0 - spec.start_u_uv) * u_local
        if align_w > 1e-4:
            u_lat = _cranial_uv_u(pt, skull_center)
            return float(np.clip((1.0 - align_w) * u_eff + align_w * u_lat, 0.0, 1.0))
        return float(np.clip(u_eff, 0.0, 1.0))

    verts: list[np.ndarray] = []
    uvs: list[tuple[float, float]] = []
    root_pt = curve[0] - outs[0] * (0.14 * spec.thickness_m)
    verts.append(root_pt)
    uvs.append((_uv_u(0.0, root_pt), 0.5 * (v_lo + v_hi)))

    for k in range(n_rings):
        u_loc = float(arc_u[k])
        env = width_envelope(u_loc, spec.taper_root, spec.taper_tip_power)
        w = spec.width_m * env
        th = spec.thickness_m * max(0.18 * env, env**0.85)
        u_tex = _uv_u(u_loc, curve[k])
        for sf, of, v_loc in profile:
            verts.append(curve[k] + sides[k] * (sf * w) + outs[k] * (of * th))
            uvs.append((u_tex, v_lo + (v_hi - v_lo) * v_loc))

    tip_apex = len(verts)
    verts.append(curve[-1])
    uvs.append((_uv_u(1.0, curve[-1]), 0.5 * (v_lo + v_hi)))

    tris: list[tuple[int, int, int]] = []
    for p in range(n_prof):
        np_ = (p + 1) % n_prof
        tris.append((0, 1 + np_, 1 + p))
    for k in range(n_rings - 1):
        r0, r1 = 1 + k * n_prof, 1 + (k + 1) * n_prof
        for p in range(n_prof):
            np_ = (p + 1) % n_prof
            a, b, c, d = r0 + p, r0 + np_, r1 + np_, r1 + p
            tris.append((a, b, c))
            tris.append((a, c, d))
    rlast = 1 + (n_rings - 1) * n_prof
    for p in range(n_prof):
        np_ = (p + 1) % n_prof
        tris.append((rlast + p, rlast + np_, tip_apex))

    pos = np.asarray(verts, dtype=np.float64)
    uv0 = np.asarray(uvs, dtype=np.float64)
    tri_arr = np.asarray(tris, dtype=np.int32)

    crest_off = _PROFILE_CREST_QUAD.get(spec.profile, 6)
    st = tri_arr[n_prof + crest_off]
    fn0 = np.cross(pos[st[1]] - pos[st[0]], pos[st[2]] - pos[st[0]])
    if float(np.dot(fn0, outs[0])) < 0.0:
        tri_arr = tri_arr[:, [0, 2, 1]]

    geo_nrm = np.zeros_like(pos)
    t0, t1, t2 = pos[tri_arr[:, 0]], pos[tri_arr[:, 1]], pos[tri_arr[:, 2]]
    f_nrm = np.cross(t1 - t0, t2 - t0)
    for corner in range(3):
        np.add.at(geo_nrm, tri_arr[:, corner], f_nrm)
    geo_nrm /= np.maximum(np.linalg.norm(geo_nrm, axis=1, keepdims=True), 1e-9)

    sphere_nrm = pos - skull_center
    sphere_nrm /= np.maximum(np.linalg.norm(sphere_nrm, axis=1, keepdims=True), 1e-9)
    shade_nrm = (1.0 - spec.normal_blend) * geo_nrm + spec.normal_blend * sphere_nrm
    back_offset = n_prof - 1
    for k in range(n_rings):
        shade_nrm[1 + k * n_prof + back_offset] = geo_nrm[1 + k * n_prof + back_offset]
    shade_nrm /= np.maximum(np.linalg.norm(shade_nrm, axis=1, keepdims=True), 1e-9)

    # Differentiated outer silhouette vs selective interior UV2_OCT outline normals
    u_v = uv0[:, 0]
    if spec.tier == "hero":
        w_sphere = np.clip(0.70 - 0.30 * u_v, 0.38, 0.72)
    elif spec.tier == "accent":
        w_sphere = np.clip(0.56 - 0.24 * u_v, 0.30, 0.58)
    else:
        # Secondary/inner layers stay smoother along interior seams unless interior_outline_weight raised
        base_s = 0.88 - 0.26 * spec.outline_interior_weight
        w_sphere = np.clip(base_s - 0.24 * u_v, 0.48, 0.90)
    outline_nrm = w_sphere[:, None] * sphere_nrm + (1.0 - w_sphere[:, None]) * geo_nrm
    outline_nrm /= np.maximum(np.linalg.norm(outline_nrm, axis=1, keepdims=True), 1e-9)

    return pos, shade_nrm, uv0, outline_nrm, tri_arr


def assemble_mesh(
    parts: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Concatenate hair cap and lofted strands into one unified mesh with UV2 oct normals."""
    all_pos, all_nrm, all_uv0, all_out, all_tri = [], [], [], [], []
    offset = 0
    for pos, nrm, uv0, out_nrm, tris in parts:
        all_pos.append(pos)
        all_nrm.append(nrm)
        all_uv0.append(uv0)
        all_out.append(out_nrm)
        all_tri.append(tris + offset)
        offset += len(pos)
    pos = np.vstack(all_pos)
    nrm = np.vstack(all_nrm)
    uv0 = np.vstack(all_uv0)
    out_nrm = np.vstack(all_out)
    tris = np.vstack(all_tri)
    uv2 = oct_encode(out_nrm)
    return pos, nrm, uv0, uv2, tris
