"""Rebuilt all-quad lower-face v9: equalized mouth-corner-to-chin distribution on v8 chin."""

import math
from fixtures import make_face_evaluator

_LEVELS = [
    1.544, 1.551, 1.560, 1.570, 1.580, 1.590, 1.599, 1.6045,
    1.608, 1.614, 1.623, 1.633, 1.644, 1.655, 1.664, 1.673,
    1.685, 1.701, 1.720, 1.740, 1.760, 1.780,
]
_LATERAL = [0, 0.06, 0.12, 0.18, 0.25, 0.34, 0.44, 0.55, 0.67, 0.78, 0.87, 0.94, 1]


def _interp_station(stations, t):
    if t <= 0.0:
        return tuple(stations[0])
    if t >= 1.0:
        return tuple(stations[-1])
    scaled = t * (len(stations) - 1)
    idx = min(len(stations) - 2, int(scaled))
    u = scaled - idx
    a, b = stations[idx], stations[idx + 1]
    return tuple(a[k] * (1.0 - u) + b[k] * u for k in range(len(a)))


def _eval_front_from_xy(ev, x_base, y_base):
    c, h, y0 = ev["C"], ev["H"], ev["Y0"]
    w = max(1e-6, ev["width"](y_base))
    q = min(1.0, max(0.0, abs(x_base) / w))
    x = 0.0 if abs(x_base) < 1e-12 else w * q
    yy = (
        y_base
        - ev["upper_boundary_offset"](y_base, q)
        + h * c["chin_return_lift"] * q * q * math.exp(-(y_base - 1.544) / 0.008)
        + h * c["chin_front_lift"] * math.exp(-(y_base - y0) / (0.02 * h))
    )
    zz = ev["upper_boundary_depth"](x, yy, y_base, q)
    x_out, zz_out = ev["jaw_return_position"](
        x, yy, zz, q, ev["depth"](ev["width"](yy), yy)
    )
    if abs(x_base) < 1e-12:
        x_out = 0.0
    return ev["coord"](x_out, yy, zz_out)


def _build_upper_region(ev, style):
    c, h, y0 = ev["C"], ev["H"], ev["Y0"]
    upper_levels = _LEVELS[6:]
    rows, cols = len(upper_levels), len(_LATERAL)
    ej0, ej1, ei0, ei1 = 3, 9, 3, 11
    grid_id, verts, faces = {}, [], []
    for uj, y in enumerate(upper_levels):
        for i in range(cols):
            if ej0 < uj < ej1 and ei0 < i < ei1:
                continue
            focus = max(0, min(1, (y - 1.544) / 0.026)) * max(
                0, min(1, (1.710 - y) / 0.028)
            )
            q = _LATERAL[i] * focus + (i / (cols - 1)) * (1 - focus)
            x = ev["width"](y) * q
            top_blend = float(y > y0 + h * c["top_warp_start_height"])
            yy = (
                y
                - ev["upper_boundary_offset"](y, q)
                + h * c["chin_return_lift"] * q * q * math.exp(-(y - 1.544) / 0.008)
                + h * c["chin_front_lift"] * math.exp(-(y - y0) / (0.02 * h))
            )
            x = ev["width"](yy) * q if top_blend > 0 else x
            zz = ev["upper_boundary_depth"](x, yy, y, q)
            x, zz = ev["jaw_return_position"](
                x, yy, zz, q, ev["depth"](ev["width"](yy), yy)
            )
            grid_id[(uj, i)] = len(verts)
            verts.append(ev["coord"](x, yy, zz))
    for uj in range(rows - 1):
        for i in range(cols - 1):
            if ej0 <= uj < ej1 and ei0 <= i < ei1:
                continue
            faces.append(
                (grid_id[(uj, i)], grid_id[(uj, i + 1)], grid_id[(uj + 1, i + 1)], grid_id[(uj + 1, i)])
            )
    eye_boundary = (
        [grid_id[(ej0, i)] for i in range(ei0, ei1 + 1)]
        + [grid_id[(uj, ei1)] for uj in range(ej0 + 1, ej1 + 1)]
        + [grid_id[(ej1, i)] for i in range(ei1 - 1, ei0 - 1, -1)]
        + [grid_id[(uj, ei0)] for uj in range(ej1 - 1, ej0, -1)]
    )
    inner = []
    for vi in eye_boundary:
        x, _, y = verts[vi]
        a = math.atan2(
            (y - (y0 + h * c["eye_corner_y"])) / 0.030,
            (x - style["eye_center_x_m"]) / 0.040,
        )
        inner.append(ev["eye_contour"](1, math.cos(a), math.sin(a) >= 0))
    rings = []
    for blend in (0.0, 0.30, 0.65):
        ring = []
        for k, vi in enumerate(eye_boundary):
            bx, _, by = verts[vi]
            ix, iy = inner[k]
            x = ix * (1.0 - blend) + bx * blend
            y = iy * (1.0 - blend) + by * blend
            ring.append(len(verts))
            verts.append(ev["coord"](x, y, ev["depth"](x, y)))
        rings.append(ring)
    rings.append(eye_boundary)
    for ra, rb in zip(rings, rings[1:]):
        for k in range(len(eye_boundary)):
            kn = (k + 1) % len(eye_boundary)
            faces.append((ra[k], rb[k], rb[kn], ra[kn]))
    top_ids = [grid_id[(0, i)] for i in range(cols)]
    return verts, faces, top_ids


