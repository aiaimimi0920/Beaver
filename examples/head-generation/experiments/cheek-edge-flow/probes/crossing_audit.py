"""Independently recover the ear-side crossing and check its actual exported attributes."""

import numpy as np
from physical_turn import follow
from surface_bands import surface_network
from temple_audit import interpolate, max_residual, norm


def crossing_layout(crown, paths, faces, k):
    """Walk from the old step's terminal triangle, not from the new list of controls."""
    side = 2 * k - 1
    step = crown["malar_step"]["panels"][k]
    row = crown["malar_crossing"]["panels"][k]
    assert step["side"] == row["side"] == side
    u, v = step["rim"][0], step["rim"][-1]

    def opposite(i, j, fixed):
        touched = faces[np.isin(faces, (i, j)).sum(1) == 2]
        assert len(touched) == 2
        others = set(touched.flat) - {i, j}
        assert len(others) == 2 and fixed in others
        return (others - {fixed}).pop()

    x = opposite(u, v, step["inside"][-1])
    z = opposite(v, x, u)
    y = opposite(x, z, v)
    assert row["cell"] == [v, x, y, z][::side]
    assert {v, u} <= set(crown["hard"])
    horizontal = follow(paths, [[x, y], [v, z]], 0, 2)
    vertical = follow(paths, [[y, z]], 2, 2)
    below, low, _, _, high, above = vertical[0]
    back, rear = horizontal[:, 2]
    lower, _, _, upper = follow(paths, [[back, rear]], 1, 1)[0]
    (near,) = follow(paths, [[low, lower]], 1, 0)[:, 0]
    ids = np.array([x, y, z, low, high, back, rear, near, below, above, lower, upper])
    assert len(set(ids)) == 12 and not set(crown["hard"]).intersection(ids)
    np.testing.assert_array_equal(ids, row["active"])
    return ids, horizontal, vertical


def verify_crossing_record(crown, receipt, faces, cells, points, moves):
    """Unwind only this additive pass before replaying the older weave receipt."""
    stage = "malar_crossing"
    assert (stage in crown) == (stage in receipt)
    if stage not in crown:
        return crown, cells
    proof = receipt[stage]
    assert "chin_roll" in crown and "chin_roll" in receipt
    assert proof["parent_sha256"] not in (
        receipt["sha256"][1],
        receipt["chin_roll"]["parent_sha256"],
    )
    assert len(crown[stage]["panels"]) == 2
    prior, hard = cells[:-2], set(crown["hard"])
    original, pairs = surface_network(prior, hard)
    paths, coupled = surface_network(cells, hard)
    assert set(original) < set(paths) and len(paths) == len(original) + 8
    assert len(coupled) == len(pairs) + 10
    assert proof["through"] == [len(original), len(paths)]
    assert proof["coupled"] == [len(pairs), len(coupled)]
    assert (crown["paths"], crown["coupled"]) == (len(paths), len(coupled))
    controls = []
    for k, row in enumerate(crown[stage]["panels"]):
        ids, _, _ = crossing_layout(crown, paths, faces, k)
        assert cells[-2 + k].tolist() == row["cell"] == proof["cells"][k]
        assert (points[ids, 0] * row["side"] > 0).all()
        tri = faces[np.isin(faces, ids).any(1)]
        assert len(tri) == 39 and not moves[:, tri].any()
        controls.extend(ids)
    assert len(set(controls)) == 24 and sorted(controls) == proof["moved"]
    return dict(
        crown, cells=prior.tolist(), paths=len(original), coupled=len(pairs)
    ), prior


