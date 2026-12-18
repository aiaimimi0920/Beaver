"""Reconstruct the live skin independently on the parent. No generator imports."""

import numpy as np
from physical_turn import follow
from surface_quality import corner_check


def sweep_chart(parent, index, side):
    plans = [
        row["orbit"]
        for row in parent.source["surface_bands"]["insets"]
        if "orbit" in row
    ]
    (plan,) = [
        row for row in plans if side * parent.points[index[row["strip"][0][0]], 0] > 0
    ]
    # Start on the short crossing beneath the outer corner and walk out in
    # BOTH directions. Recover the third trail and both fixed contact rows.
    guide = index[plan["blink"]["lanes"]]
    inner = follow(parent.paths, guide.T, 2, 17).T
    block = follow(parent.paths, inner, 2, 1)
    assert block.shape == (23, 5) and np.unique(block).size == block.size
    np.testing.assert_array_equal(
        block[:8, 2:], index[plan["blink"]["buffer"]["nodes"]]
    )
    assert parent.hard.intersection(block.flat) == set(block[:, 0])
    quads = set(map(frozenset, parent.cells))
    for j in range(len(block) - 1):
        for k in range(4):
            assert frozenset(block[j : j + 2, k : k + 2].flat) in quads
    live = np.r_[block[:, 2], block[:17, 3], block[2:8, 4]]
    assert len(live) == 46 and not set(live) & set(index[plan["locked"]])
    assert not np.isin(live, block[:, :2]).any()
    return block, guide, live


def check_lid_sweep(a, b, index):
    before, after = [d.source["surface_crown"] for d in (a, b)]
    assert {k: v for k, v in after.items() if k != "lid_sweep"} == before
    assert a.source["surface_bands"] == b.source["surface_bands"]
    assert a.hard == b.hard and a.oral == b.oral and a.floor == b.floor
    assert a.sha256 != b.sha256
    for name in ("faces", "points", "cells", "paths", "tags"):
        np.testing.assert_array_equal(getattr(a, name), getattr(b, name))
    np.testing.assert_array_equal(a.moves[0], b.moves[0])
    # Positions, UVMap, UV2, DetailUV and the entire speech key.
    np.testing.assert_array_equal(a.keys[:, :, :12], b.keys[:, :, :12])
    np.testing.assert_array_equal(a.light[:, :, :6], b.light[:, :, :6])
    rows = after["lid_sweep"]
    assert [r["side"] for r in rows] == [-1, 1]
    result = []
    for key, row in enumerate(rows, 1):
        side = row["side"]
        _, _, live = sweep_chart(a, index, side)
        active = np.array(row["active"])
        changed = np.flatnonzero((a.moves[key] != b.moves[key]).any(1))
        np.testing.assert_array_equal(changed, np.sort(live))
        np.testing.assert_array_equal(np.sort(active), changed)
        delta = b.moves[key, active] - a.moves[key, active]
        np.testing.assert_allclose(delta, row["delta_mm"], rtol=0, atol=1e-8)
        size = float(np.linalg.norm(delta, axis=1).max())
        assert 0 < size < 0.32
        mask = np.isin(a.faces, live).any(1)
        ring = np.unique(a.faces[mask])
        assert (a.tags[mask] == 1).all() and (side * a.points[ring, 0] > 0).all()
        assert not b.moves[[0, 3 - key]][:, ring].any()
        assert all((d.moves[key, active, 2] > 0).all() for d in (a, b))
        grid = b.cells[np.isin(b.cells, live).any(1)]
        corners = corner_check(b.points, b.moves[key], grid)
        assert corners["count"] == 292 and not corners["uncertified"]
        field = slice(3 + 3 * key, 6 + 3 * key)
        normal = np.linalg.norm(a.light[:, :, field] - b.light[:, :, field], axis=2)
        assert not normal[~np.isin(a.faces, ring)].any()
        assert normal.max() < 0.045
        result.append(
            {
                "side": side,
                "triangles": int(mask.sum()),
                "corners": corners["count"],
                "max_change_mm": size,
                "max_normal_chord": float(normal.max()),
            }
        )
    return {
        "parent_sha256": a.sha256,
        "active": [r["active"] for r in rows],
        "panels": result,
    }