def _relax_parametric_xy_area_weighted(
    xy_map, locked, faces, iterations: int = 26, damping: float = 0.37, area_power: float = 1.22
):
    pts = dict(xy_map)
    lower_faces = [f for f in faces if all(v in pts for v in f)]
    incident = {vid: [] for vid in pts}
    for fi, face in enumerate(lower_faces):
        for vid in face:
            incident[vid].append(fi)
    for _ in range(iterations):
        f_data = []
        for face in lower_faces:
            n = len(face)
            xs = [pts[v][0] for v in face]
            ys = [pts[v][1] for v in face]
            cx, cy = sum(xs) / n, sum(ys) / n
            area = 0.5 * abs(
                sum(xs[i] * ys[(i + 1) % n] - xs[(i + 1) % n] * ys[i] for i in range(n))
            )
            f_data.append((cx, cy, max(1e-10, area) ** area_power))
        nxt = dict(pts)
        for vid, flist in incident.items():
            if vid in locked or not flist:
                continue
            wsum = sum(f_data[fi][2] for fi in flist)
            mx = sum(f_data[fi][0] * f_data[fi][2] for fi in flist) / wsum
            my = sum(f_data[fi][1] * f_data[fi][2] for fi in flist) / wsum
            ox, oy = pts[vid]
            nxt[vid] = (ox + damping * (mx - ox), oy + damping * (my - oy))
        pts = nxt
    return pts


