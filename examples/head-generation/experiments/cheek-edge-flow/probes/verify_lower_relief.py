"""Audit three compact GLBs: unchanged-key control, lower relief, coupled chin."""

import argparse
import json
from pathlib import Path

import numpy as np
from check_malar_buffer import check_mixed_keys
from chin_entry_audit import check_curve
from lower_sweep import require_entry, require_relief, sample_tracks, sweep
from mouth_audit import norm
from physical_turn import follow
from sleeve_audit import harmonic_residual
from verify_sparse_crown import channels, load_sparse


def load(report, folder):
    d = load_sparse(report, folder)
    channels(d, report)
    with np.load(report.with_suffix(".npz")) as snapshot:
        d.index = snapshot["source_to_final"]
    d.plans = d.source["surface_bands"]
    return d


def compare_channels(a, b, allowed, keyed):
    assert a.hard == b.hard and a.sha256 != b.sha256
    for name in ("rows", "cells", "paths", "faces", "tags", "index"):
        np.testing.assert_array_equal(getattr(a, name), getattr(b, name))
    np.testing.assert_array_equal(a.moves[1:], b.moves[1:])
    changed = np.flatnonzero((a.points != b.points).any(1))
    keys = np.flatnonzero((a.moves[0] != b.moves[0]).any(1))
    np.testing.assert_array_equal(changed, np.sort(allowed))
    np.testing.assert_array_equal(keys, np.sort(keyed))
    active = np.union1d(changed, keys)
    assert not a.hard.intersection(active) and not a.moves[1:, active].any()
    assert np.isin(b.tags[np.isin(b.faces, active).any(1)], [1, 2]).all()
    # Do not silently include the packed SDF projection with the author UVs.
    keep = [3, 4, 7, 8]
    np.testing.assert_array_equal(a.channels[..., keep], b.channels[..., keep])
    mask = np.isin(b.faces, changed)
    np.testing.assert_array_equal(a.channels[~mask], b.channels[~mask])
    other = ~np.isin(b.tags, [1, 2])
    np.testing.assert_array_equal(a.light[other], b.light[other])
    for d in (a, b):
        x, _, z = d.points[d.faces[mask]].T
        atlas = np.column_stack((0.5 + x / 235, 1 - (z + 21 - 1500) / 310))
        np.testing.assert_allclose(
            d.channels[mask, 5:7], atlas.clip(0, 1), atol=1e-7, rtol=0
        )
    return {
        "moved": len(changed),
        "rekeyed": len(keys),
        "max_rest_mm": float(norm(a.points - b.points).max()),
        "max_delta_mm": float(norm(a.moves[0] - b.moves[0]).max()),
        "projected_corners": int(mask.sum()),
        "non_skin_faces": int(other.sum()),
    }


def shoulder_control(d, side, expected):
    (nodes,) = [
        row["nodes"]
        for row in d.bands["flanks"]
        if side * d.points[row["nodes"][0], 0] > 0
    ]
    n = np.asarray(nodes)

    def extend(i, j):
        return follow(d.paths, np.array([[i, j]]), 0, 1)[0, -1]

    post = extend(n[21], n[3])
    cheek = extend(n[1], n[2])
    heel, stop = follow(d.paths, np.array([[cheek, post]]), 0, 2)[0, 2:]
    above, beside = extend(n[4], heel), extend(n[3], post)
    corner, front = extend(post, cheek), extend(n[3], n[2])
    extra = [
        post,
        cheek,
        heel,
        above,
        beside,
        corner,
        front,
        extend(n[2], cheek),
        extend(post, beside),
        extend(heel, above),
        extend(corner, front),
    ]
    ids = np.r_[n[1:5], n[6:9], n[20:24], extra]
    np.testing.assert_array_equal(np.sort(ids), np.sort(expected))
    assert {stop, n[5], n[0]} <= d.hard and len(set(ids)) == 22
    tris = np.array([[n[4], stop, n[5]], [n[4], n[5], n[21]], [n[21], n[5], n[0]]])
    assert all(np.isin(d.faces, row).all(1).sum() == 1 for row in tris)
    return tris


