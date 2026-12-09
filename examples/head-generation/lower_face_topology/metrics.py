"""Executable mesh quality, regional density, and contour fidelity metrics."""

from collections import Counter
import math
from statistics import median
from fixtures import make_face_evaluator

REGIONS = (
    "chin_underside",
    "chin_center",
    "mouth_corner_to_chin",
    "mouth_ring",
    "lower_jaw_side",
    "cheek",
    "eye_region",
    "forehead",
    "other",
)


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm(v):
    return math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])


def _face_geom(verts, face):
    pts = [verts[i] for i in face]
    n = len(pts)
    cx = sum(p[0] for p in pts) / n
    cy = sum(p[1] for p in pts) / n
    cz = sum(p[2] for p in pts) / n
    nx = ny = nz = 0.0
    p0 = pts[0]
    for i in range(1, n - 1):
        c = _cross(_sub(pts[i], p0), _sub(pts[i + 1], p0))
        nx += c[0] * 0.5
        ny += c[1] * 0.5
        nz += c[2] * 0.5
    area = math.sqrt(nx * nx + ny * ny + nz * nz)
    normal = (nx / area, ny / area, nz / area) if area > 1e-18 else (0.0, 0.0, 0.0)
    edges = [_norm(_sub(pts[(i + 1) % n], pts[i])) for i in range(n)]
    ar = max(edges) / max(1e-12, min(edges))
    return (cx, cy, cz), normal, area, ar, edges


def _classify_region(center, normal, h_origin, head_h):
    h = (center[2] - h_origin) / head_h
    ax = abs(center[0])
    if normal[2] < -0.35 and h < 0.08:
        return "chin_underside"
    if h < 0.09 and ax < 0.014:
        return "chin_center"
    if 0.0 <= h <= 0.16 and 0.012 <= ax <= 0.055:
        return "mouth_corner_to_chin"
    if 0.10 <= h <= 0.22 and ax < 0.032:
        return "mouth_ring"
    if 0.0 <= h <= 0.18 and ax > 0.055:
        return "lower_jaw_side"
    if 0.18 <= h <= 0.42 and ax >= 0.025:
        return "cheek"
    if 0.30 <= h <= 0.60 and ax < 0.075:
        return "eye_region"
    if h >= 0.60:
        return "forehead"
    return "other"


def _stats_summary(items):
    if not items:
        return {
            "face_count": 0,
            "area_cm2": 0.0,
            "density_faces_per_cm2": 0.0,
            "area_mm2_min": 0.0,
            "area_mm2_mean": 0.0,
            "area_mm2_max": 0.0,
            "area_cv": 0.0,
            "area_max_over_min": 0.0,
            "ar_mean": 0.0,
            "ar_p95": 0.0,
            "ar_max": 0.0,
        }
    areas_mm2 = sorted(a * 1e6 for a, _ in items)
    ars = sorted(r for _, r in items)
    total_cm2 = sum(a for a, _ in items) * 1e4
    mean_a = sum(areas_mm2) / len(areas_mm2)
    std_a = math.sqrt(sum((x - mean_a) ** 2 for x in areas_mm2) / len(areas_mm2))
    p95_idx = min(len(ars) - 1, int(0.95 * len(ars)))
    return {
        "face_count": len(items),
        "area_cm2": round(total_cm2, 4),
        "density_faces_per_cm2": round(len(items) / max(1e-9, total_cm2), 3),
        "area_mm2_min": round(areas_mm2[0], 4),
        "area_mm2_mean": round(mean_a, 4),
        "area_mm2_max": round(areas_mm2[-1], 4),
        "area_cv": round(std_a / max(1e-12, mean_a), 4),
        "area_max_over_min": round(areas_mm2[-1] / max(1e-9, areas_mm2[0]), 3),
        "ar_mean": round(sum(ars) / len(ars), 3),
        "ar_p95": round(ars[p95_idx], 3),
        "ar_max": round(ars[-1], 3),
    }


