"""Independently recover the two staggered, expression-free brow reductions."""

from collections import Counter

import numpy as np
from disk_audit import boundary


def appended_brows(crown, proof, size, moves, cells):
    """Unwind only the new suffix; do not extend the dense survivor map."""
    assert ("brow_flow" in crown) == ("brow_flow" in proof)
    if "brow_flow" not in crown:
        return size
    assert "chin_shoulder" in proof
    panels = crown["brow_flow"]["panels"]
    assert [r["side"] for r in panels] == [-1, 1]
    added = [i for r in panels for i in r["appended"]]
    active = [i for r in panels for i in r["active"]]
    assert added == list(range(size - 24, size)) == proof["brow_flow"]["appended"]
    assert len(set(active)) == len(active) == 156 and set(added) <= set(active)
    assert sorted(active) == proof["brow_flow"]["active"]
    assert not moves[:, active].any() and not set(active).intersection(crown["hard"])
    np.testing.assert_array_equal(cells[:104], np.vstack([r["cells"] for r in panels]))
    return size - len(added)


def footprints(a, b, k):
    parent = a.source["surface_crown"]["panels"][k]
    plan = b.source["surface_crown"]["brow_flow"]["panels"][k]
    assert parent["side"] == plan["side"] == 2 * k - 1
    base = parent["rim"][:18]
    rails = np.asarray(parent["rails"])[:5, :10]
    body = np.r_[base, rails[:4].ravel()]
    old = np.isin(a.faces, body).all(1)
    new = np.isin(b.faces, np.r_[body, plan["appended"]]).all(1)
    assert old.sum() == 80 and new.sum() == 104
    assert np.flatnonzero(old).tolist() == plan["replaced_slots"]
    np.testing.assert_array_equal(new[: len(old)], old)
    assert boundary(a.faces[old]) == boundary(b.faces[new])
    assert (a.tags[old] == 1).all() and (b.tags[new] == 1).all()
    return old, new


def bank(a, b, k, valence):
    old, new = footprints(a, b, k)
    parent = a.source["surface_crown"]["panels"][k]
    plan = b.source["surface_crown"]["brow_flow"]["panels"][k]
    rows = plan["rows"]
    grid = np.asarray(plan["cells"])
    added = plan["appended"]
    ids = plan["active"]
    assert list(map(len, rows)) == [18, 16, 14, 12, 10, 10]
    assert rows[0] == parent["rim"][:18]
    assert len(added) == 12 and len(ids) == len(set(ids)) == 78
    assert grid.shape == (52, 4)
    for row, rail in zip(rows[1:], parent["rails"][:5], strict=True):
        assert [i for i in row if i not in added] == rail[:10]
    assert {i for row in rows[:5] for i in row} == set(b.faces[new].flat)
    assert set(grid.flat) == set(b.faces[new].flat)
    assert Counter(valence[i] for i in ids) == {3: 4, 4: 70, 5: 4}
    # Each 3-pole faces a 5-pole on the next level. They are opposite
    # corners, not a line sneaking through a triangulation diagonal.
    for j, q in enumerate(grid[-4:]):
        assert [valence[i] for i in q] == [4, 3, 4, 5]
        start = rows[j].index(q[0])
        assert rows[j][start : start + 3] == q[:3].tolist()
        assert q[3] in rows[j + 1]
    # The extent includes the two short support rows under the landing.
    old |= np.isin(a.faces, ids).any(1)
    new |= np.isin(b.faces, ids).any(1)
    assert old.sum() == 173 and new.sum() == 197
    assert boundary(a.faces[old]) == boundary(b.faces[new])
    ring = {i for i, _ in boundary(b.faces[new])}
    assert len(ring) == 43 and set(b.faces[new].flat) - ring == set(ids)
    assert not b.moves[:, np.unique(b.faces[new])].any()
    assert (b.points[ids, 0] * plan["side"] > 0).all()
    return old, new, ring


def check_brow(a, b, trace):
    prior, current = [d.source["surface_crown"] for d in (a, b)]
    assert a.source["surface_bands"] == b.source["surface_bands"]
    assert {k: v for k, v in current.items() if k != "brow_flow"} == {
        **prior,
        **{k: current[k] for k in ("cells", "paths", "coupled")},
    }
    assert a.hard == b.hard and a.flags == b.flags
    assert a.oral == b.oral and a.floor == b.floor
    assert len(b.points) == len(a.points) + 24
    assert len(b.faces) == len(a.faces) + 48 and len(b.cells) == len(a.cells) + 32
    np.testing.assert_array_equal(b.moves[:, : len(a.points)], a.moves)
    panels = current["brow_flow"]["panels"]
    assert [r["side"] for r in panels] == [-1, 1]
    added = [i for r in panels for i in r["appended"]]
    assert added == list(range(len(a.points), len(b.points)))
    active = [i for r in panels for i in r["active"]]
    assert len(set(active)) == 156 and not b.hard.intersection(active)
    assert set(added) <= set(active)
    moved = np.flatnonzero((b.points[: len(a.points)] != a.points).any(1))
    assert set(moved) == set(active) - set(added)
    unmatched = trace(a), trace(b)
    tips = {frozenset(t) for r in prior["panels"] for t in r["tips"][:8]}
    assert len(tips) == 16 and unmatched[0] - tips == unmatched[1]
    assert list(map(len, unmatched)) == [66, 50]
    valence = Counter(b.cells.ravel())
    ring = set()
    drop = np.zeros(len(a.cells), bool)
    outside = np.ones(len(a.faces), bool)
    for k in range(2):
        before, _, rim = bank(a, b, k, valence)
        ring.update(rim)
        outside &= ~before
        changed = np.isin(a.cells, np.ravel(panels[k]["cells"])).all(1)
        assert changed.sum() == 36 and not (drop & changed).any()
        drop |= changed
        arch = prior["temple_arch"][k]["active"]
        for name in ("faces", "cells", "paths"):
            x, y = [getattr(d, name) for d in (a, b)]
            np.testing.assert_array_equal(
                x[np.isin(x, arch).any(1)], y[np.isin(y, arch).any(1)]
            )
    np.testing.assert_array_equal(
        b.cells, np.vstack([*(p["cells"] for p in panels), a.cells[~drop]])
    )
    assert outside.sum() == len(b.faces) - 394
    for name in ("faces", "tags", "keys"):
        x, y = [getattr(d, name) for d in (a, b)]
        np.testing.assert_array_equal(x[outside], y[: len(x)][outside])
    error = abs(a.light[outside] - b.light[: len(outside)][outside])
    border = np.isin(a.faces[outside], list(ring))
    assert error[~border].max() == 0, error[~border].max()
    assert error[border].max() < 0.0003, error[border].max()
    return {
        "parent_sha256": a.sha256,
        "active": sorted(active),
        "appended": added,
        "unchanged_vectors_per_key": len(a.points),
        "outside_triangles": int(outside.sum()),
        "rim_normal_error": float(error[border].max()),
        "unpaired_skin_triangles": list(map(len, unmatched)),
    }
