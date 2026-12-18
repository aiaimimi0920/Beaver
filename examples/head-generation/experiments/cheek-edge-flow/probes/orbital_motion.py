"""Measure crossing, perimeter and material-space changes during a lower blink."""

import numpy as np
from compare_malar_coupling import compression_meter
from compare_orbital_turn import hinges
from compare_surface_finish import measures
from mouth_audit import norm
from physical_turn import arc_turns, follow
from verify_lid_sweep import SPANS, hinge_tracks, scan, sweep_routes

WINDOWS = (2, 4, 6, 8)


def temporal_change(before, after, cap):
    """Keep station identities: a moving peak can hide a one-frame kink."""
    assert before.shape == after.shape and before.shape[0] == 65
    change = float((after - before).max())
    assert change < cap, (change, cap)
    assert (np.linalg.norm(after, axis=1) < np.linalg.norm(before, axis=1)).all()
    speed = [float(abs(np.diff(r, axis=0)).max() * 64) for r in (before, after)]
    assert speed[1] < speed[0], speed
    return {"max_increase": change, "peak_rate": speed}


def rates(a, b, ids, expected):
    """Measure direct (not opposite-corner) influence on one ordered blink."""
    paths = a.paths[np.isin(a.paths, ids).any(1)]
    np.testing.assert_array_equal(paths, b.paths[np.isin(b.paths, ids).any(1)])
    old, new = [hinge_tracks(d.faces, ids, set()) for d in (a, b)]
    assert old[0] == new[0] and (len(paths), len(old[0])) == expected

    def sample(p, pairs):
        turns, pitch = measures(p, paths)
        return turns, np.log(pitch), hinges(p, pairs)

    records = [
        [sample(d.points + t * d.moves[0], pairs) for t in np.linspace(0, 1, 65)]
        for d, pairs in ((a, old[1]), (b, new[1]))
    ]
    limits = {}
    for j, (name, cap) in enumerate((("turn", 2), ("log_pitch", 0.05), ("fold", 1.4))):
        x, y = [np.stack([r[j] for r in group]) for group in records]
        limits[name] = temporal_change(x, y, cap)
    return limits


def orbital_motion(a, b, row):
    key = 1 if row["side"] < 0 else 2
    targets, banks, nose = sweep_routes(a, row["side"])
    stations = np.vstack((targets, nose))
    gauges = [compression_meter(d.points, d.cells, row["lanes"]) for d in (a, b)]
    folds = [hinge_tracks(d.faces, row["sweep"], d.hard) for d in (a, b)]
    assert folds[0][0] == folds[1][0]
    meters = [
        scan(d, row["sweep"], folds=pairs)[1]
        for d, (_, pairs) in zip((a, b), folds, strict=True)
    ]
    posts = follow(a.paths, row["posts"], 0, 0)
    triples = np.lib.stride_tricks.sliding_window_view(posts, 3, axis=1).reshape(-1, 3)
    arcs = [follow(a.paths, r, 0, 0) for r in row["rows"]]
    sign = np.array([1] * 5 + [-1] * 4 + [1] + [-1] * 3)
    history = []
    for i in range(65):
        t = i / 64
        poses = [d.points + t * d.moves[key] for d in (a, b)]
        turns = np.stack([measures(p, stations)[0] for p in poses])
        limits = np.stack([fn(p) for fn, p in zip(gauges, poses, strict=True)])
        columns = np.stack(
            [measures(p, triples)[0].reshape(21, 4).max(1) for p in poses]
        )
        physical = np.stack(
            [
                np.vstack(
                    [arc_turns(p, rows, WINDOWS, 513, knots=True) for rows in arcs]
                )
                for p in poses
            ]
        )
        previous = np.stack(
            [
                np.vstack(
                    [arc_turns(p, rows, SPANS, 513, knots=True) for rows in banks]
                )
                for p in poses
            ]
        )
        (old, x), (new, y) = [fn(p) for fn, p in zip(meters, poses, strict=True)]
        loss = np.array([(v - u).max() for u, v in zip(x, y, strict=True)])
        assert (turns[1] < turns[0]).all(), (t, turns)
        assert (columns[1] < columns[0]).all(), (t, columns[1] - columns[0])
        assert (physical[1] < physical[0]).all() and (previous[1] < previous[0]).all()
        if i:
            assert (limits[1] > limits[0]).all(), (t, limits)
        assert ((new - old) * sign <= 1e-8).all(), (t, (new - old) * sign)
        assert (loss < [4, 2.1, 0.07, 0.02, 0.034, 0.07]).all(), (t, loss)
        history.append(
            {
                "blink": t,
                "crossings": turns.tolist(),
                "edge_center_sine": limits.tolist(),
                "columns": columns.tolist(),
                "horizontal": physical.tolist(),
                "previous_rows": previous.tolist(),
                "sweep": [old.tolist(), new.tolist()],
                "local_losses": loss.tolist(),
            }
        )
    return history


def malar_exit(a, b, row):
    """The five retained step quads are fixed. Include their moving outside hinges."""
    from compare_surface_insets import neighborhood
    from verify_cheek_course import speech_samples

    (part,) = [
        g
        for g in a.source["surface_crown"]["malar_step"]["panels"]
        if g["side"] == row["side"]
    ]
    cells = np.array(part["cells"])
    assert cells.shape == (5, 4)
    np.testing.assert_array_equal(a.points[cells], b.points[cells])
    np.testing.assert_array_equal(a.moves[:, cells], b.moves[:, cells])
    faces = a.faces[np.isin(a.faces, cells).all(1)]
    rails = a.paths[np.isin(a.paths[:, 1], cells)]
    pairs = neighborhood(a.faces, np.unique(cells), a.hard)
    pairs = pairs[np.isin(pairs, cells).all(2).any(1)]
    assert (len(faces), len(pairs)) == (10, 17)
    old, new = [speech_samples(d, cells, rails, faces, pairs) for d in (a, b)]
    diff = np.subtract(new["peaks"], old["peaks"])
    diff[[4, 7, 9, 11, 13]] *= -1
    assert (diff <= 1e-9).all() and (diff[[0, 2, 5]] < 0).all(), diff
    return [old, new]


def blink_field(d, key):
    from copy import copy

    view = copy(d)
    view.moves = d.moves[[key]]
    return view


def mixed_drift(a, b, faces, side):
    from surface_overlay import drift_bound

    key = 1 if side < 0 else 2
    x, y = (blink_field(d, key) for d in (a, b))
    report = drift_bound(x, y, [faces, faces], side, steps=384, frontal=True)
    # Include corner motion on both source and target. The whole patch
    # can move by at most the largest vertex shift of each remaining key.
    reserve = sum(
        float(norm(d.moves[[0, 3 - key]][:, faces]).sum(0).max()) for d in (a, b)
    )
    report["other_keys_mm"] = reserve
    report["mixed_upper_mm"] = report["continuous_upper_mm"] + reserve
    return report
