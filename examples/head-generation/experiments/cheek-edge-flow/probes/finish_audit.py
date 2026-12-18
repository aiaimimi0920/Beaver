"""Independently recover each finishing disk on the parent and compare real channels."""

import numpy as np
from course_audit import shading_limits
from jaw_spacing_audit import unchanged_crown
from physical_turn import follow


def wing_layout(d, index, side):
    bands = d.source["surface_bands"]
    (mouth,) = [r for r in bands["mouth_ribbons"] if r["side"] == side]
    rim, inner = (index[mouth[k]] for k in ("rim", "inside"))
    # Trace the three arcs directly from the outside in. Check every
    # perpendicular crossing from the original guide, in the opposite order.
    ends = np.column_stack((inner[[37, 49, 59]], rim[14:17]))
    arcs = follow(d.paths, ends, 4, 5)[:, ::-1]
    block = follow(d.paths, arcs.T, 1, 1).T
    assert block[0, 5] == rim[13] and block[0, 6] == inner[25]
    assert len(np.unique(block)) == 55
    np.testing.assert_array_equal(follow(d.paths, block[:4], 0, 0), block[:4])
    degree = np.bincount(d.cells.ravel())
    assert degree[block[4, 4]] == 5
    s = follow(d.paths, block[4:2:-1, :4].T, 3, 0)[:, :3].T[::-1]
    t = follow(d.paths, block[4:2:-1, 5:9].T, 4, 0)[:, :4].T[::-1]
    cap = follow(d.paths, t[:, :2], 4, 0)[:, :4][:, ::-1]
    join = follow(d.paths, s[:, -2:], 0, 1)[:, -1]
    sheet = np.r_[
        block[:, :9].ravel(),
        block[1:, 9],
        s.ravel(),
        t.ravel(),
        np.column_stack((join, cap[:, 1:].T)).ravel(),
        cap[:, 0],
    ]
    assert len(np.unique(sheet)) == 96
    return {
        "active": sheet.tolist(),
        "inside": arcs[:, 3:8].ravel().tolist(),
        "grid": block.tolist(),
        "rows": arcs.tolist(),
        "columns": block[:, 2:8].T.tolist(),
    }


def arc_layout(d, index, side):
    """Trace into the parent from the opposite bank, excluding split diagonals."""
    bands = d.source["surface_bands"]

    def read(key, field):
        (row,) = [t for t in bands[key] if t["side"] == side]
        return index[row[field]]

    grid = read("lip_transitions", "core")
    rim, nodes = (read("mouth_ribbons", k) for k in ("rim", "inside"))
    neighbors = {}
    for loop in d.cells:
        for i, j in zip(loop, np.roll(loop, 1), strict=True):
            neighbors.setdefault(i, set()).add(j)
            neighbors.setdefault(j, set()).add(i)

    def across(x, y, known):
        (other,) = neighbors[x] & neighbors[y] - {known}
        assert any(set(g) == {other, x, y, known} for g in d.cells)
        return other

    rows = follow(d.paths, grid[:4, ::-1], 1, 0)[:, ::-1]
    cols = follow(d.paths, grid[3:0:-1, 1:5].T, 2, 2)[:, ::-1]
    np.testing.assert_array_equal(cols[:, 1:-1].T, grid[:, 1:5])
    wrap = follow(d.paths, cols[-1:, ::-1], 0, 3)[:, ::-1]
    np.testing.assert_array_equal(wrap[0, :5], rim[26:21:-1])
    seeds = [[nodes[54], rim[23]], [nodes[52], rim[25]]]
    lips = follow(d.paths, seeds, 4, 2)[:, ::-1]
    heel, support = lips[:, 1]
    pivot = across(heel, rim[24], rim[23])
    assert pivot == across(support, rim[24], rim[25])
    end = across(grid[1, 0], grid[3, 0], grid[2, 0])
    back = across(end, grid[4, 0], grid[3, 0])
    active = np.r_[
        rows[0, 2:-1],
        rows[1:3, :-1].ravel(),
        rows[3, :4],
        end,
        back,
        wrap[0, 3::-1],
        heel,
        pivot,
        support,
        nodes[50:55],
        nodes[39:45],
        nodes[30:33],
        nodes[28:30],
    ]
    inside = np.r_[wrap[0, 4:0:-1], heel, pivot, cols[-1, 2]]
    fan = np.r_[end, grid[1:4, 0]]
    degree = np.bincount(d.cells.ravel())
    np.testing.assert_array_equal(degree[inside], [4, 4, 4, 4, 4, 5, 4])
    np.testing.assert_array_equal(degree[fan], [5, 4, 3, 4])
    assert len(set(active)) == 45 and set(np.r_[fan, inside]) <= set(active)
    assert not np.isin(active, read("chin_entry", "grid")).any()
    assert not np.isin(active, read("sleeves", "rails")).any()
    return {
        "active": active.tolist(),
        "inside": inside.tolist(),
        "fan": fan.tolist(),
        "grid": grid.tolist(),
        "rows": rows.tolist(),
        "columns": cols.tolist(),
        "wrap": wrap.tolist(),
        "lips": lips.tolist(),
    }