def _sample_edge_crossings(edges, y_target):
    hits = []
    for a, b in edges:
        if (a[2] <= y_target <= b[2]) or (b[2] <= y_target <= a[2]):
            dz = b[2] - a[2]
            if abs(dz) < 1e-12:
                hits.append(a)
                hits.append(b)
            else:
                t = (y_target - a[2]) / dz
                hits.append(
                    (
                        a[0] + t * (b[0] - a[0]),
                        a[1] + t * (b[1] - a[1]),
                        y_target,
                    )
                )
    return hits


def _contour_fidelity(verts, faces, style):
    ev = make_face_evaluator(style)
    h = ev["H"]
    y0 = ev["Y0"]
    z0 = ev["Z0"]
    width = ev["width"]
    depth = ev["depth"]
    edges = []
    seen = set()
    for face in faces:
        for a, b in zip(face, face[1:] + face[:1]):
            key = (a, b) if a < b else (b, a)
            if key not in seen:
                seen.add(key)
                edges.append((verts[a], verts[b]))
    width_diffs = []
    depth_diffs = []
    width_curve = []
    depth_curve = []
    bins = [0.025 + 0.195 * i / 12 for i in range(13)]
    c = ev["C"]
    for hb in bins:
        y = y0 + hb * h
        yy = (
            y
            - ev["upper_boundary_offset"](y, 1.0)
            + h * c["chin_return_lift"] * math.exp(-(y - 1.544) / 0.008)
            + h * c["chin_front_lift"] * math.exp(-(y - y0) / (0.02 * h))
        )
        expected_x, _ = ev["jaw_return_position"](
            width(yy), yy, depth(width(yy), yy), 1.0, depth(width(yy), yy)
        )
        crossings = _sample_edge_crossings(edges, y)
        front_pts = [p for p in crossings if (-p[1] - z0) / h > -0.35]
        if front_pts:
            max_x = max(abs(p[0]) for p in front_pts)
            width_diffs.append(abs(max_x - expected_x) * 1e3)
            width_curve.append(round(max_x * 1e3, 4))
        else:
            width_curve.append(None)
        mid_pts = [
            p
            for p in crossings
            if abs(p[0]) <= 0.004 and (-p[1] - z0) / h > -0.05
        ]
        if mid_pts:
            best = max(mid_pts, key=lambda p: -p[1])
            depth_diffs.append(abs((-best[1]) - depth(best[0], best[2])) * 1e3)
            depth_curve.append(round((-best[1]) * 1e3, 4))
        else:
            depth_curve.append(None)
    w_rms = math.sqrt(sum(d * d for d in width_diffs) / max(1, len(width_diffs)))
    d_rms = math.sqrt(sum(d * d for d in depth_diffs) / max(1, len(depth_diffs)))
    return {
        "sampled_bins": len(bins),
        "front_silhouette_bins": len(width_diffs),
        "front_silhouette_max_delta_mm": round(max(width_diffs, default=0.0), 4),
        "front_silhouette_rms_delta_mm": round(w_rms, 4),
        "midline_profile_bins": len(depth_diffs),
        "midline_profile_max_delta_mm": round(max(depth_diffs, default=0.0), 4),
        "midline_profile_rms_delta_mm": round(d_rms, 4),
        "front_width_curve_mm": width_curve,
        "midline_depth_curve_mm": depth_curve,
    }


