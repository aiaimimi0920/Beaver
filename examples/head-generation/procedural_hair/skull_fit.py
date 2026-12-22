"""Skull surface fitting, ear-clearance envelope, and inner scalp under-cap."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class SkullFrame:
    """Head reference frame fitted to actual Face vertices (Blender Z-up meters)."""

    center: np.ndarray  # (3,) cranial center: (0, y_c, z_c)
    rx: float
    ry_front: float
    ry_back: float
    rz_top: float
    forehead_y: float
    brow_z: float
    eye_z: float
    chin_z: float
    ear_x_max: float
    ear_y_range: tuple[float, float]
    ear_z_range: tuple[float, float]
    face_points: np.ndarray  # (N, 3) sampled Face vertices for clearance checks


def fit_skull(face_points: np.ndarray) -> SkullFrame:
    """Derive a cranial reference frame and obstacle envelopes from Face vertices."""
    pts = np.asarray(face_points, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) < 100:
        raise ValueError("Expected at least 100 3D Face vertices")
    if not np.isfinite(pts).all():
        raise ValueError("Nonfinite Face vertex coordinates")

    chin_z = float(pts[:, 2].min())
    top_z = float(pts[:, 2].max())
    height = top_z - chin_z
    eye_z = chin_z + 0.44 * height
    brow_z = chin_z + 0.59 * height

    # Front forehead surface around brow-to-hairline
    fh_mask = (
        (np.abs(pts[:, 0]) < 0.025)
        & (pts[:, 1] < -0.05)
        & (pts[:, 2] >= brow_z)
        & (pts[:, 2] <= brow_z + 0.045)
    )
    forehead_y = float(pts[fh_mask, 1].min()) if fh_mask.any() else -0.098

    # Lateral ear envelope
    ear_mask = (np.abs(pts[:, 0]) > 0.088) & (pts[:, 1] > -0.012)
    if ear_mask.any():
        ep = pts[ear_mask]
        ear_x_max = float(np.abs(ep[:, 0]).max())
        ear_y_range = (float(ep[:, 1].min()), float(ep[:, 1].max()))
        ear_z_range = (float(ep[:, 2].min()), float(ep[:, 2].max()))
    else:
        ear_x_max = 0.105
        ear_y_range = (-0.008, 0.030)
        ear_z_range = (eye_z - 0.025, brow_z + 0.035)

    # Cranial ellipsoid center anchored to upper head
    center = np.array([0.0, 0.008, brow_z + 0.024], dtype=np.float64)
    rx = 0.094
    ry_front = abs(forehead_y - center[1]) - 0.002
    ry_back = 0.102
    rz_top = max(0.096, top_z - center[2] + 0.026)

    # Keep a deterministic strided subset for fast clearance checks
    step = max(1, len(pts) // 2500)
    return SkullFrame(
        center=center,
        rx=rx,
        ry_front=ry_front,
        ry_back=ry_back,
        rz_top=rz_top,
        forehead_y=forehead_y,
        brow_z=brow_z,
        eye_z=eye_z,
        chin_z=chin_z,
        ear_x_max=ear_x_max,
        ear_y_range=ear_y_range,
        ear_z_range=ear_z_range,
        face_points=pts[::step].copy(),
    )


def skull_point(
    skull: SkullFrame,
    az_deg: float,
    elev_deg: float,
    loft: float = 0.0,
    part_x: float = -0.012,
) -> np.ndarray:
    """Evaluate a point on the cranial surface.

    az_deg: 0 = front (-Y), +90 = right (+X), -90 = left (-X), ±180 = back (+Y).
    elev_deg: 0 = equator (skull.center.z), +90 = crown apex, -45 = lower occiput/nape.
    """
    az = math.radians(az_deg)
    el = math.radians(elev_deg)
    ce = math.cos(el)
    se = math.sin(el)
    dx = math.sin(az) * ce
    dy = -math.cos(az) * ce
    dz = se

    ry = skull.ry_front if dy < 0.0 else skull.ry_back
    rz = skull.rz_top if dz >= 0.0 else 0.112

    # Gentle twin-lobe crown loft on either side of the hair part (head-hugging anime volume)
    x_raw = dx * (skull.rx + loft)
    part_dip = 0.0
    if dz > 0.35 and loft > 0.004:
        dist_part = abs(x_raw - part_x)
        # Subtle 3.5 mm parting groove near part_x, lifting softly 25 mm to either side
        part_dip = (0.0038 * math.exp(-((dist_part / 0.018) ** 2))) * max(
            0.0, (dz - 0.35) / 0.65
        )
        lobe_lift = (
            0.0035
            * math.exp(-(((dist_part - 0.036) / 0.028) ** 2))
            * max(0.0, (dz - 0.25) / 0.75)
        )
        part_dip -= lobe_lift

    # Slight nape taper below equator in the back so inner layers hug the neck
    nape_taper = 1.0
    if dz < -0.15 and dy > 0.0:
        nape_taper = 1.0 - 0.18 * min(1.0, (-dz - 0.15) / 0.70)

    px = skull.center[0] + dx * (skull.rx * nape_taper + loft)
    py = skull.center[1] + dy * (ry * nape_taper + loft)
    pz = skull.center[2] + dz * (rz + loft) - part_dip
    return np.array([px, py, pz], dtype=np.float64)


def push_outside_face(
    point: np.ndarray,
    skull: SkullFrame,
    min_clearance: float = 0.004,
    clear_ears: bool = True,
) -> np.ndarray:
    """Ensure a hair guide point stays outside the Face skin and ear envelope."""
    p = np.array(point, dtype=np.float64)
    # 1. Ear envelope avoidance when strand passes near ear zone
    if clear_ears:
        ez0, ez1 = skull.ear_z_range
        ey0, ey1 = skull.ear_y_range
        if (ez0 - 0.016) <= p[2] <= (ez1 + 0.016) and (ey0 - 0.018) <= p[1] <= (
            ey1 + 0.020
        ):
            target_x = skull.ear_x_max + min_clearance + 0.009
            if abs(p[0]) < target_x and abs(p[0]) > 0.064:
                sign = 1.0 if p[0] >= 0.0 else -1.0
                dy_out = max(0.0, ey0 - p[1], p[1] - ey1)
                dz_out = max(0.0, ez0 - p[2], p[2] - ez1)
                w = math.exp(-((dy_out / 0.010) ** 2) - ((dz_out / 0.012) ** 2))
                p[0] = sign * (abs(p[0]) + w * (target_x - abs(p[0])))

    # 2. Local Face surface clearance (push radially away from skull center if inside)
    diff = skull.face_points - p
    d2 = np.einsum("ij,ij->i", diff, diff)
    nearest_i = int(np.argmin(d2))
    nearest = skull.face_points[nearest_i]
    dist = math.sqrt(float(d2[nearest_i]))
    if dist < min_clearance + 0.010:
        rad_p = p - skull.center
        rad_f = nearest - skull.center
        # If point is closer to skull center than the nearby face point, push outward
        rp_len = float(np.linalg.norm(rad_p))
        rf_len = float(np.linalg.norm(rad_f))
        if rp_len < rf_len + min_clearance and rp_len > 1e-6:
            dir_out = rad_p / rp_len
            p = skull.center + dir_out * (rf_len + min_clearance)
    return p


def clear_curve_outside_face(
    curve: np.ndarray,
    skull: SkullFrame,
    thickness_m: float,
    min_clearance: float = 0.0035,
    clear_ears: bool = True,
) -> np.ndarray:
    """Push sampled strand spline points smoothly outside Face skin and ears.

    Accounts for the inner back-spine offset (~0.45 * thickness_m) of the lofted
    cross-section so every lofted vertex clears the front face without distorting
    the strand profile.
    """
    out = np.array(curve, dtype=np.float64, copy=True)
    # Skip root ring (index 0) which intentionally tucks into the scalp under-cap
    eff_clearance = min_clearance + 0.64 * thickness_m
    pushed = False
    for k in range(1, len(out)):
        p_new = push_outside_face(
            out[k], skull, min_clearance=eff_clearance, clear_ears=clear_ears
        )
        if not np.allclose(p_new, out[k], atol=1e-7):
            out[k] = p_new
            pushed = True
    if pushed and len(out) >= 5:
        # Gentle tangential smoothing of interior points followed by final guard pass
        smoothed = out.copy()
        smoothed[2:-1] = 0.20 * out[1:-2] + 0.60 * out[2:-1] + 0.20 * out[3:]
        for k in range(2, len(out) - 1):
            smoothed[k] = push_outside_face(
                smoothed[k], skull, min_clearance=eff_clearance, clear_ears=clear_ears
            )
        out = smoothed
    return out


def clear_curve_outside_body(
    curve: np.ndarray,
    body_points: np.ndarray | None,
    thickness_m: float,
    min_clearance: float = 0.018,
) -> np.ndarray:
    """Keep long hair curves outside neck, collarbone, shoulder, and chest Body geometry."""
    out = np.array(curve, dtype=np.float64, copy=True)
    if body_points is None or len(body_points) < 20:
        return out
    pts = np.asarray(body_points, dtype=np.float64)
    z_max = float(out[:, 2].max()) + 0.03
    z_min = float(out[:, 2].min()) - 0.05
    local = pts[(pts[:, 2] >= z_min) & (pts[:, 2] <= z_max)]
    if len(local) == 0:
        return out
    step = max(1, len(local) // 2500)
    local = local[::step]
    torso_axis = np.array([0.0, 0.008, 0.0], dtype=np.float64)
    eff = min_clearance + 0.90 * thickness_m

    pushed = False
    for k in range(1, len(out)):
        p = out[k]
        diff = local - p
        d2 = np.einsum("ij,ij->i", diff, diff)
        ni = int(np.argmin(d2))
        dist = math.sqrt(float(d2[ni]))
        if dist < eff + 0.016:
            near = local[ni]
            rad_p = np.array([p[0] - torso_axis[0], p[1] - torso_axis[1], 0.0])
            rad_b = np.array([near[0] - torso_axis[0], near[1] - torso_axis[1], 0.0])
            rp = float(np.linalg.norm(rad_p))
            rb = float(np.linalg.norm(rad_b))
            if rp < rb + eff and rp > 1e-5:
                out[k, 0] = torso_axis[0] + (rad_p[0] / rp) * (rb + eff)
                out[k, 1] = torso_axis[1] + (rad_p[1] / rp) * (rb + eff)
                pushed = True
            elif dist < eff:
                push = p - near
                plen = float(np.linalg.norm(push))
                if plen > 1e-6:
                    out[k] = near + (push / plen) * eff
                    pushed = True
    if pushed and len(out) >= 5:
        sm = out.copy()
        sm[2:-1] = 0.20 * out[1:-2] + 0.60 * out[2:-1] + 0.20 * out[3:]
        for k in range(2, len(out) - 1):
            p = sm[k]
            diff = local - p
            d2 = np.einsum("ij,ij->i", diff, diff)
            ni = int(np.argmin(d2))
            if math.sqrt(float(d2[ni])) < eff:
                sm[k] = out[k]
        out = sm
    return out


def build_inner_cap(
    skull: SkullFrame,
    loft: float,
    part_x: float,
    *,
    bright_min_el: float = 22.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Generate a closed dark scalp/nape under-cap (band 3 UV) to prevent bald gaps.

    Returns (positions, normals, uv0, uv2_normals, triangles).
    """
    n_az = 36
    # Elevation rings from crown apex (+86 deg) down around back/sides to nape,
    # staying strictly behind the visible forehead hairline in front!
    n_el = 14
    verts = []
    uvs = []

    for j in range(n_el):
        t_el = j / (n_el - 1)  # 0 = near crown, 1 = lower rim
        for i in range(n_az):
            az_deg = -180.0 + 360.0 * i / n_az
            # Front (|az| < 65) stops high near hairline/temple (+38 down to +14 deg);
            # Sides (65..115) drop behind temple/ear down to -58 deg;
            # Back (|az| > 115) stays at -58 deg (nape shadow base).
            abs_az = abs(az_deg)
            if abs_az < 65.0:
                u = abs_az / 65.0
                min_el = 38.0 - 24.0 * (u * u)
            elif abs_az < 115.0:
                u = (abs_az - 65.0) / 50.0
                min_el = 14.0 - 80.0 * (u * u * (3.0 - 2.0 * u))
            else:
                min_el = -66.0

            elev_deg = 87.0 * (1.0 - t_el) + min_el * t_el
            # Top/mid-side dome uses bright Band 1 UV so hairline peeks stay harmonious;
            # lower inner nape (elev <= 22 deg) uses deep shadowed Band 3 UV.
            is_top = elev_deg > bright_min_el
            cap_loft = max(0.002, loft - (0.0048 if elev_deg > 46.0 else 0.0060))
            pt = skull_point(skull, az_deg, elev_deg, loft=cap_loft, part_x=part_x)
            # Tuck front edge slightly inward behind forehead hairline so cap never peeks in front
            if abs_az < 55.0 and t_el > 0.7:
                pt[1] += 0.006 * ((t_el - 0.7) / 0.3)
            # Tuck cap cleanly inside skull behind ear root so it never pierces ear pinna
            ez0, ez1 = skull.ear_z_range
            ey0, ey1 = skull.ear_y_range
            if (
                (ez0 - 0.008) <= pt[2] <= (ez1 + 0.008)
                and (ey0 - 0.008) <= pt[1] <= (ey1 + 0.008)
                and abs(pt[0]) > 0.086
            ):
                pt[0] = math.copysign(0.086, pt[0])
            verts.append(pt)
            if is_top:
                u_coord = 0.04 + 0.24 * t_el
                v_coord = 0.30 + 0.14 * (
                    0.5 + 0.5 * math.sin(math.radians(az_deg * 3.0))
                )
            else:
                u_coord = 0.12 + 0.84 * t_el
                v_coord = 0.79 + 0.16 * (
                    0.5 + 0.5 * math.sin(math.radians(az_deg * 3.0))
                )
            uvs.append((u_coord, v_coord))

    # Apex vertex to close crown cleanly with bright Band 1 root UV
    apex = skull_point(skull, 0.0, 90.0, loft=max(0.002, loft - 0.0045), part_x=part_x)
    apex_idx = len(verts)
    verts.append(apex)
    uvs.append((0.02, 0.37))

    tris = []
    # Crown fan
    for i in range(n_az):
        ni = (i + 1) % n_az
        tris.append((apex_idx, ni, i))
    # Quad rings -> 2 tris each (outward winding verified below)
    for j in range(n_el - 1):
        for i in range(n_az):
            ni = (i + 1) % n_az
            a = j * n_az + i
            b = j * n_az + ni
            c = (j + 1) * n_az + ni
            d = (j + 1) * n_az + i
            tris.append((a, b, c))
            tris.append((a, c, d))

    pos = np.asarray(verts, dtype=np.float64)
    uv0 = np.asarray(uvs, dtype=np.float64)
    tri_arr = np.asarray(tris, dtype=np.int32)

    # Ensure outward winding relative to skull.center
    p0, p1, p2 = pos[tri_arr[:, 0]], pos[tri_arr[:, 1]], pos[tri_arr[:, 2]]
    fn = np.cross(p1 - p0, p2 - p0)
    mid = (p0 + p1 + p2) / 3.0 - skull.center
    flip = np.einsum("ij,ij->i", fn, mid) < 0.0
    if flip.any():
        tri_arr[flip] = tri_arr[flip][:, [0, 2, 1]]

    # Smooth outward spherical normals for the outer scalp cap
    nrm_out = pos - skull.center
    nrm_out = nrm_out / np.maximum(np.linalg.norm(nrm_out, axis=1, keepdims=True), 1e-9)

    # Solidify with a dark inward/downward-facing inner lining (Band 3 UV) + closed bottom rim
    # so upward low-rear views under hair skirts never see through cull_back into empty sky
    n_out = len(pos)
    pos_in = pos.copy()
    uv_in = np.empty_like(uv0)
    ez0, ez1 = skull.ear_z_range
    ey0, ey1 = skull.ear_y_range
    for j in range(n_el):
        t_el = j / (n_el - 1)
        for i in range(n_az):
            idx = j * n_az + i
            az_deg = -180.0 + 360.0 * i / n_az
            abs_az = abs(az_deg)
            inset = 0.0014 if (abs_az < 65.0 and t_el > 0.5) else 0.0024
            pt = pos[idx] - inset * nrm_out[idx]
            if abs_az < 65.0 and t_el > 0.5:
                pt[1] += 0.0010
            if (
                (ez0 - 0.008) <= pt[2] <= (ez1 + 0.008)
                and (ey0 - 0.008) <= pt[1] <= (ey1 + 0.008)
                and abs(pt[0]) > 0.084
            ):
                pt[0] = math.copysign(0.084, pt[0])
            pos_in[idx] = pt
            uv_in[idx] = (
                0.16 + 0.68 * t_el,
                0.85 + 0.08 * math.sin(math.radians(az_deg * 3.0)),
            )
    pos_in[apex_idx] = pos[apex_idx] - 0.0024 * nrm_out[apex_idx]
    uv_in[apex_idx] = (0.16, 0.88)
    nrm_in = -nrm_out

    # Reversed inner triangles face inward/downward; stitch bottom ring to close manifold
    tri_in = tri_arr[:, [0, 2, 1]] + n_out
    bot_off = (n_el - 1) * n_az
    outer_edges = set()
    for a, b, c in tri_arr.tolist():
        outer_edges.add((a, b))
        outer_edges.add((b, c))
        outer_edges.add((c, a))
    forward_bot = (bot_off, bot_off + 1) in outer_edges
    rim_tris = []
    for i in range(n_az):
        ni = (i + 1) % n_az
        o0, o1 = bot_off + i, bot_off + ni
        i0, i1 = o0 + n_out, o1 + n_out
        if forward_bot:
            rim_tris.append((o1, o0, i0))
            rim_tris.append((o1, i0, i1))
        else:
            rim_tris.append((o0, o1, i1))
            rim_tris.append((o0, i1, i0))

    full_pos = np.vstack([pos, pos_in])
    full_nrm = np.vstack([nrm_out, nrm_in])
    full_uv0 = np.vstack([uv0, uv_in])
    full_tris = np.vstack([tri_arr, tri_in, np.asarray(rim_tris, dtype=np.int32)])
    return full_pos, full_nrm, full_uv0, full_nrm.copy(), full_tris
