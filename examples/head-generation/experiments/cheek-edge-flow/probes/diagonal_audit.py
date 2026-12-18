"""Verify the two triangulation changes independently of the Blender writer."""

import numpy as np
from fan_audit import atlas_stretch, light_gradient
from temple_audit import norm


def cuts(d, q, diagonal, tag):
    pair = np.flatnonzero(np.isin(d.faces, q).all(1))
    assert len(pair) == 2 and (d.tags[pair] == tag).all()
    a, b = d.faces[pair]
    assert set(a) & set(b) == set(diagonal)
    assert (np.isin(d.faces, diagonal).sum(1) == 2).sum() == 2
    boundary = {(i, j) for f in (a, b) for i, j in zip(f, np.roll(f, -1), strict=True)}
    assert len(boundary) == 6
    border = boundary - {(j, i) for i, j in boundary}
    assert len(border) == 4 and {i for i, j in border} == set(q)
    assert frozenset(q) in set(map(frozenset, d.cells))
    return pair, border


def separation(points, moves):
    """Split each diagonal at one interior point and match four subtriangles.

    The difference is affine in barycentrics and in speech. Its norm is
    bounded by the largest endpoint discrepancy at the two new knots: every
    other matched vertex is identical. This covers both directions, including
    the parts between samples, without assuming the quad is planar.
    """
    a, b, c, d = points
    basis = np.column_stack((c - a, b - d))
    uv, _, rank, _ = np.linalg.lstsq(basis, b - a, rcond=None)
    if rank != 2 or not (np.abs(uv - 0.5) < 0.5).all():
        raise ValueError("Degenerate or external diagonal match")
    u, v = uv
    weights = np.array([1 - u, v - 1, u, -v])
    gaps = [float(norm(weights @ p)) for p in (points, points + moves)]
    return weights, gaps


def field(d, q):
    values, lighting = [], []
    for i in q:
        rows = d.keys[d.faces == i]
        lights = d.light[d.faces == i]
        assert not np.ptp(rows, axis=0).any() and not np.ptp(lights, axis=0).any()
        values.append(rows[0])
        lighting.append(lights[0])
    return np.array(values), np.array(lighting)


def material(d, slots, side, tag):
    corners = d.faces[slots]
    points = d.points[corners]
    steps = np.linspace(0, 1, 65)[:, None, None, None]
    uv = d.keys[slots, :, 3:9].reshape(2, 3, 3, 2)
    areas = np.linalg.det(np.diff(uv, axis=1).swapaxes(1, 2))
    # The return faces away from the front UV2 chart. Verify orientation
    # in both layers rather than taking an unsigned area.
    direction = 1 if tag == 1 else -1
    assert (areas[:, 0] * side * direction > 1e-6).all()
    assert (areas[:, 1] * direction < -1e-6).all()
    assert not np.ptp(uv[:, :, 2], axis=(0, 1)).any()
    stretch = atlas_stretch(points, uv[:, :, 0])
    positions = points + steps * d.moves[0, corners]
    raw = d.light[slots, :, :3] + steps * d.light[slots, :, 3:6]
    assert norm(raw).min() > 0.95
    rate = light_gradient(positions, raw / norm(raw)[..., None])
    return {
        "uv_condition": stretch.tolist(),
        "light_gradient_deg_per_mm": rate.max(1).tolist(),
    }


def angle(x, y):
    return np.degrees(np.arctan2(norm(np.cross(x, y)), (x * y).sum(-1)))


def check_diagonal(a, b, trace):
    old, new = [d.source["surface_crown"] for d in (a, b)]
    assert new.keys() - old.keys() == {"jaw_diagonal"}
    assert old == {k: v for k, v in new.items() if k != "jaw_diagonal"}
    assert a.source["surface_bands"] == b.source["surface_bands"]
    assert a.sha256 != b.sha256 and a.hard == b.hard and a.flags == b.flags
    assert a.oral == b.oral and a.floor == b.floor and trace(a) == trace(b)
    for name in ("points", "moves", "cells", "paths", "tags"):
        np.testing.assert_array_equal(getattr(a, name), getattr(b, name))
    changed = np.flatnonzero((a.faces != b.faces).any(1))
    assert len(changed) == 8
    outside = np.ones(len(a.faces), bool)
    outside[changed] = False
    np.testing.assert_array_equal(a.keys[outside], b.keys[outside])
    results = []
    for (side, tag), row in zip(
        ((-1, 1), (-1, 2), (1, 1), (1, 2)), new["jaw_diagonal"], strict=True
    ):
        assert side == row["side"] and tag == row["region"]
        (prior,) = [p for p in old["jaw_envelope"] if p["side"] == side]
        if tag == 1:
            q = np.array(prior["flank"])[[2, 3, 5, 7]]
        else:
            (sole,) = [p for p in old["chin_sole"] if p["side"] == side]
            q = np.r_[np.array(prior["grid"])[-2:, -1], sole["rim"][2], sole["rim"][1]]
        assert q.tolist() == row["cell"] and not a.hard.intersection(q)
        assert (a.points[q, 0] * side > 0).all() and not a.moves[1:, q].any()
        pair, first = cuts(a, q, q[1::2], tag)
        slots, last = cuts(b, q, q[::2], tag)
        assert first == last and slots.tolist() == pair.tolist() == row["slots"]
        (before, left), (after, right) = [field(d, q) for d in (a, b)]
        np.testing.assert_array_equal(before, after)
        coef, upper = separation(b.points[q], b.moves[0, q])
        assert max(upper) < (0.36 if tag == 1 else 0.20), upper
        step = np.linspace(0, 1, 65)[:, None, None]
        x, y = [s[:, :3] + step * s[:, 3:6] for s in (left, right)]
        delta = angle(x, y).max(1)
        balance = angle(-coef[1::2] @ x[:, 1::2], coef[::2] @ y[:, ::2])
        assert delta[0] < 0.025 and delta.max() < 0.5, (delta[0], delta.max())
        assert balance.max() < 3, balance.max()
        measures = [material(d, slots, side, tag) for d in (a, b)]
        assert max(measures[1]["light_gradient_deg_per_mm"]) < 2.1
        assert max(measures[1]["uv_condition"]) < 6
        results.append(
            {
                **row,
                "continuous_upper_mm": max(upper),
                "diagonal_knots": [float(coef[2]), float(-coef[3])],
                "knot_separations_mm": upper,
                "knot_uv_difference": float(norm(coef @ before[:, 3:5])),
                "vertex_normal_deg": delta.tolist(),
                "knot_normal_deg": balance.tolist(),
                "material": measures,
            }
        )
    ids = np.unique(b.faces[changed])
    np.testing.assert_array_equal(
        sorted(i for row in results for i in row["slots"]), changed
    )
    assert len(ids) == 16
    fixed = ~np.isin(b.faces, ids)
    np.testing.assert_array_equal(a.light[fixed], b.light[fixed])
    return {
        "parent_sha256": a.sha256,
        "fixed_faces": int(outside.sum()),
        "panels": results,
    }