def evaluate_mesh(
    verts,
    faces,
    style: dict,
    *,
    front_count=None,
    underside_count=None,
    side_count=None,
) -> dict:
    """Compute topology, element quality, regional density, and contour metrics."""
    c = style["calibration"]
    head_h, y0 = c["height_m"], c["origin_y_m"]
    non_finite = sum(
        not all(math.isfinite(coord) for coord in v) for v in verts
    )
    edge_uses = Counter()
    vert_neighbors = {i: set() for i in range(len(verts))}
    used_verts = set()
    quads = tris = ngons = zero_areas = 0
    all_items = []
    all_edges_mm = []
    regional = {k: [] for k in REGIONS}
    reversed_front = reversed_under = reversed_side = None
    if front_count is not None:
        reversed_front = 0
    if underside_count is not None and front_count is not None:
        reversed_under = 0
    if side_count is not None and underside_count is not None and front_count is not None:
        reversed_side = 0

    for idx, face in enumerate(faces):
        n = len(face)
        if n == 4:
            quads += 1
        elif n == 3:
            tris += 1
        else:
            ngons += 1
        center, normal, area, ar, edges = _face_geom(verts, face)
        if area < 1e-12:
            zero_areas += 1
        all_items.append((area, ar))
        all_edges_mm.extend(e * 1e3 for e in edges)
        region = _classify_region(center, normal, y0, head_h)
        regional[region].append((area, ar))
        if front_count is not None and idx < front_count:
            if normal[1] >= -1e-8:
                reversed_front += 1
        elif (
            underside_count is not None
            and front_count is not None
            and idx < front_count + underside_count
        ):
            if normal[2] >= 0.0:
                reversed_under += 1
        elif (
            side_count is not None
            and underside_count is not None
            and front_count is not None
            and idx < front_count + underside_count + side_count
        ):
            if normal[0] <= 0.0:
                reversed_side += 1
        for a, b in zip(face, face[1:] + face[:1]):
            edge_uses[tuple(sorted((a, b)))] += 1
            vert_neighbors[a].add(b)
            vert_neighbors[b].add(a)
            used_verts.add(a)
            used_verts.add(b)

    valence_hist = Counter(len(vert_neighbors[i]) for i in range(len(verts)))
    loose = valence_hist.get(0, 0)
    high_poles = sum(c_val for val, c_val in valence_hist.items() if val >= 6)
    non_manifold = sum(1 for cnt in edge_uses.values() if cnt > 2)
    boundary = sum(1 for cnt in edge_uses.values() if cnt == 1)
    areas_mm2 = sorted(a * 1e6 for a, _ in all_items)
    ars = sorted(r for _, r in all_items)
    mean_edge = sum(all_edges_mm) / max(1, len(all_edges_mm))
    edge_std = math.sqrt(
        sum((e - mean_edge) ** 2 for e in all_edges_mm) / max(1, len(all_edges_mm))
    )
    global_stats = _stats_summary(all_items)
    reg_stats = {k: _stats_summary(v) for k, v in regional.items()}
    chin_d = reg_stats["chin_center"]["density_faces_per_cm2"]
    cheek_d = max(1e-6, reg_stats["cheek"]["density_faces_per_cm2"])
    forehead_d = max(1e-6, reg_stats["forehead"]["density_faces_per_cm2"])
    return {
        "topology": {
            "vertex_count": len(verts),
            "face_count": len(faces),
            "quad_count": quads,
            "triangle_count": tris,
            "ngon_count": ngons,
            "quad_ratio": round(quads / max(1, len(faces)), 4),
            "non_manifold_edges": non_manifold,
            "boundary_edges": boundary,
            "loose_vertices": loose,
            "zero_area_faces": zero_areas,
            "non_finite_vertices": non_finite,
            "high_valence_poles_ge6": high_poles,
            "valence_histogram": {str(k): valence_hist[k] for k in sorted(valence_hist)},
            "reversed_front_faces": reversed_front,
            "reversed_underside_faces": reversed_under,
            "reversed_side_faces": reversed_side,
        },
        "global_quality": {
            **global_stats,
            "area_mm2_median": round(median(areas_mm2) if areas_mm2 else 0.0, 4),
            "area_mm2_p95": round(
                areas_mm2[min(len(areas_mm2) - 1, int(0.95 * len(areas_mm2)))]
                if areas_mm2
                else 0.0,
                4,
            ),
            "edge_len_mm_min": round(min(all_edges_mm, default=0.0), 4),
            "edge_len_mm_mean": round(mean_edge, 4),
            "edge_len_mm_max": round(max(all_edges_mm, default=0.0), 4),
            "edge_len_cv": round(edge_std / max(1e-9, mean_edge), 4),
        },
        "regions": reg_stats,
        "cross_region": {
            "chin_to_cheek_density_ratio": round(chin_d / cheek_d, 3),
            "chin_to_forehead_density_ratio": round(chin_d / forehead_d, 3),
            "mouth_corner_to_chin_area_cv": reg_stats["mouth_corner_to_chin"][
                "area_cv"
            ],
            "mouth_corner_to_chin_area_max_over_min": reg_stats["mouth_corner_to_chin"][
                "area_max_over_min"
            ],
            "chin_center_density_faces_per_cm2": chin_d,
            "chin_center_ar_max": reg_stats["chin_center"]["ar_max"],
            "chin_underside_ar_p95": reg_stats["chin_underside"]["ar_p95"],
            "chin_underside_ar_max": reg_stats["chin_underside"]["ar_max"],
            "global_ar_p95": round(
                ars[min(len(ars) - 1, int(0.95 * len(ars)))] if ars else 0.0, 3
            ),
        },
        "contour_fidelity": _contour_fidelity(verts, faces, style),
    }