def crossing_material(a, b, ids, side):
    mask = np.isin(b.faces, ids)
    touched = mask.any(1)
    tri = b.faces[touched]
    assert len(tri) == 39 and (b.tags[touched] == 1).all()
    assert not b.moves[:, tri].any() and np.all(side * b.points[tri, 0] > 0)
    maps, values = [], []
    for d in (a, b):
        yz = d.points[tri, 1:]
        assert (np.linalg.det(np.diff(yz, axis=1)) * side > 0).all()
        uv = d.keys[touched, :, 3:9].astype(float)
        light = d.light[touched, :, :3]
        field = np.zeros((len(d.points), 9))
        field[tri] = np.concatenate((uv, light), axis=2)
        np.testing.assert_array_equal(field[tri, :6], uv)
        np.testing.assert_allclose(field[tri, 6:], light, atol=1e-6, rtol=0)
        values.append(field)
        edges = np.diff(uv.reshape(-1, 3, 3, 2), axis=1)
        maps.append(np.linalg.det(edges.swapaxes(1, 2)))
    np.testing.assert_array_equal(*map(np.sign, maps))
    assert np.all(maps[0][:, 1] < 0)
    ratio = maps[1][:, 1] / maps[0][:, 1]
    assert ratio.min() > 0.80 and ratio.max() < 1.21
    x, y, z = b.points[ids].T
    target = interpolate(a.points[tri, 1:], np.column_stack((y, z)), values[0][tri])
    target[:, 2] = 0.5 + x / 235
    target[:, 3] = 1 - (z + 21 - 1500) / 310
    uv_error = float(np.max(abs(target[:, :6] - values[1][ids, :6])))
    left, right = target[:, 6:], values[1][ids, 6:]
    angle = np.degrees(np.arctan2(norm(np.cross(left, right)), (left * right).sum(1)))
    assert uv_error < 5e-7 and angle.max() < 0.015
    drift = max_residual(a.points[tri], b.points[tri])
    assert drift < 0.03
    return {
        "side": side,
        "max_lateral_mm": drift,
        "normal_error_deg": float(angle.max()),
        "uv_error": uv_error,
        "projection_ratio": [float(ratio.min()), float(ratio.max())],
    }


def check_crossing(a, b, trace, roll):
    old, new = (d.source["surface_crown"] for d in (a, b))
    stage = "malar_crossing"
    assert "chin_roll" in old and stage not in old and set(new) == set(old) | {stage}
    assert a.source["surface_bands"] == b.source["surface_bands"]
    assert a.sha256 != b.sha256 and a.hard == b.hard and a.flags == b.flags
    assert a.oral == b.oral and a.floor == b.floor
    for name in ("faces", "tags", "moves"):
        np.testing.assert_array_equal(getattr(a, name), getattr(b, name))
    np.testing.assert_array_equal(a.cells, b.cells[:-2])
    before, after = trace(a), trace(b)
    claims = {
        frozenset(f) for q in b.cells[-2:] for f in b.skin[np.isin(b.skin, q).all(1)]
    }
    assert len(claims) == 4 and claims <= before and after == before - claims
    ids = np.array([r["active"] for r in new[stage]["panels"]])
    delta = b.points - a.points
    moved = np.flatnonzero(norm(delta))
    np.testing.assert_array_equal(moved, np.sort(ids.ravel()))
    assert norm(delta).max() < 1.62
    assert norm(delta[ids[0]] * [-1, 1, 1] - delta[ids[1]]).max() < 0.00015
    mask = np.isin(b.faces, ids)
    np.testing.assert_array_equal(a.keys[~mask], b.keys[~mask])
    np.testing.assert_array_equal(a.keys[..., 9:], b.keys[..., 9:])
    ring = np.isin(b.faces, b.faces[mask.any(1)])
    np.testing.assert_array_equal(a.light[~ring], b.light[~ring])
    border = ring & ~mask
    assert norm((a.light - b.light)[border, :3]).max() < 0.00027
    assert abs((a.light - b.light)[ring, 3:]).max() < 0.0003
    proof = {
        "parent_sha256": a.sha256,
        "through": [len(a.paths), len(b.paths)],
        "coupled": [old["coupled"], new["coupled"]],
        "unpaired": [len(before), len(after)],
        "moved": moved.tolist(),
        "max_mm": float(norm(delta).max()),
        "cells": b.cells[-2:].tolist(),
        "material": [
            crossing_material(a, b, group, side)
            for group, side in zip(ids, (-1, 1), strict=True)
        ],
    }
    prior, _ = verify_crossing_record(
        new,
        {stage: proof, "chin_roll": roll, "sha256": [a.sha256, b.sha256]},
        b.faces,
        b.cells,
        b.points,
        b.moves,
    )
    assert old == {key: value for key, value in prior.items() if key != stage}
    return proof
