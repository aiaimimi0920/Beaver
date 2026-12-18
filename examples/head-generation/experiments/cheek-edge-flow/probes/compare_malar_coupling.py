"""Directional strain and turns on the moving lower-lid / cheek junction."""

import numpy as np

from compare_surface_finish import clearance, measures


def vertical_stations(patch, network):
    lanes = np.asarray(patch["blink"]["lanes"])
    rows = network[
        np.isin(network, lanes[:, 0]).any(1) & np.isin(network, lanes[:, 1]).any(1)
    ]
    assert rows.shape == (8, 3)
    np.testing.assert_array_equal(np.sort(rows[:, 1]), np.sort(lanes.ravel()))
    return rows


def compression_meter(rest, cells, lanes, *, expected=15):
    local = cells[np.isin(cells, lanes).any(1)]
    assert len(local) == expected
    pairs = np.stack((local, np.roll(local, 1, axis=1)), axis=2).reshape(-1, 2)
    edges = np.unique(np.sort(pairs, axis=1), axis=0)
    a, b = edges[np.isin(edges, lanes).any(1)].T
    length = np.linalg.norm(rest[a] - rest[b], axis=1)

    def tangents(p):
        # Bilinear partial derivatives at the center, up to a common scale.
        u, v, w, r = p[local].transpose(1, 0, 2)
        return np.stack((v - u + w - r, r - u + w - v), axis=2)

    _, basis = np.linalg.qr(tangents(rest))
    to_unit = np.linalg.inv(basis)

    def measure(p):
        relative = np.linalg.norm(p[a] - p[b], axis=1) / length
        stretch = np.linalg.svd(tangents(p) @ to_unit, compute_uv=False)[:, -1]
        return [
            float(relative.min()),
            float(stretch.min()),
            float(clearance(p, local).min()),
        ]

    return measure


def check_coupling(rest, blink, patch, network, cells, samples):
    vertical = vertical_stations(patch, network)
    meter = compression_meter(rest, cells, patch["blink"]["lanes"])
    for row in samples:
        states = rest + row["blink"] * blink
        turns = np.array([measures(p, vertical)[0] for p in states])
        limits = np.array([meter(p) for p in states])
        if row["blink"]:
            assert (turns[1] < turns[0]).all()
            assert (limits[1, :2] > limits[0, :2]).all(), (row["blink"], limits)
        row["vertical"] = turns.tolist()
        row["min_edge_stretch_corner"] = limits.tolist()
    assert limits[1, 2] > limits[0, 2]
    print("full closure: minimum edge, principal stretch, corner", limits)