def _curve_rms(a, b):
    pairs = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
    if not pairs:
        return 0.0
    return round(math.sqrt(sum((x - y) ** 2 for x, y in pairs) / len(pairs)), 4)


def compare_metrics(baseline: dict, rebuilt: dict) -> dict:
    """Summarize key before/after topology, density, aspect-ratio, and contour deltas."""
    bc, rc = baseline["cross_region"], rebuilt["cross_region"]
    bt, rt = baseline["topology"], rebuilt["topology"]
    bcf, rcf = baseline["contour_fidelity"], rebuilt["contour_fidelity"]
    return {
        "valid_manifold_and_normals": (
            rt["non_manifold_edges"] == 0
            and rt["loose_vertices"] == 0
            and rt["zero_area_faces"] == 0
            and rt["non_finite_vertices"] == 0
            and (rt["reversed_front_faces"] in (None, 0))
            and (rt["reversed_underside_faces"] in (None, 0))
            and (rt["reversed_side_faces"] in (None, 0))
        ),
        "loose_vertices_before_after": [bt["loose_vertices"], rt["loose_vertices"]],
        "non_manifold_before_after": [
            bt["non_manifold_edges"],
            rt["non_manifold_edges"],
        ],
        "chin_center_density_before_after": [
            bc["chin_center_density_faces_per_cm2"],
            rc["chin_center_density_faces_per_cm2"],
        ],
        "chin_to_cheek_density_before_after": [
            bc["chin_to_cheek_density_ratio"],
            rc["chin_to_cheek_density_ratio"],
        ],
        "mouth_corner_to_chin_cv_before_after": [
            bc["mouth_corner_to_chin_area_cv"],
            rc["mouth_corner_to_chin_area_cv"],
        ],
        "mouth_corner_to_chin_max_min_before_after": [
            bc["mouth_corner_to_chin_area_max_over_min"],
            rc["mouth_corner_to_chin_area_max_over_min"],
        ],
        "chin_underside_ar_p95_before_after": [
            bc["chin_underside_ar_p95"],
            rc["chin_underside_ar_p95"],
        ],
        "chin_underside_ar_max_before_after": [
            bc["chin_underside_ar_max"],
            rc["chin_underside_ar_max"],
        ],
        "global_ar_p95_before_after": [bc["global_ar_p95"], rc["global_ar_p95"]],
        "front_silhouette_rms_vs_baseline_mm": _curve_rms(
            bcf.get("front_width_curve_mm", []), rcf.get("front_width_curve_mm", [])
        ),
        "midline_profile_rms_vs_baseline_mm": _curve_rms(
            bcf.get("midline_depth_curve_mm", []), rcf.get("midline_depth_curve_mm", [])
        ),
        "rebuilt_front_silhouette_rms_mm": rcf["front_silhouette_rms_delta_mm"],
        "rebuilt_midline_profile_rms_mm": rcf["midline_profile_rms_delta_mm"],
    }