def check_finish(a, b, index, trace_quads):
    assert a.hard == b.hard and a.flags == b.flags and a.oral == b.oral
    assert a.sha256 != b.sha256 and b.floor > 0
    assert trace_quads(a) == trace_quads(b)
    for field in ("faces", "tags", "paths", "cells"):
        np.testing.assert_array_equal(getattr(a, field), getattr(b, field))
    np.testing.assert_array_equal(a.moves[1:], b.moves[1:])
    unchanged_crown(a, b)
    first, last = [d.source["surface_bands"] for d in (a, b)]
    (stage,) = last.keys() - first.keys()
    layout = {"upper_wing": wing_layout, "lower_arc": arc_layout}[stage]
    assert {k: v for k, v in last.items() if k not in ("area_floor", stage)} == {
        k: v for k, v in first.items() if k != "area_floor"
    }
    assert [p["side"] for p in last[stage]] == [-1, 1]
    fixed = set(b.hard)
    for jaw in first["jaw_spacing"]:
        fixed.update(index[jaw["active"]])
    if stage == "lower_arc":
        for wing in first["upper_wing"]:
            fixed.update(index[wing["active"]])
    panels, controls = [], []
    for plan in last[stage]:
        side = plan["side"]
        row = layout(a, index, side)
        for key in ("grid", "active", "inside"):
            np.testing.assert_array_equal(index[plan[key]], row[key])
        ids = row["active"]
        assert not fixed.intersection(ids)
        assert (side * b.points[ids, 0] > 0).all()
        mask = np.isin(b.faces, ids).any(1)
        assert (b.tags[mask] == 1).all()
        assert not b.moves[1:, b.faces[mask]].any()
        shift = b.points[ids] - a.points[ids]
        key = b.moves[0, ids] - a.moves[0, ids]
        controls.append(np.stack((shift, key)) * [-side, 1, 1])
        sizes = [
            float(np.linalg.norm(x, axis=1).max()) for x in (shift, key, shift + key)
        ]
        np.testing.assert_allclose(
            sizes, plan["rest_key_open_mm"], rtol=0, atol=0.00026
        )
        assert max(sizes) < 2 and sizes[1] < 0.85
        panels.append(dict(row, side=side, max_mm=sizes))

    np.testing.assert_allclose(*controls, atol=0.00026, rtol=0)
    free = np.concatenate([r["active"] for r in panels])
    for diff in (a.points != b.points, a.moves[0] != b.moves[0]):
        np.testing.assert_array_equal(np.flatnonzero(diff.any(1)), np.sort(free))
    locked = ~np.isin(b.faces, free)
    np.testing.assert_array_equal(a.keys[locked], b.keys[locked])
    return stage, dict(
        parent_sha256=a.sha256,
        panels=panels,
        marked_edges=len(b.flags),
        fixed_corners=int(locked.sum()),
        **shading_limits(b, free, b.faces, b.tags, a.light - b.light),
    )
