"""Measure the three reported views on separately indexed, real exported faces."""

import sys
from itertools import pairwise
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from surface_bands import surface_network

# Orthographic yaw, pitch, neutral face height and centre in the original panes.
LOFT = (-53.4, -18.68, 1012.91, 487.11, 719.99)
BROW = (1.96, -0.98, 1156.69, 746, 684.22)
SIDE = (90, 0, 1613.2, 626.78, 905.56)
WINDOWS = (
    ("brow", BROW, (275, 332, 1138, 579)),
    ("temple", SIDE, (275, 520, 517, 752)),
    ("outer_eye", SIDE, (616, 1027, 773, 1249)),
    ("lower_cheek", SIDE, (562, 1265, 763, 1671)),
    ("rear_jaw", SIDE, (332, 1346, 541, 1656)),
)


def camera(rest, points, view):
    yaw, pitch, height, cx, cy = view
    a, b = np.radians([yaw, pitch])
    center = (rest.max(0) + rest.min(0)) / 2
    x, y, z = (points - center).T * (height / np.ptp(rest[:, 2]))
    up = z * np.cos(b) + y * np.sin(b)
    depth = z * np.sin(b) - y * np.cos(b)
    return np.column_stack(
        (
            x * np.cos(a) + depth * np.sin(a) + cx,
            cy - up,
            depth * np.cos(a) - x * np.sin(a),
        )
    )


def left_profile(xyz, faces, heights):
    screen = camera(xyz, xyz, LOFT)
    a, b = screen[faces.ravel(), :2], screen[np.roll(faces, -1, 1).ravel(), :2]
    result = []
    for h in heights:
        pick = (a[:, 1] <= h) != (b[:, 1] <= h)
        if not pick.any():
            raise ValueError("Empty profile section")
        u, v = a[pick], b[pick]
        t = (h - u[:, 1]) / (v[:, 1] - u[:, 1])
        result.append(np.min(u[:, 0] + t * (v[:, 0] - u[:, 0])))
    return np.array(result)


def compare_loft(old, new, reference):
    # Signed difference in mm of our face scale, not a landmark displacement.
    heights = np.arange(315, 651, 5)
    guide = left_profile(*reference, heights)
    record = {}
    for name, d in (("old", old), ("new", new)):
        x = left_profile(d.points, d.faces, heights)
        deviation = (guide - x) * np.ptp(d.points[:, 2]) / LOFT[2]
        shoulder = (heights >= 335) & (heights <= 500)
        brow = (heights >= 555) & (heights <= 640)
        record[name] = {
            "shoulder_mae_mm": float(np.mean(abs(deviation[shoulder]))),
            "brow_peak_outward_mm": float(np.max(deviation[brow])),
            "brow_mae_mm": float(np.mean(abs(deviation[brow]))),
            "stations_mm": {
                str(k): float(deviation[heights == k][0])
                for k in (335, 435, 490, 580, 615)
            },
        }
    return record


def exposed(projected, triangles, ids):
    # Cull the opposite bank and the underside hidden by the cheek. Foreground
    # ink is deliberately ignored: the request concerns the skin courses.
    tri = projected[triangles]
    low, high = tri.min(1), tri.max(1)
    result = []
    for i in ids:
        x = projected[i]
        within = ((low[:, :2] <= x[:2]) & (x[:2] <= high[:, :2])).all(1)
        a, b, c = tri[within & (high[:, 2] > x[2] + 1e-4)].transpose(1, 0, 2)
        u, v, w = b - a, c - a, x - a

        def cross(p, q):
            return p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]

        area = cross(u, v)
        ok = abs(area) > 1e-8
        s = cross(w, v)[ok] / area[ok]
        t = cross(u, w)[ok] / area[ok]
        inside = (s >= -1e-8) & (t >= -1e-8) & (s + t <= 1 + 1e-8)
        out = s * u[ok, 2] + t * v[ok, 2] - w[ok, 2]
        if not np.any(inside & (out > 1e-4)):
            result.append(i)
    return np.asarray(result, dtype=int)


def arc_statistics(points, paths):
    a, b, c = points[paths].transpose(1, 0, 2)
    u, v = b - a, c - b
    h, k = np.linalg.norm(u, axis=1), np.linalg.norm(v, axis=1)
    cos = np.sum(u * v, axis=1) / (h * k)
    theta = np.degrees(np.arccos(np.clip(cos, -1, 1)))
    return {
        "median_deg": float(np.median(theta)),
        "p95_deg": float(np.percentile(theta, 95)),
        "max_deg": float(np.max(theta)),
        "pitch_ratio_p95": float(np.percentile(np.maximum(h / k, k / h), 95)),
    }


def spatial_chords(points, through, links, span):
    """Same physical length either side of each visible knot, on actual edges."""

    def endpoint(i, j):
        remaining = span
        while True:
            edge = points[j] - points[i]
            length = np.linalg.norm(edge)
            if not length > 0:
                raise ValueError("Degenerate chord edge")
            if length >= remaining:
                return points[i] + edge * (remaining / length)
            remaining -= length
            if (i, j) not in links:
                return None
            i, j = j, links[i, j]

    found = []
    for i, j, k in through:
        u, v = endpoint(j, i), endpoint(j, k)
        if u is not None and v is not None:
            found.append((points[j] - u, v - points[j]))
    a, b = np.asarray(found).transpose(1, 0, 2)
    sine = np.linalg.norm(np.cross(a, b), axis=1)
    angle = np.degrees(np.arctan2(sine, (a * b).sum(1)))
    return {
        "complete": len(angle),
        "short_or_interrupted": len(through) - len(angle),
        "p95_deg": float(np.percentile(angle, 95)),
        "max_deg": float(angle.max()),
    }


def visible_courses(d, windows):
    # Include real guide edges in continuous paths. Never bridge a pole with
    # a guessed nearest neighbour or count an export diagonal as a path.
    paths = np.array(surface_network(d.cells.tolist())[0])
    edges = {(a, b) for tri in d.skin.tolist() for a, b in pairwise(tri + tri[:1])}
    rim = {i for a, b in edges if (b, a) not in edges for i in (a, b)}
    inside = np.setdiff1d(d.skin, list(rim))
    regular = np.unique(paths[:, 1])
    for name, view, (lo, top, hi, bottom) in windows:
        rest = d.points
        pose = rest + d.moves[0] if name == "brow" else rest
        screen = camera(rest, pose, view)
        x, y, _ = screen[inside].T
        region = inside[(x >= lo) & (x <= hi) & (y >= top) & (y <= bottom)]
        visible = exposed(screen, d.skin, region)
        through = paths[np.isin(paths[:, 1], visible)]
        if not len(through):
            raise ValueError("Missing ribbon stations: " + name)
        yield name, view, screen, visible, np.setdiff1d(visible, regular), through


def region_metrics(d, windows=WINDOWS):
    out = {}
    rest = d.points
    for name, _, screen, visible, stops, through in visible_courses(d, windows):
        out[name] = {
            "interior": len(visible),
            "interruptions": len(stops),
            "paths": len(through),
            "rest_3d": arc_statistics(rest, through),
            "closed_3d": arc_statistics(rest + d.moves[1:].sum(0), through),
            "open_3d": arc_statistics(rest + d.moves[0], through),
            "projected": arc_statistics(screen[:, :2], through),
        }
    return out
