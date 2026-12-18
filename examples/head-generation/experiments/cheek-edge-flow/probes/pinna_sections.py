"""Measure volume from oriented sheet intersections on registered, equal-height rays."""

import numpy as np
from pinna_audit import aligned_guide, ear_mask, extent, guide_sectors


def repeat_width(faces, yaw, pitch, rows):
    """Peak extra width, or None if the whole reverse is still facing away."""
    # Match the review pivot (Y then X in Godot, Blender z up). A single
    # outer contour can hide two front-facing banks behind one another.
    a, b = np.radians([yaw, pitch])
    c, s = np.cos(a), np.sin(a)
    u, v = np.cos(b), np.sin(b)
    x = faces @ [c, s * u, -s * v]
    y = faces @ [0, v, u]
    dx, dy = (np.roll(t, -1, axis=1) - t for t in (x, y))
    front = dx[:, 0] * dy[:, 1] - dx[:, 1] * dy[:, 0] > 0
    if not front.any():
        return None
    levels = np.linspace(y.min(), y.max(), rows + 2)[1:-1, None, None]
    # Classify endpoints, not a rounded barycentric fraction. This also
    # ignores horizontal edges and counts a shared vertex only once.
    above = y > levels
    hit = (above != np.roll(above, -1, axis=2)) & front[:, None]
    cuts = x + dx * ((levels - y) / np.where(dy != 0, dy, 1))
    low = np.where(hit, cuts, np.inf).min(2)
    high = np.where(hit, cuts, -np.inf).max(2)
    order = np.argsort(low, axis=1)
    start = np.take_along_axis(low, order, axis=1)
    end = np.take_along_axis(high, order, axis=1)
    # Count only the width already covered by earlier intervals. Sum along
    # each scanline so splitting the same strip cannot hide a long overlap.
    covered = np.maximum.accumulate(end, axis=1)[:, :-1]
    extra = np.minimum(end[:, 1:], covered) - start[:, 1:]
    return float(np.maximum(0, extra).sum(1).max())


def rear_sweep(points, triangles, rear, side):
    """Use only the reverse patch; the concha legitimately hides its far wall."""
    tri = triangles[np.isin(triangles, rear).all(1)]
    if side not in (-1, 1) or len(tri) != 2 * (len(rear) - 1) * (rear.shape[1] - 1):
        raise ValueError("Incomplete rear sheet")
    faces = points[tri[:, ::side]] * [side, 1, 1]
    views = [(a, b) for b in (-10, -5, 0, 5, 10) for a in range(111, 136)]
    rows = 131
    widths = {}
    hidden = []
    for view in views:
        width = repeat_width(faces, *view, rows)
        if width is None:
            # Near profile the front lip can still be showing while the
            # reverse has not turned into view. Never score this as zero.
            hidden.append(view)
        else:
            widths[view] = width
    # Require all 105 measurements from the first oblique through the
    # rear-root preset, even if some grazing views had no exposed triangles.
    if any(yaw >= 115 for yaw, _ in hidden):
        raise ValueError("No front-facing rear sheet in an oblique view")
    return {
        "triangles": len(tri),
        "views": len(views),
        "measured_views": len(widths),
        "fully_backfacing_deg": hidden,
        "scanlines_per_view": rows,
        "peak_view_deg": max(widths, key=widths.get),
        "peak_mm": max(widths.values()),
        "at_123_minus5_mm": widths[123, -5],
    }


