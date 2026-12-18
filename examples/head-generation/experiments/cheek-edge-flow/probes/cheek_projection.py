"""Orthographic checks of the earless outline and the actual rear reveal."""

import numpy as np
from pinna_audit import aligned_guide, ear_mask, guide_sectors


def outline(projected, faces, levels):
    """Intersect the triangle edges at each height. Do not fit a convex hull."""
    edges = np.vstack([faces[:, [i, (i + 1) % 3]] for i in range(3)])
    edges = np.unique(np.sort(edges, axis=1), axis=0)
    a, b = np.moveaxis(projected[edges, :2], 1, 0)
    nonflat = abs(b[:, 1] - a[:, 1]) > 1e-10
    a, b = a[nonflat], b[nonflat]
    lower = np.minimum(a[:, 1], b[:, 1])
    upper = np.maximum(a[:, 1], b[:, 1])
    row, edge = np.nonzero((levels[:, None] >= lower) & (levels[:, None] <= upper))
    d = b[edge] - a[edge]
    x = a[edge, 0] + (levels[row] - a[edge, 1]) * d[:, 0] / d[:, 1]
    result = np.full(len(levels), -np.inf)
    np.maximum.at(result, row, x)
    if not np.isfinite(result).all():
        raise ValueError("Missing height in the projected surface")
    return result


def near_sheet(projected, faces, levels, columns):
    """Closest double-sided hit, or -inf. The review material draws both sides."""
    depth = np.full((len(levels), len(columns)), -np.inf)
    triangles = projected[faces]
    lo, hi = triangles[:, :, 1].min(1), triangles[:, :, 1].max(1)
    for row, h in enumerate(levels):
        active = (lo <= h) & (h <= hi)
        if not active.any():
            continue
        a, b, c = np.moveaxis(triangles[active], 1, 0)
        b, c = b - a, c - a
        u, v = columns[:, None] - a[:, 0], h - a[:, 1]
        det = b[:, 0] * c[:, 1] - c[:, 0] * b[:, 1]
        good = abs(det) > 1e-9
        divisor = np.where(good, det, 1)
        s = (u * c[:, 1] - v * c[:, 0]) / divisor
        t = (v * b[:, 0] - u * b[:, 1]) / divisor
        hit = good & (s >= -1e-8) & (t >= -1e-8) & (s + t <= 1 + 1e-8)
        d = a[:, 2] + s * b[:, 2] + t * c[:, 2]
        depth[row] = np.where(hit, d, -np.inf).max(1)
    return depth


def rear_view(points, side, yaw=123, pitch=-9):
    # Same composition as the viewer: yaw about the vertical after pitch.
    a, b = np.radians([yaw, pitch])
    u = [np.cos(a), np.sin(a) * np.cos(b), -np.sin(a) * np.sin(b)]
    v = [0, np.sin(b), np.cos(b)]
    return (points * [side, 1, 1]) @ np.array([u, v, np.cross(u, v)]).T


def reveal(data, side):
    guide, _, ear = data["guide"]
    image = rear_view(guide, side)
    baseline = image[ear, 1].min()
    levels = baseline + np.linspace(0.6, 9.2, 44)
    center = image[ear, 0].max()
    step = 0.05
    columns = center + np.arange(-48, 6, step)
    metrics = {}
    widths = {}
    for key, (p, f, g) in data.items():
        local = f[(p[f, 0] * side > 28).all(1)]
        image = rear_view(p, side)
        widths[key] = outline(image, local, levels) - outline(image, g, levels)
        skin, lobe = (near_sheet(image, t, levels, columns) for t in (local, g))
        behind = np.isfinite(skin) & (lobe > skin + 0.02)
        if not behind.any():
            raise ValueError("No cheek behind the lobe")
        metrics[key] = {
            "mean_reveal_mm": float(widths[key].mean()),
            "heel_reveal_mm": float(widths[key][0]),
            "exit_reveal_mm": float(widths[key][-1]),
            "mean_hidden_mm": float(step * behind.sum(1).mean()),
            "median_hidden_depth_mm": float(np.median(lobe[behind] - skin[behind])),
            "mae_mm": float(abs(widths[key] - widths["guide"]).mean()),
        }
    new = metrics["new"]
    assert new["mae_mm"] < min(0.45, metrics["old"]["mae_mm"]), metrics
    assert (np.diff(widths["new"]) < 0).all() and widths["new"][-1] > 0, metrics
    assert new["mean_hidden_mm"] > 0.55 and new["median_hidden_depth_mm"] > 5, metrics
    return metrics


def curvature(curve, step):
    angles = np.degrees(np.arctan(np.diff(curve) / step))
    bends = np.diff(angles)
    return {
        "reverse_sum_deg": float(np.maximum(0, bends).sum()),
        "peak_turn_deg": float(abs(bends).max()),
    }


def earless(data, side):
    guide, _, ear = data["guide"]
    base = guide[ear, 2].min()
    step = 0.25
    heights = np.arange(-60, 164, step)
    profiles = {}
    for name, (p, f, _) in data.items():
        local = f[(p[f, 0] * side > 0).any(1)]
        profiles[name] = outline(p[:, [0, 2]] * [side, 1], local, base + heights)
    comparisons = {}
    for label, lo, hi in (("face", -60, 164), ("cheek", -20, 61), ("temple", 61, 146)):
        use = (heights >= lo) & (heights < hi)
        ref = profiles["guide"][use]
        row = {}
        for name, x in profiles.items():
            error = abs(x[use] - ref)
            row[name] = {
                **curvature(x[use], step),
                "mae_mm": float(error.mean()),
                "max_mm": float(error.max()),
            }
        if label == "cheek":
            assert row["new"]["max_mm"] < 0.8 and row["new"]["mae_mm"] < 0.32, row
        if label == "face":
            assert row["new"]["reverse_sum_deg"] < 0.05, row
        assert row["new"]["mae_mm"] < row["old"]["mae_mm"], row
        comparisons[label] = row
    return comparisons


def projection_report(a, b, vertices, triangles):
    v = aligned_guide(a.points, vertices)
    rows = []
    for side in (-1, 1):
        mask = guide_sectors(v, triangles, side)
        data = {"guide": (v, triangles[~mask], triangles[mask])}
        for name, d in (("old", a), ("new", b)):
            skin = d.faces[np.isin(d.tags, [1, 2])]
            data[name] = (d.points, skin, d.faces[ear_mask(d.tags, side)])
        rows.append(
            {"side": side, "front": earless(data, side), "rear": reveal(data, side)}
        )
    return {"front_step_mm": 0.25, "rear_deg": [123, -9], "sides": rows}
