"""Compare the true one-ring including creases, and downstream millimetre windows."""

import numpy as np
from compare_orbital_turn import hinges
from compare_surface_finish import clearance, measures
from compare_surface_insets import neighborhood
from mouth_audit import frames
from physical_turn import arc_turns, follow


def sweep(a, b, free, counts):
    def incident(mesh):
        return mesh[np.isin(mesh, free).any(1)]

    cells, rails, faces = map(incident, (b.cells, b.paths, b.faces))
    pairs = neighborhood(b.faces, np.unique(faces), set())
    pairs = pairs[np.isin(pairs, free).any((1, 2))]
    assert (len(cells), len(rails), len(pairs)) == counts
    nodes = np.unique(np.r_[cells.ravel(), rails.ravel(), pairs.ravel()])
    assert not b.moves[1:, nodes].any()
    assert not b.hard.intersection(free)
    assert np.isin(b.tags[np.isin(b.faces, free).any(1)], [1, 2]).all()
    initial = [np.linalg.inv(np.linalg.qr(frames(d.points, cells))[1]) for d in (a, b)]

    def measure(d, inverse, t):
        p = d.points + d.moves[0] * t
        turn, ratio = measures(p, rails)
        fold = hinges(p, pairs)
        sigma = np.linalg.svd(frames(p, cells) @ inverse, compute_uv=False)
        core, tips = sigma[:, 0], sigma[:, 1:]
        stretch = [
            core[:, 1].min(),
            core[:, 0].max(),
            tips[..., 1].min(),
            tips[..., 0].max(),
        ]
        return turn, fold, ratio, clearance(p, cells).min(), np.array(stretch)

    def stats(x):
        return np.r_[x.mean(), np.sqrt(np.mean(x * x)), np.percentile(x, 90), x.max()]

    poses = []
    for t in np.linspace(0, 1, 33):
        x, y = [measure(d, inv, t) for d, inv in zip((a, b), initial, strict=True)]
        poses.append(
            {
                "mouth": float(t),
                "turn": [stats(z[0]).tolist() for z in (x, y)],
                "fold": [stats(z[1]).tolist() for z in (x, y)],
                "worst_turn_fold_ratio": [float((y[i] - x[i]).max()) for i in (0, 1)]
                + [float((y[2] / x[2]).max())],
                "peak_ratio": [float(z[2].max()) for z in (x, y)],
                "min_corner": [float(z[3]) for z in (x, y)],
                "center_corner_stretch": [z[4].tolist() for z in (x, y)],
            }
        )
    return poses


def limits(poses):
    def delta(key):
        x, y = np.moveaxis(np.array([r[key] for r in poses]), 1, 0)
        return y - x

    turn, fold = (delta(k).max(0) for k in ("turn", "fold"))
    local = np.max([r["worst_turn_fold_ratio"] for r in poses], axis=0)
    ratio = delta("peak_ratio").max()
    margin = delta("min_corner").min()
    stretch = (delta("center_corner_stretch") * [-1, 1, -1, 1]).max(0)
    return turn, fold, local, ratio, margin, stretch


def sample_tracks(a, b, rows):
    rays = follow(b.paths, rows[:, -4:-1].T, 1, 3)
    lower = np.vstack([follow(b.paths, rays[:, i][None], 2, 1) for i in (4, 5)])
    result = {}
    for key, lines, spans in (
        ("rays", rays, range(1, 17)),
        ("rails", rows, range(1, 15)),
        ("under", lower, range(1, 9)),
    ):
        values = []
        for t in np.linspace(0, 1, 17):
            x, y = [
                arc_turns(d.points + d.moves[0] * t, lines, spans, 513, knots=True)
                for d in (a, b)
            ]
            values.append(y - x)
        change = np.stack(values)
        if key == "rails":
            # The incoming arc deliberately regains a turn when fully open.
            assert (change.mean((0, 2)) < 0).all() and change.max() < 0.1
        else:
            assert (change < 0).all()
        result[key] = {
            "lines": lines.tolist(),
            "spans_mm": list(spans),
            "max_change_deg": change.max((0, 2)).tolist(),
            "mean_change_deg": change.mean((0, 2)).tolist(),
        }
    return result


def require_relief(poses, axis):
    turn, fold, local, ratio, margin, stretch = limits(poses)
    # Statistics include every through-point, every actual triangle hinge
    # (also across a hard edge), and one sample beyond the changed region.
    assert (turn < 0).all() and (fold < 0).all()
    assert ratio < 0 and margin > 0
    if axis:
        assert (local < [0.7, 0.4, 1.02]).all()
        assert stretch.max() < 0.0015
    else:
        assert (local < [0.9, 3.3, 1.06]).all()
        assert stretch.max() < 1e-10


def require_entry(poses, extended):
    turn, fold, local, ratio, margin, stretch = limits(poses)
    assert (turn[:2] < 0).all() and (fold[:2] < 0).all()
    assert (local < [2.3, 1.0, 1.04]).all()
    assert ratio < 0 and stretch.max() < 1e-10
    if extended:
        assert turn[2] < 0 and fold[2] < 0.2
        assert turn[3] < 0.01 and fold[3] < 0.01 and margin > -0.0003
    else:
        assert turn[2] < 0.25 and fold[2] < 0.2
        assert turn[3] < 0 and fold[3] < 0 and margin > 0
    before, after = np.asarray(poses[-1]["center_corner_stretch"])
    assert ((after - before) * [1, -1, 1, -1] > 0.02).all()