def sections(points, triangles, side, heights, offsets, *, profile=False):
    """Return near, far, thickness. An open back is not a zero-thickness ear."""
    if side not in (-1, 1) or offsets.ndim != 2 or len(heights) != len(offsets):
        raise ValueError("Invalid oblique ear grid")
    # x is mirrored on the left. In either view a positive u/z triangle
    # faces the camera. Use exact axes in profile, even along a shared edge.
    x, y, z = points.T
    if profile:
        u, h = y, side * x
    else:
        u, h = (side * x + y) / np.sqrt(2), (side * x - y) / np.sqrt(2)
    faces = np.column_stack((u, h, z))[triangles[:, ::side]]
    ab, ac = faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0]
    det = ab[:, 0] * ac[:, 2] - ab[:, 2] * ac[:, 0]
    lo, hi = faces[:, :, 2].min(1), faces[:, :, 2].max(1)
    result = []
    for level, samples in zip(heights, offsets, strict=True):
        ok = (lo <= level) & (hi >= level) & (abs(det) > 1e-8)
        d = det[ok]
        du, dh, dz = faces[ok, 0].T
        x, y = samples[:, None] - du, level - dz
        s = (x * ac[ok, 2] - y * ac[ok, 0]) / d
        t = (y * ab[ok, 0] - x * ab[ok, 2]) / d
        depth = dh + s * ab[ok, 1] + t * ac[ok, 1]
        hit = (s >= -1e-9) & (t >= -1e-9) & (s + t <= 1 + 1e-9)
        near = np.max(np.where(hit & (d > 0), depth, -np.inf), axis=1, initial=-np.inf)
        far = np.min(np.where(hit & (d < 0), depth, np.inf), axis=1, initial=np.inf)
        both = np.isfinite(near) & np.isfinite(far)
        if np.any(near[both] < far[both] - 1e-7):
            raise ValueError("Inverted oblique ear section")
        result.append((near, far, near - far))
    values = np.stack(result, axis=1)
    return np.where(np.isfinite(values), values, np.nan)


def compare_sections(guide, old, new):
    # A sampled ray must actually hit the same sheet on all three
    # surfaces. Report coverage so omissions cannot masquerade as a gain.
    valid = np.isfinite(guide) & np.isfinite(old) & np.isfinite(new)
    ranges = {
        "all": (0, 37),
        "lobe": (0, 9),
        "bowl": (9, 20),
        "helix": (20, 32),
        "crest": (32, 37),
    }
    result = {}
    for name, (start, end) in ranges.items():
        row = {}
        for i, key in enumerate(("front", "rear", "thickness")):
            mask = valid[i, start:end]
            total = int(np.isfinite(guide[i, start:end]).sum())
            if not total or mask.sum() < 0.9 * total:
                raise ValueError(f"Insufficient ear coverage: {name}/{key}")
            ref, a, b = [v[i, start:end][mask] for v in (guide, old, new)]
            row[key] = {
                "guide_hits": total,
                "common_hits": int(mask.sum()),
                "old_mae_mm": float(np.mean(abs(a - ref))),
                "new_mae_mm": float(np.mean(abs(b - ref))),
            }
            if key == "thickness":
                row[key]["mean_mm"] = [float(v.mean()) for v in (ref, a, b)]
        result[name] = row
    return result


def measure_sections(a, b, vertices, triangles):
    v = aligned_guide(a.points, vertices)
    result = {"azimuth_deg": 45, "height_count": 37, "rays_per_height": 19, "sides": []}
    for side in (-1, 1):
        ear = triangles[guide_sectors(v, triangles, side)]
        lo = v[ear, 2].min()
        levels = lo + np.linspace(0.05, 0.95, 37) * np.ptp(v[ear, 2])
        right, left = extent(v, ear, side, levels, [45, 225]).T
        grid = np.linspace(-left, right, 21, axis=-1)[:, 1:-1]
        # The local neutral guide has the opposite winding to our exporter.
        reference = sections(v, ear[:, ::-1], side, levels, grid)
        pair = [
            sections(d.points, d.faces[ear_mask(d.tags, side)], side, levels, grid)
            for d in (a, b)
        ]
        rows = compare_sections(reference, *pair)
        result["sides"].append({"side": side, "regions": rows})
    return result


def evaluate_sections(a, b, vertices, triangles):
    result = measure_sections(a, b, vertices, triangles)
    for entry in result["sides"]:
        rows = entry["regions"]
        for group in rows.values():
            assert group["thickness"]["new_mae_mm"] < group["thickness"]["old_mae_mm"]
        for key in ("front", "rear"):
            assert rows["all"][key]["new_mae_mm"] < rows["all"][key]["old_mae_mm"]
    return result