def contact(d, tris, side):
    samples = (
        d.points[tris] + np.linspace(0, 1, 33)[:, None, None, None] * d.moves[0, tris]
    )
    a, b, c = np.moveaxis(samples, 2, 0)
    normal = np.cross(b - a, c - a)
    return -side * normal[..., 1] / norm(normal)


def compare_side(a, b, c, k, side):
    plan = b.plans["lower_relief"][k]
    assert plan["side"] == side
    outer = b.index[plan["shoulder"]]
    grid = b.index[plan["support"]]
    rows = a.rows[k]
    chart = follow(a.paths, rows[:, -4:-1].T, 1, 2)
    np.testing.assert_array_equal(grid, chart[:, 2:])
    assert grid.shape == (3, 4)
    tris = shoulder_control(b, side, outer)
    before, after = [contact(d, tris, side) for d in (a, c)]
    assert (after < before).all() and after.max() < 0.03 < before.max()
    shoulder = sweep(a, c, outer, (35, 40, 112))
    axis = sweep(a, c, grid.ravel(), (20, 34, 67))
    require_relief(shoulder, False)
    require_relief(axis, True)
    base = np.r_[outer, grid.ravel()]
    assert (b.points[base, 0] * side > 0).all()
    maxima = [
        float(norm(a.points[i] - b.points[i]).max()) for i in (outer, grid.ravel())
    ]
    assert maxima[0] < 0.42 and maxima[1] < 0.05

    patch = c.plans["chin_entry"][k]
    disk = c.plans["sleeves"][k]
    assert patch["side"] == disk["side"] == side
    posts = follow(a.paths, rows[:, 1:6].T, 1, 0)
    np.testing.assert_array_equal(posts.T, c.index[patch["grid"]])
    pair = posts[1, [1, 0]]
    np.testing.assert_array_equal(pair, c.index[patch["drivers"]])
    inside = c.index[disk["inside"]]
    keyed = np.r_[pair, inside]
    spread = np.union1d(posts, inside)
    assert len(spread) == 33 and (c.points[spread, 0] * side > 0).all()
    residual = harmonic_residual(c.index[disk["cells"]], inside, c.moves[0])
    assert residual < 0.00024
    entry = sweep(b, c, posts.ravel(), (29, 44, 93))
    field = sweep(b, c, spread, (46, 66, 144))
    require_entry(entry, False)
    require_entry(field, True)
    turn = check_curve((b.points, b.moves[0]), (c.points, c.moves[0]), rows)
    return (
        base,
        posts.ravel(),
        keyed,
        {
            "side": side,
            "max_rest_mm": maxima,
            "tangent_y_peak": [float(before.max()), float(after.max())],
            "harmonic_residual_mm": float(residual),
            "tracks": sample_tracks(a, c, rows),
            "curve": turn,
            "shoulder": shoulder,
            "axis": axis,
            "entry": entry,
            "field": field,
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("control", "relief", "entry"):
        parser.add_argument(key, nargs=2, type=Path, metavar=("REPORT", "GLB_DIR"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    a, b, c = (load(*v) for v in (args.control, args.relief, args.entry))
    assert "lower_relief" not in a.plans and "chin_entry" not in b.plans
    assert b.plans["lower_relief"] == c.plans["lower_relief"]
    assert a.plans["sleeves"] == b.plans["sleeves"] == c.plans["sleeves"]
    sides = [compare_side(a, b, c, k, side) for k, side in enumerate((-1, 1))]
    relief, rest, keyed = (np.concatenate([s[i] for s in sides]) for i in range(3))
    assert (len(relief), len(rest), len(keyed)) == (68, 40, 54)
    result = {
        "sha256": [d.sha256 for d in (a, b, c)],
        "relief": compare_channels(a, b, relief, []),
        "entry": compare_channels(b, c, rest, keyed),
        "overall": compare_channels(a, c, np.r_[relief, rest], keyed),
        "mixed": check_mixed_keys(c.points, c.moves, c.cells),
        "stat_order": ["mean", "rms", "p90", "max"],
        "sides": [s[-1] for s in sides],
    }
    assert (
        result["entry"]["max_rest_mm"] < 0.16 and result["entry"]["max_delta_mm"] < 0.20
    )
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    print("LOWER_RELIEF", result["overall"], result["mixed"])


if __name__ == "__main__":
    main()
