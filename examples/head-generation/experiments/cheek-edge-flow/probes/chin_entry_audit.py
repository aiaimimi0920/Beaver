"""An opt-in speech pass must start from a certified, otherwise identical export."""

import hashlib
import json

import numpy as np
from physical_turn import follow


def rail_motion(p, d, rows):
    sample = p[rows] + np.linspace(0, 1, 33)[:, None, None, None] * d[rows]
    segments = np.diff(sample, axis=2)
    a, b = segments[:, :, :-1], segments[:, :, 1:]
    turn = np.degrees(
        np.arctan2(np.linalg.norm(np.cross(a, b), axis=-1), (a * b).sum(-1))
    )
    gap = np.linalg.norm(np.diff(sample, axis=1), axis=-1)
    return turn, abs(np.diff(gap, axis=-1)).max()


def check_curve(before, after, rows):
    old, w0 = rail_motion(*before, rows)
    new, w1 = rail_motion(*after, rows)
    a, b = old[:, 0, 1], new[:, 0, 1]
    assert a[0] > 9 and a[-1] < 0.6
    assert b[0] < 8 and b[-1] > 2.5
    assert (np.diff(b) < 0).all() and abs(np.diff(b)).max() < abs(np.diff(a)).max()
    assert w1 < min(w0, 0.355) and new.max() < old.max()
    variance = [np.var(v[:, 0, :4], axis=1) for v in (old, new)]
    assert (variance[1][[0, -1]] < variance[0][[0, -1]]).all()
    assert variance[1].mean() < variance[0].mean()
    return {
        "entry_deg": [a.tolist(), b.tolist()],
        "peak_by_rail_deg": [v.max((0, 2)).tolist() for v in (old, new)],
        "mean_entry_variance": [float(x.mean()) for x in variance],
        "max_gap_step_mm": [float(w0), float(w1)],
    }


def check_parent(folder, receipt, current, bands, paths, kept, inspect, native):
    # Re-open both the compiled model and its passing parent snapshot. A report
    # without the post-assertion NPZ is not a successful historical comparison.
    prior, _, stats, _, cells, _ = inspect(folder)
    source = json.loads((folder / "generation_report.json").read_bytes())[
        "surface_bands"
    ]
    assert "chin_entry" not in source and "lower_relief" in source
    assert cells == bands["cells"] and source["hard"] == bands["hard"]
    assert source["sleeves"] == bands["sleeves"]
    assert source["lower_relief"] == bands["lower_relief"]
    assert json.loads(receipt.read_bytes())["candidate"] == stats
    pv, pd, _ = native(prior)
    bv, bd, _ = native(current)
    with np.load(receipt.with_suffix(".npz")) as saved:
        assert {"last", "previous", "source_stations"} <= set(saved.files)
        for key, value in (
            ("new", pv),
            ("new_open", pv + pd),
            ("new_faces", prior[2]),
            ("new_regions", prior[3]),
            ("new_cells", cells),
        ):
            np.testing.assert_array_equal(saved[key], value)
    for k in (2, 3):
        np.testing.assert_array_equal(prior[k], current[k])
    np.testing.assert_array_equal(prior[4][1:, prior[1]], current[4][1:, current[1]])
    assert [r["side"] for r in bands["chin_entry"]] == [-1, 1]
    rest, keyed, drivers, details = [], [], [], []
    for side, patch in zip((-1, 1), bands["chin_entry"], strict=True):
        (disk,) = [p for p in source["sleeves"] if p["side"] == side]
        rows = np.array([r["ids"] for r in stats[str(side)]])
        posts = follow(paths, rows[:, 1:6].T, 1, 0)
        np.testing.assert_array_equal(posts.T, patch["grid"])
        # Exactly the boundary vertices between the original cheek and the
        # disk. Never derive the exemption from the claimed list of changes.
        np.testing.assert_array_equal(
            np.isin(posts, disk["rim"]).all(1), [0, 1, 0, 0, 0]
        )
        assert np.isin(posts[2:], disk["inside"]).all()
        pair = posts[1, [1, 0]]
        np.testing.assert_array_equal(pair, patch["drivers"])
        np.testing.assert_allclose(
            bd[pair] - pd[pair], patch["speech_mm"], atol=0.00006, rtol=0
        )
        rest.extend(posts.ravel())
        drivers.extend(pair)
        keyed.extend([*pair, *disk["inside"]])
        details.append(check_curve((pv, pd), (bv, bd), rows))
    np.testing.assert_array_equal(np.flatnonzero((pv != bv).any(1)), sorted(rest))
    np.testing.assert_array_equal(np.flatnonzero((pd != bd).any(1)), sorted(keyed))
    assert len(set(rest)) == 40 and len(set(keyed)) == 54
    assert not set(bands["hard"]).intersection(rest + keyed)
    assert (current[3][np.isin(current[2], rest + keyed).any(1)] == 1).all()
    # Both disks have already passed the independent harmonic residual check.
    # Of all unrecycled points exactly four carry an intentional new signal.
    np.testing.assert_array_equal(np.intersect1d(kept, keyed), sorted(drivers))
    peak_rest = float(np.linalg.norm(pv - bv, axis=1).max())
    peak_move = float(np.linalg.norm(pd - bd, axis=1).max())
    assert peak_rest < 0.16 and peak_move < 0.20
    return pd, {
        "parent_sha256": hashlib.sha256(
            (folder / "semantic_face_export.glb").read_bytes()
        ).hexdigest(),
        "max_rest_mm": peak_rest,
        "max_delta_mm": peak_move,
        "drivers": np.asarray(drivers).tolist(),
        "sides": details,
    }