def build_rebuilt_face_cage(style: dict) -> dict:
    """Build v9 half-face cage: equalize mouth-corner-to-chin sizing on v8 rounded chin."""
    ev = make_face_evaluator(style)
    c, h, y0, z0 = ev["C"], ev["H"], ev["Y0"], ev["Z0"]
    width, depth = ev["width"], ev["depth"]
    verts, faces, top_ids = _build_upper_region(ev, style)

    xy = {vi: (verts[vi][0], verts[vi][2]) for vi in top_ids}
    locked = set(top_ids)

    def add_lower_pt(x_val, y_val, lock=False):
        vid = len(verts)
        verts.append((0.0, 0.0, 0.0))
        xy[vid] = (x_val, y_val)
        if lock:
            locked.add(vid)
        return vid

    # Zone 1: Perioral concentric loops preserving exact v2/v8 mouth rim and s=0..11 rays.
    y_mento = 1.5646
    mouth_y = y0 + h * c["mouth_height"]
    x_top5 = xy[top_ids[5]][0]
    x_corner = max(h * c["mouth_half_width"] + 0.0145, x_top5 + 0.0055)
    r3_lower = [
        (0.0, y_mento, True),
        (x_corner * 0.26, y_mento + 0.0006, False),
        (x_corner * 0.60, y_mento + 0.0036, False),
        (x_corner * 0.84, mouth_y - 0.0096, False),
        (x_corner * 0.99, mouth_y - 0.0004, False),
        (x_top5 + (x_corner * 0.86 - x_top5) * 0.60, mouth_y + 0.0102, False),
    ]
    r3 = [add_lower_pt(xs, ys, lock=lk) for xs, ys, lk in r3_lower] + [
        top_ids[i] for i in range(5, -1, -1)
    ]
    n_rays = len(r3)
    blends = (0.0, 0.32, 0.66)
    corner_u = 0.66
    lower_u = [0.0, corner_u * 0.33, corner_u * 0.67, corner_u, 1.0]
    upper_u = [corner_u * (1.0 - i / 6.0) for i in range(7)]
    mouth_angles = [-math.acos(u) for u in lower_u] + [math.acos(u) for u in upper_u]
    mouth_inner = [ev["mouth_half_contour"](a) for a in mouth_angles]

    mouth_rings = []
    for ring_idx, blend in enumerate(blends):
        ring = []
        for s in range(n_rays):
            ix, iy = mouth_inner[s]
            if s in (0, n_rays - 1):
                ix = 0.0
            bx, by = xy[r3[s]]
            ring.append(
                add_lower_pt(
                    ix * (1.0 - blend) + bx * blend,
                    iy * (1.0 - blend) + by * blend,
                    lock=(ring_idx == 0) or (s in (0, n_rays - 1)),
                )
            )
        mouth_rings.append(ring)
    mouth_rings.append(r3)
    for ra, rb in zip(mouth_rings, mouth_rings[1:]):
        for s in range(n_rays - 1):
            faces.append((ra[s], rb[s], rb[s + 1], ra[s + 1]))

    # Zone 2: Smooth cheek flow + outer-cheek 3-to-1 + wider lower b_outer taper to ease MCTC cliff.
    b_outer_heights = [1.5990, 1.5900, 1.5790, 1.5720, 1.5655, 1.5585]
    rail_heights = [1.5990, 1.5900, 1.5775, 1.5734, 1.5668, 1.5590, 1.5498, 1.5440]
    jaw_heights = [1.5990, 1.5900, 1.5800, 1.5700, 1.5618, 1.5562, 1.5498, 1.5440]
    rail_qs = (0.94, 0.94, 0.936, 0.936, 0.940)
    k_lat = len(b_outer_heights)

    band0 = [top_ids[5], r3[5], r3[4], r3[3], r3[2], r3[1], r3[0]]
    q_outer = _LATERAL[10]
    y_b_end = 1.5522
    end_ys = [y_mento - (y_mento - y_b_end) * (b / 3.0) for b in range(4)]
    b_outer_qs = [
        q_outer * (1.0 - 0.44 * ((k / float(k_lat - 1)) ** 1.8)) for k in range(k_lat)
    ]
    b_outer = [top_ids[10]]
    for k in range(1, k_lat):
        yk = b_outer_heights[k]
        b_outer.append(add_lower_pt(b_outer_qs[k] * width(yk), yk, lock=(k in (1, 2, 3))))
    b_outer.append(add_lower_pt(0.0, end_ys[3], lock=True))

    w_k1 = width(b_outer_heights[1])
    w_k2 = width(b_outer_heights[2])
    band1 = [top_ids[6], add_lower_pt(_LATERAL[6] * w_k1, b_outer_heights[1])]
    band2 = [top_ids[7], add_lower_pt(_LATERAL[7] * w_k1, b_outer_heights[1], lock=True)]
    for k in range(2, k_lat):
        ax, ay = xy[band0[k]]
        bx, by = xy[b_outer[k]]
        if k == 2:
            band1.append(add_lower_pt(ax * 0.62 + bx * 0.38, ay * 0.62 + by * 0.38))
            band2.append(
                add_lower_pt(max(0.0365, _LATERAL[7] * w_k2 * 0.98), b_outer_heights[2], lock=True)
            )
        else:
            band1.append(add_lower_pt(ax * (2.0 / 3.0) + bx * (1.0 / 3.0), ay * (2.0 / 3.0) + by * (1.0 / 3.0)))
            band2.append(add_lower_pt(ax * (1.0 / 3.0) + bx * (2.0 / 3.0), ay * (1.0 / 3.0) + by * (2.0 / 3.0)))
    band1.append(add_lower_pt(0.0, end_ys[1], lock=True))
    band2.append(add_lower_pt(0.0, end_ys[2], lock=True))

    for ra, rb in ((band0, band1), (band1, band2)):
        for k in range(k_lat):
            faces.append((ra[k], ra[k + 1], rb[k + 1], rb[k]))

    r1_8 = add_lower_pt(_LATERAL[8] * 0.99 * w_k1, b_outer_heights[1], lock=True)
    r1_9 = add_lower_pt(_LATERAL[9] * 0.985 * w_k1, b_outer_heights[1], lock=True)
    faces.extend(
        [
            (top_ids[7], band2[1], r1_8, top_ids[8]),
            (top_ids[8], r1_8, r1_9, top_ids[9]),
            (top_ids[9], r1_9, b_outer[1], top_ids[10]),
        ]
    )
    a_id, b_id, c_id, d_id = band2[1], r1_8, r1_9, b_outer[1]
    ap_id, dp_id = band2[2], b_outer[2]
    m1 = add_lower_pt(
        0.55 * xy[b_id][0] + 0.45 * (0.67 * xy[ap_id][0] + 0.33 * xy[dp_id][0]),
        0.50 * (xy[b_id][1] + xy[ap_id][1]),
        lock=True,
    )
    m2 = add_lower_pt(
        0.55 * xy[c_id][0] + 0.45 * (0.33 * xy[ap_id][0] + 0.67 * xy[dp_id][0]),
        0.50 * (xy[c_id][1] + xy[dp_id][1]),
        lock=True,
    )
    faces.extend(
        [
            (a_id, ap_id, m1, b_id),
            (b_id, m1, m2, c_id),
            (c_id, m2, dp_id, d_id),
            (ap_id, dp_id, m2, m1),
        ]
    )
    for k in range(2, k_lat):
        faces.append((band2[k], band2[k + 1], b_outer[k + 1], b_outer[k]))

    # Zone 3: Continuous lateral cheek column + equalized chin transition row.
    rail94 = [top_ids[11]] + [
        add_lower_pt(rail_qs[p - 1] * width(rail_heights[p]), rail_heights[p], lock=True)
        for p in range(1, k_lat)
    ]
    rail94_penult = add_lower_pt(0.86 * width(rail_heights[6]), rail_heights[6], lock=True)
    jaw = [top_ids[12]] + [
        add_lower_pt(width(jaw_heights[p]), jaw_heights[p], lock=True)
        for p in range(1, len(jaw_heights))
    ]
    for p in range(k_lat - 1):
        faces.append((b_outer[p], b_outer[p + 1], rail94[p + 1], rail94[p]))
        faces.append((rail94[p], rail94[p + 1], jaw[p + 1], jaw[p]))
    faces.append((rail94[k_lat - 1], rail94_penult, jaw[6], jaw[5]))

    w_pen = width(rail_heights[6])
    row_pen = [
        add_lower_pt(0.0, 1.5488, lock=True),
        add_lower_pt(0.48 * w_pen, 1.5504),
        rail94_penult,
    ]
    p_chain = [b_outer[k_lat], b_outer[k_lat - 1], rail94[k_lat - 1]]
    for i in range(2):
        faces.append((p_chain[i], row_pen[i], row_pen[i + 1], p_chain[i + 1]))

    row_pen_full = row_pen + [jaw[6]]
    w_chin = width(jaw_heights[7])
    chin_row = [
        add_lower_pt(0.0, jaw_heights[7], lock=True),
        add_lower_pt(0.355 * w_chin, jaw_heights[7], lock=True),
        add_lower_pt(0.695 * w_chin, jaw_heights[7], lock=True),
        jaw[7],
    ]
    for i in range(3):
        faces.append((row_pen_full[i], chin_row[i], chin_row[i + 1], row_pen_full[i + 1]))

    relaxed_xy = _relax_parametric_xy_area_weighted(
        xy, locked, faces, iterations=26, damping=0.37, area_power=1.22
    )
    # Keep row_pen[1] balanced between parametric target and relaxed optimum so chin density stays low.
    fx_rp1, fy_rp1 = 0.48 * w_pen, 1.5504
    rx_rp1, ry_rp1 = relaxed_xy[row_pen[1]]
    relaxed_xy[row_pen[1]] = (
        fx_rp1 * 0.24 + rx_rp1 * 0.76,
        fy_rp1 * 0.24 + ry_rp1 * 0.76,
    )
    lk_m = set(xy.keys()) - {m1, m2}
    relaxed_xy = _relax_parametric_xy_area_weighted(
        relaxed_xy, lk_m, faces, iterations=6, damping=0.25, area_power=0.5
    )

    mouth_ring_lookup = {
        vid: (s, blend)
        for ring_idx, blend in enumerate(blends)
        for s, vid in enumerate(mouth_rings[ring_idx])
    }
    for vid, (px, py) in relaxed_xy.items():
        if vid in top_ids:
            continue
        if vid in mouth_ring_lookup:
            s, blend = mouth_ring_lookup[vid]
            a = mouth_angles[s]
            key = (
                "upper_lip_edge_depth_delta"
                if math.sin(a) >= 0
                else "lower_lip_edge_depth_delta"
            )
            dz = h * c[key] * abs(math.sin(a)) * ((1.0 - blend) ** 2)
            verts[vid] = ev["coord"](px, py, depth(px, py) + dz)
        else:
            verts[vid] = _eval_front_from_xy(ev, px, py)

    # Restore full chin-pad projection on sparse midline control vertices against Subsurf shrinkage.
    midline_pairs = [
        (band0[6], band0[5]),
        (band1[6], band1[5]),
        (band2[6], band2[5]),
        (b_outer[6], b_outer[5]),
        (row_pen[0], row_pen[1]),
    ]
    for (cv_id, lat_id), sc in zip(midline_pairs, (0.40, 0.45, 0.45, 0.45, 0.48)):
        cx, c_negz, cy = verts[cv_id]
        _, l_negz, _ = verts[lat_id]
        dz_comp = min(0.0028, sc * max(0.0, l_negz - c_negz))
        verts[cv_id] = (cx, c_negz - dz_comp, cy)

    # Tuck chin bottom corner gently back and up for rounded side silhouette with safe top_ids[12] margin.
    for idx, vi in enumerate(chin_row[:-1]):
        w_f = (1.0 - idx / float(len(chin_row) - 1)) ** 1.3
        vx, vnegz, vy = verts[vi]
        verts[vi] = (vx, vnegz + 0.00105 * w_f, vy + 0.0002 * w_f)

    front_count = len(faces)

    # Zone 4: Rounded 5-station chin underside + side closure ending at jaw[2] (1.5800).
    base_coords = [verts[vi] for vi in chin_row]
    prev = list(chin_row)
    side_path = [jaw[7]]
    stations = [
        _interp_station(c["chin_underside_stations"], t)
        for t in (0.0, 0.28, 0.54, 0.78, 1.0)
    ]
    for si, (back, lift, spread) in enumerate(stations):
        curr = []
        for idx, (_, negz, _) in enumerate(base_coords):
            q = idx / (len(chin_row) - 1)
            curr.append(len(verts))
            half_w = min(
                base_coords[-1][0] * spread,
                width(y0 + h * lift) * c["chin_return_boundary_inset"],
            )
            nz = negz + ev["chin_underside_depth_offset"](back, lift, q)
            hy = ev["chin_underside_height"](lift, q)
            if si == 0:
                nz += 0.0006 * (1.0 - q)
                hy += 0.0003 * (1.0 - q)
            verts.append((0.0 if idx == 0 else half_w * q, nz, hy))
        for idx in range(len(chin_row) - 1):
            faces.append((prev[idx + 1], prev[idx], curr[idx], curr[idx + 1]))
        prev = curr
        side_path.append(curr[-1])
    underside_count = len(faces) - front_count

    outer_side = [jaw[7], jaw[6], jaw[5], jaw[4], jaw[3], jaw[2]]
    faces.append((outer_side[0], side_path[1], outer_side[1]))
    for idx in range(1, len(side_path) - 1):
        faces.append((side_path[idx], side_path[idx + 1], outer_side[idx + 1], outer_side[idx]))
    side_count = len(faces) - front_count - underside_count

    verts, jaw_fairing = ev["fair_jaw_boundary"](verts, faces, c, h, y0, z0)
    final_cfg = dict(c)
    final_cfg.update(
        jaw_border_max_height=c["final_return_fairing_max_height"],
        jaw_border_iterations=c["final_return_fairing_iterations"],
        jaw_border_max_displacement_ratio=c["final_return_fairing_max_displacement"],
    )
    verts, final_fairing = ev["fair_jaw_boundary"](verts, faces, final_cfg, h, y0, z0)

    return {
        "verts": verts,
        "faces": faces,
        "front_count": front_count,
        "underside_count": underside_count,
        "side_count": side_count,
        "rear_count": 0,
        "top_ids": top_ids,
        "mouth_rim_ids": mouth_rings[0],
        "jaw_boundary_fairing": jaw_fairing,
        "final_return_boundary_fairing": final_fairing,
    }


