"""Independent front-view silhouette and cheek sections on exported triangles (mm)."""

import numpy as np


def ribbon_balance(before, after):
    """Find pairs on the prior export and check both endpoints of the affine motion."""
    halves = []
    for row in sorted(after.bands["profile"], key=lambda r: r["side"]):
        steps = row["transition"].values()
        ids = np.unique(np.concatenate([s["active"] for s in steps]))
        assert not after.hard.intersection(ids)
        assert (before.points[ids, 0] * row["side"] > 0).all()
        halves.append(ids)
    left, right = halves
    mirror = [-1, 1, 1]
    gap = before.points[left, None] * mirror - before.points[right]
    pairs = np.linalg.norm(gap, axis=-1) < 0.05
    assert (pairs.sum(0) == 1).all() and (pairs.sum(1) == 1).all()
    right = right[pairs.argmax(1)]
    assert len(left) == after.bands["balance"]["pairs"]
    plans = after.bands.get("sleeves")
    if plans:
        # The original interior slots now represent a different disk. Their
        # counterparts come from the new charts, not nearest old coordinates.
        a, b = (np.array(p["inside"]) for p in plans)
        same = ~np.isin(left, a)
        np.testing.assert_array_equal(same, ~np.isin(right, b))
        left, right = left[same], right[same]
        assert len(a) == len(b) == 25
    mouth = after.bands.get("mouth_ribbons")
    if mouth:
        u, v = (np.array(p["inside"]) for p in mouth)
        same = ~np.isin(left, u)
        np.testing.assert_array_equal(same, ~np.isin(right, v))
        left, right = left[same], right[same]
        assert len(u) == len(v) == 60
    values = []
    for t in (0, 1):
        old, new = (d.points + t * d.moves[0] for d in (before, after))
        delta = (new[left] - old[left]) * mirror - (new[right] - old[right])
        peak = np.linalg.norm(delta, axis=1).max()
        diff = np.linalg.norm(new[left] * mirror - new[right], axis=1).max()
        assert peak < 0.0006 and diff < 0.05
        row = {"open": t, "max_mm": float(diff), "increment_error_mm": float(peak)}
        if plans:
            err = np.linalg.norm(new[a] * mirror - new[b], axis=1)
            assert err.max() < 0.05
            row["new_interior_max_mm"] = float(err.max())
        if mouth:
            err = np.linalg.norm(new[u] * mirror - new[v], axis=1)
            assert err.max() < 0.0005
            row["oral_interior_max_mm"] = float(err.max())
        values.append(row)
    return {"pairs": len(left), "samples": values}


def lower_envelope(points, faces, side):
    """Sample every projected edge, including occluded layers and changed diagonals."""
    x, y = points[:, 0] * side, points[:, 2]
    near = faces[(y[faces].min(1) < y.min() + 90) & (x[faces].max(1) >= 0)]
    edges = np.vstack([near[:, :2], near[:, 1:], near[:, ::2]])
    a, b = np.unique(np.sort(edges, axis=1), axis=0).T
    ok = np.abs(x[a] - x[b]) > 1.0e-7
    a, b = a[ok], b[ok]
    grid = np.arange(0, 61.25, 0.25)
    t = (grid[:, None] - x[a]) / (x[b] - x[a])
    z = np.where((t >= 0) & (t <= 1), y[a] + t * (y[b] - y[a]), np.inf).min(1)
    if not np.isfinite(z).all():
        raise ValueError("Incomplete front envelope")
    return z


def contour(points, faces, side):
    z = lower_envelope(points, faces, side)
    slope = np.rad2deg(np.arctan((z[12:] - z[:-12]) / 3))
    turn = slope[12:] - slope[:-12]
    return np.array([turn.min(), turn.max(), np.std(turn)])


def front_depth(points, faces, x, z):
    """Nearest front hit at each sample; never interpolate across an inner pocket."""
    a, b, c = np.moveaxis(points[faces], 1, 0)
    d, e = b - a, c - a
    cross = d[:, 0] * e[:, 2] - d[:, 2] * e[:, 0]
    keep = (
        (abs(cross) > 1.0e-7)
        & (points[faces, 2].min(1) <= max(z))
        & (points[faces, 2].max(1) >= min(z))
        & (points[faces, 0].min(1) <= max(x))
        & (points[faces, 0].max(1) >= min(x))
    )
    a, d, e, cross = (part[keep] for part in (a, d, e, cross))
    result = []
    for position in x:
        u = position - a[:, 0]
        h = z[:, None] - a[:, 2]
        s = (u * e[:, 2] - h * e[:, 0]) / cross
        t = (h * d[:, 0] - u * d[:, 2]) / cross
        y = np.where(
            (s >= -1.0e-8) & (t >= -1.0e-8) & (s + t <= 1 + 1.0e-8),
            a[:, 1] + s * d[:, 1] + t * e[:, 1],
            np.inf,
        )
        result.append(y.min(1))
    if not np.isfinite(result).all():
        raise ValueError("Incomplete cheek section")
    return np.array(result)


def cheek(points, faces, side):
    # All three heads share height and chin level, not shape or sample IDs.
    levels = np.arange(1561, 1596, 0.25)
    # Include the inner shoulder. Spacing the columns by 5 mm missed a
    # local inflection just below the socket, between the old samples.
    depth = front_depth(points, faces, side * np.arange(18, 50.5, 0.5), levels)
    g = np.degrees(np.arctan((depth[:, 24:] - depth[:, :-24]) / 6))
    turn = g[:, 24:] - g[:, :-24]
    sag = (depth[:, 26] + depth[:, 106]) / 2 - depth[:, 66]
    return np.stack(
        (turn.max(1), np.percentile(turn, 90, axis=1), turn.min(1), sag), axis=1
    )


def projections(before, after, ref):
    points, tri = ref
    anchor = before[0]
    ref_points = points * (np.ptp(anchor[:, 2]) / np.ptp(points[:, 2]))
    ref_points[:, 2] += anchor[:, 2].min() - ref_points[:, 2].min()
    out = []
    for side in (-1, 1):
        columns = np.array(
            [cheek(p, f, side) for p, f in (before[:2], after[:2], (ref_points, tri))]
        )
        assert (columns[1].mean(0)[:2] < columns[0].mean(0)[:2]).all()
        assert columns[1, :, 2].min() >= 0 > columns[0, :, 2].min()
        samples = []
        for t in np.linspace(0, 1, 17):
            angles = np.array(
                [contour(p + t * move, f, side) for p, f, move in (before, after)]
            )
            assert angles[1, 0] > angles[0, 0], (t, angles)
            assert angles[1, 1] < angles[0, 1] and angles[1, 2] < angles[0, 2], (
                t,
                angles,
            )
            samples.append(angles.tolist())
        out.append(
            {
                "side": side,
                "cheek_abs_x_mm": np.arange(18, 50.5, 0.5).tolist(),
                "cheek_peak_p90_min_sag": columns.tolist(),
                "reference_contour_min_max_std": contour(
                    ref_points, tri, side
                ).tolist(),
                "contour_min_max_std": samples,
            }
        )
    return out
