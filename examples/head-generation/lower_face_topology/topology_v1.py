"""Rebuilt all-quad lower-face edge flow directly on Beaver's analytic surface."""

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
    grid_id = {}
    verts = []
    faces = []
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
                (
                    grid_id[(uj, i)],
                    grid_id[(uj, i + 1)],
                    grid_id[(uj + 1, i + 1)],
                    grid_id[(uj + 1, i)],
                )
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


def _relax_parametric_xy(xy_map, locked, neighbors, iterations=8, damping=0.35):
    pts = dict(xy_map)
    for _ in range(iterations):
        nxt = dict(pts)
        for vid, nbs in neighbors.items():
            if vid in locked or not nbs:
                continue
            mx = sum(pts[n][0] for n in nbs) / len(nbs)
            my = sum(pts[n][1] for n in nbs) / len(nbs)
            ox, oy = pts[vid]
            nxt[vid] = (ox + damping * (mx - ox), oy + damping * (my - oy))
        pts = nxt
    return pts


def build_rebuilt_face_cage(style: dict) -> dict:
    """Build the full half-face control cage with rebuilt all-quad lower-face flow."""
    ev = make_face_evaluator(style)
    c, h, y0, z0 = ev["C"], ev["H"], ev["Y0"], ev["Z0"]
    width = ev["width"]
    depth = ev["depth"]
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

    # Zone 1: Perioral concentric loops (4 rings x 11 rays; s=6..10 share TOP[4..0]).
    y_mento = 1.5640
    mouth_y = y0 + h * c["mouth_height"]
    x_corner = h * c["mouth_half_width"] + 0.010
    r3 = []
    for s in range(11):
        if s >= 6:
            r3.append(top_ids[10 - s])
        elif s == 5:
            r3.append(add_lower_pt(x_corner, mouth_y - 0.0015))
        else:
            u = s / 5.0
            xs = x_corner * math.sin(0.5 * math.pi * u)
            ys = y_mento + (mouth_y - 0.0015 - y_mento) * (u ** 1.70)
            r3.append(add_lower_pt(xs, ys, lock=(s == 0)))
    mouth_rings = []
    for blend in (0.0, 0.32, 0.66):
        ring = [
            add_lower_pt(0.0 if s in (0, 10) else xy[r3[s]][0] * 0.6, mouth_y, lock=True)
            for s in range(11)
        ]
        mouth_rings.append(ring)
    mouth_rings.append(r3)
    for ra, rb in zip(mouth_rings, mouth_rings[1:]):
        for s in range(10):
            faces.append((ra[s], rb[s], rb[s + 1], ra[s + 1]))

    # Zone 2: 4 Chin-wrap sweeping bands from TOP[4..8] down to chin centerline (k=0..6).
    bands = [[top_ids[4], r3[5], r3[4], r3[3], r3[2], r3[1], r3[0]]]
    jaw_heights = [1.5990, 1.5900, 1.5800, 1.5700, 1.5600, 1.5510, 1.5440]
    band_end_ys = [y_mento, 1.5605, 1.5570, 1.5535, 1.5500]
    b4_qs = [0.67, 0.64, 0.61, 0.56, 0.50, 0.40, 0.0]
    b4 = [top_ids[8]]
    for k in range(1, 6):
        yk = jaw_heights[k]
        b4.append(add_lower_pt(b4_qs[k] * width(yk), yk))
    b4.append(add_lower_pt(0.0, band_end_ys[4], lock=True))
    for b in range(1, 4):
        tb = b / 4.0
        row = [top_ids[4 + b]]
        for k in range(1, 6):
            ax, ay = xy[bands[0][k]]
            bx, by = xy[b4[k]]
            row.append(add_lower_pt(ax * (1.0 - tb) + bx * tb, ay * (1.0 - tb) + by * tb))
        row.append(add_lower_pt(0.0, band_end_ys[b], lock=True))
        bands.append(row)
    bands.append(b4)
    for b in range(4):
        for k in range(6):
            faces.append(
                (bands[b][k], bands[b][k + 1], bands[b + 1][k + 1], bands[b + 1][k])
            )

    # Zone 3: Lateral jaw contour band (TOP[8..12]) with 3-to-1 reduction at p=1 -> p=2.
    rail94_qs = [0.94, 0.94, 0.94, 0.94, 0.94, 0.85]
    rail94 = [top_ids[11]] + [
        add_lower_pt(rail94_qs[p] * width(jaw_heights[p]), jaw_heights[p], lock=True)
        for p in range(1, 6)
    ]
    jaw = [top_ids[12]] + [
        add_lower_pt(width(jaw_heights[p]), jaw_heights[p], lock=True)
        for p in range(1, 7)
    ]
    for p in range(5):
        faces.append((rail94[p], rail94[p + 1], jaw[p + 1], jaw[p]))

    lx1, ly1 = xy[b4[1]]
    rx1, ry1 = xy[rail94[1]]
    v1a = add_lower_pt(lx1 * (2.0 / 3.0) + rx1 * (1.0 / 3.0), ly1 * (2.0 / 3.0) + ry1 * (1.0 / 3.0))
    v1b = add_lower_pt(lx1 * (1.0 / 3.0) + rx1 * (2.0 / 3.0), ly1 * (1.0 / 3.0) + ry1 * (2.0 / 3.0))
    row0 = [top_ids[8], top_ids[9], top_ids[10], top_ids[11]]
    row1 = [b4[1], v1a, v1b, rail94[1]]
    for m in range(3):
        faces.append((row0[m], row1[m], row1[m + 1], row0[m + 1]))

    lx2, ly2 = xy[b4[2]]
    rx2, ry2 = xy[rail94[2]]
    m1 = add_lower_pt(
        0.52 * (lx1 * 0.67 + rx1 * 0.33) + 0.48 * (lx2 * 0.72 + rx2 * 0.28),
        0.52 * ly1 + 0.48 * ly2,
        lock=True,
    )
    m2 = add_lower_pt(
        0.52 * (lx1 * 0.33 + rx1 * 0.67) + 0.48 * (lx2 * 0.28 + rx2 * 0.72),
        0.52 * ry1 + 0.48 * ry2,
        lock=True,
    )
    faces.append((b4[1], b4[2], m1, v1a))
    faces.append((v1a, m1, m2, v1b))
    faces.append((v1b, m2, rail94[2], rail94[1]))
    faces.append((b4[2], rail94[2], m2, m1))

    for p in range(2, 5):
        faces.append((b4[p], b4[p + 1], rail94[p + 1], rail94[p]))

    # Chin bottom row (p=5 -> p=6) keeping centerline valence == 4 on mirrored mesh.
    w_chin = width(jaw_heights[6])
    chin0 = add_lower_pt(0.0, jaw_heights[6], lock=True)
    chin1 = add_lower_pt(w_chin * 0.34, jaw_heights[6], lock=True)
    chin2 = add_lower_pt(w_chin * 0.68, jaw_heights[6], lock=True)
    chin_row = [chin0, chin1, chin2, jaw[6]]
    faces.append((b4[6], chin0, chin1, b4[5]))
    faces.append((b4[5], chin1, chin2, rail94[5]))
    faces.append((rail94[5], chin2, jaw[6], jaw[5]))

    # Relax interior Zone 2 / Zone 3 vertices tangentially, then align Zone 1 rays to r3.
    lower_neighbors = {vid: set() for vid in xy}
    for face in faces:
        if not all(v in xy for v in face):
            continue
        for a, b in zip(face, face[1:] + face[:1]):
            lower_neighbors[a].add(b)
            lower_neighbors[b].add(a)
    relaxed_xy = _relax_parametric_xy(xy, locked, lower_neighbors, iterations=8, damping=0.35)

    mouth_angles = ev["boundary_mouth_angles"]([relaxed_xy[v] for v in r3])
    mouth_inner = [ev["mouth_half_contour"](a) for a in mouth_angles]
    for ring_idx, blend in ((0, 0.0), (1, 0.32), (2, 0.66)):
        for s in range(11):
            ix, iy = mouth_inner[s]
            if s in (0, 10):
                ix = 0.0
            bx, by = relaxed_xy[r3[s]]
            relaxed_xy[mouth_rings[ring_idx][s]] = (
                ix * (1.0 - blend) + bx * blend,
                iy * (1.0 - blend) + by * blend,
            )

    mouth_rim_set = set(mouth_rings[0])
    for vid, (px, py) in relaxed_xy.items():
        if vid in top_ids:
            continue
        if vid in mouth_rim_set:
            s = mouth_rings[0].index(vid)
            a = mouth_angles[s]
            key = (
                "upper_lip_edge_depth_delta"
                if math.sin(a) >= 0
                else "lower_lip_edge_depth_delta"
            )
            dz = h * c[key] * abs(math.sin(a))
            verts[vid] = ev["coord"](px, py, depth(px, py) + dz)
        else:
            verts[vid] = _eval_front_from_xy(ev, px, py)

    front_count = len(faces)

    # Zone 4: Matched 4-station chin underside + side closure ending at jaw[2] (1.5800).
    base_coords = [verts[vi] for vi in chin_row]
    prev = list(chin_row)
    side_path = [jaw[6]]
    stations = [
        _interp_station(c["chin_underside_stations"], t)
        for t in (0.25, 0.50, 0.75, 1.0)
    ]
    for back, lift, spread in stations:
        curr = []
        for idx, (_, negz, _) in enumerate(base_coords):
            q = idx / (len(chin_row) - 1)
            curr.append(len(verts))
            half_w = min(
                base_coords[-1][0] * spread,
                width(y0 + h * lift) * c["chin_return_boundary_inset"],
            )
            verts.append(
                (
                    0.0 if idx == 0 else half_w * q,
                    negz + ev["chin_underside_depth_offset"](back, lift, q),
                    ev["chin_underside_height"](lift, q),
                )
            )
        for idx in range(len(chin_row) - 1):
            faces.append((prev[idx + 1], prev[idx], curr[idx], curr[idx + 1]))
        prev = curr
        side_path.append(curr[-1])
    underside_count = len(faces) - front_count

    outer_side = [jaw[6], jaw[5], jaw[4], jaw[3], jaw[2]]
    faces.append((outer_side[0], side_path[1], outer_side[1]))
    for idx in range(1, len(side_path) - 1):
        faces.append(
            (side_path[idx], side_path[idx + 1], outer_side[idx + 1], outer_side[idx])
        )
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
    """Create the rebuilt Face shell object inside Blender and attach oral/ear parts."""
    import face
    from mouth import build_oral_cavity
    from ears import build_ears

    cage = build_rebuilt_face_cage(style)
    verts = cage["verts"]
    faces = cage["faces"]
    build_oral_cavity([verts[i] for i in cage["mouth_rim_ids"]])
    shell_obj = face.mesh(
        "Face shell editable half", verts, faces, face.SKIN, mirror=True
    )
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