def build_rebuilt_face_blender(style: dict) -> dict:
    """Create the rebuilt v9 Face shell object inside Blender and attach oral/ear parts."""
    import face
    from mouth import build_oral_cavity
    from ears import build_ears

    cage = build_rebuilt_face_cage(style)
    verts, faces = cage["verts"], cage["faces"]
    build_oral_cavity([verts[i] for i in cage["mouth_rim_ids"]])
    shell_obj = face.mesh("Face shell editable half", verts, faces, face.SKIN, mirror=True)
    shell_obj["chin_side_face_count"] = cage["side_count"]
    shell_obj["rear_return_face_count"] = cage["rear_count"]
    shell_obj["front_surface_face_count"] = cage["front_count"]
    shell_obj["underside_face_count"] = cage["underside_count"]
    group = shell_obj.vertex_groups.new(name="Continuous facial shell")
    group.add(list(range(len(verts))), 1.0, "REPLACE")
    build_ears()
    return {
        "jaw_boundary_fairing": cage["jaw_boundary_fairing"],
        "final_return_boundary_fairing": cage["final_return_boundary_fairing"],
        "rear_return_added_faces": cage["rear_count"],
        "face_authoring_quads": sum(len(f) == 4 for f in faces),
        "face_authoring_triangles": sum(len(f) == 3 for f in faces),
        "chin_underside_quads": cage["underside_count"],
        "chin_side_quads": cage["side_count"] - 1,
        "chin_side_triangles": 1,
    }
