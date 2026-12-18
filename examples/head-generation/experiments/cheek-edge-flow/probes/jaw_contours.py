"""Orthographic envelopes of exported triangle edges, including internal cuts."""

import numpy as np

GRID = np.arange(0, 61.01, 0.125)
VIEWS = (
    [(p, 0) for p in range(-12, 13, 2) if p]
    + [(0, s * a) for s in (-1, 1) for a in (*range(2, 17, 2), 20, 25)]
    + [(p, y) for p in (-8, -4, 4, 8) for y in (-16, -8, 8, 16)]
)


def lower_edge(x, y, edges, samples):
    """Evaluate every covering segment. Do not hull away a concave notch."""
    i, j = edges.T
    reverse = x[i] > x[j]
    i, j = np.where(reverse, j, i), np.where(reverse, i, j)
    starts = np.searchsorted(samples, x[i])
    counts = np.searchsorted(samples, x[j], side="right") - starts
    k = np.repeat(np.arange(len(i)), counts)
    col = np.arange(len(k)) + (starts + counts - counts.cumsum())[k]
    a, b = i[k], j[k]
    dx = x[b] - x[a]
    t = np.divide(
        samples[col] - x[a], dx, out=np.zeros_like(dx, dtype=float), where=dx != 0
    )
    heights = np.where(dx == 0, np.minimum(y[a], y[b]), y[a] + t * (y[b] - y[a]))
    z = np.full(len(samples), np.inf)
    np.minimum.at(z, col, heights)
    if not np.isfinite(z).all():
        raise ValueError("Missing silhouette segment")
    return z


def projected(xyz, edges, side, pitch, yaw):
    # Rotate about a fixed point at the chin, not about each pose's silhouette.
    # Both banks use the same local yaw sign. z translation cancels in slopes.
    sy, cy = np.sin(np.radians(yaw)), np.cos(np.radians(yaw))
    sa, ca = np.sin(np.radians(pitch)), np.cos(np.radians(pitch))
    r, h, z = (xyz - [0, -62, xyz[:, 2].min()]).T
    x = r * side * cy - h * sy
    y = z * ca + (r * side * sy + h * cy) * sa
    # Drop distant endpoints only if their entire segment is above the cut.
    near = edges[(y[edges].min(1) < 70) & (x[edges].max(1) >= 0)]
    result = lower_edge(x, y, near, GRID)
    assert result.max() < 70
    return result


def turns(z, span=3):
    n = round(span / GRID[1])
    if n < 1 or 2 * n >= len(z) or len(z) > len(GRID) or n * GRID[1] != span:
        raise ValueError("Unsupported profile span")
    slope = np.degrees(np.arctan((z[n:] - z[:-n]) / span))
    return GRID[n : len(z) - n], slope[n:] - slope[:-n]


def connections(faces):
    lines = np.vstack((faces[:, :2], faces[:, 1:], faces[:, ::2]))
    return np.unique(np.sort(lines, axis=1), axis=0)


def survey(d, side, *, neutral=False):
    edges = connections(d.faces)
    tracks = []
    for k in range(1 if neutral else 65):
        t = k / 64
        xyz = d.points + t * d.moves[0]
        for pitch, yaw in [(0, 0)] + (VIEWS if not k % 16 else []):
            profile = projected(xyz, edges, side, pitch, yaw)
            row = [k, pitch, yaw]
            for width in (2, 3, 4, 6):
                samples, change = turns(profile, width)
                i = change.argmin()
                row.extend([float(change[i]), float(samples[i])])
            tracks.append(row)
    return np.asarray(tracks)


def compare_contours(a, b, side, *, diagonal=False):
    before, after = [survey(d, side) for d in (a, b)]
    np.testing.assert_array_equal(before[:, :3], after[:, :3])
    front = (before[:, 1:3] == 0).all(1)
    assert front.sum() == 65 and (~front).sum() == 240
    front_min = after[front, 5]
    assert front_min[0] > -0.05 and front_min[32] > -0.001
    if diagonal:
        np.testing.assert_allclose(before[front], after[front], rtol=0, atol=1e-8)
    else:
        assert before[0, 5] < -2 and before[front, 5][32] < -1
    for pitch, yaw in ((8, 0), (0, 12), (0, -12)) if diagonal else ((-4, 0),):
        pose = (before[:, :3] == [0, pitch, yaw]).all(1)
        assert pose.sum() == 1
        assert (after[pose, 5] - before[pose, 5]).item() > (3.5 if diagonal else 2)
    return summarize(before, after)


def summarize(before, after):
    np.testing.assert_array_equal(before[:, :3], after[:, :3])
    front = (before[:, 1:3] == 0).all(1)
    delta = after[:, 5] - before[:, 5]
    return {
        "columns": [
            "weight_64",
            "pitch",
            "yaw",
            "turn2",
            "x2",
            "turn3",
            "x3",
            "turn4",
            "x4",
            "turn6",
            "x6",
        ],
        "front_min_deg": [float(x[front, 5].min()) for x in (before, after)],
        "oblique_min_deg": [float(x[~front, 5].min()) for x in (before, after)],
        "rms_reversal_deg": [
            float(np.mean(np.minimum(0, x[:, 5]) ** 2) ** 0.5) for x in (before, after)
        ],
        "improved": int((delta > 1e-6).sum()),
        "worsened": int((delta < -1e-6).sum()),
        "largest_loss": [x[delta.argmin()].tolist() for x in (before, after)],
        "tracks": [before.tolist(), after.tolist()],
    }
