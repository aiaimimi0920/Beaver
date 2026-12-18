"""Audit one all-quad continuation on each side against the preceding real export."""

from collections import Counter

import numpy as np
from physical_turn import follow


def course_layout(data, index, side):
    """Recover the rows from the parent, never from the proposed pole edits."""
    bands = data.source["surface_bands"]
    (mouth,) = [t for t in bands["mouth_ribbons"] if t["side"] == side]
    (wing,) = [t for t in bands["lip_transitions"] if t["side"] == side]
    rim, nodes = (index[mouth[k]] for k in ("rim", "inside"))
    chart = index[wing["core"]]
    block = np.column_stack((chart[:0:-1, 4:], nodes[47:43:-1], nodes[35:31:-1]))
    columns = np.vstack(
        ([nodes[58], nodes[48]], block[:, 1:3], [chart[0, 5], nodes[43]])
    ).T
    # The inner path starts one station lower than the outer one.
    inside = np.r_[columns[0, 1:4], columns[1, 2:5]]
    top = follow(
        data.paths,
        np.array([[rim[16], rim[15]], [nodes[59], nodes[49]], [nodes[58], nodes[48]]]),
        5,
        1,
    )
    shelf = follow(data.paths, top[:2, :4].T, 4, 0)
    corner = follow(
        data.paths, np.array([[rim[15], nodes[49]], [rim[16], nodes[59]]]), 2, 0
    )
    adjacent = follow(data.paths, np.array([corner[:, 0], [nodes[37], rim[14]]]), 0, 2)
    fringe = follow(
        data.paths,
        np.array(
            [[rim[18], rim[17]], [shelf[2, 2], shelf[3, 2]], [nodes[54], rim[23]]]
        ),
        0,
        1,
    )
    free = np.unique(
        np.r_[
            chart.ravel()[1:],
            top.ravel(),
            shelf.ravel(),
            corner.ravel(),
            adjacent.ravel(),
            fringe.ravel(),
            rim[13:26],
            nodes[25],
            nodes[31:38],
            nodes[41:50],
            nodes[52:],
        ]
    )
    assert len(free) == 100 and set(inside) <= set(free)
    assert not data.hard.intersection(free)
    assert np.min(side * data.points[free, 0]) > 0
    return block, columns, inside, free


def oriented(rows):
    """Rotate to the lowest corner; do not identify a face with its reverse."""
    order = (rows.argmin(1)[:, None] + np.arange(3)) % 3
    return np.take_along_axis(rows, order, axis=1), order


def normal_decay(b, free, vertices, change, limits):
    """Bound the *posed* normals, not just the individual morph deltas."""
    posed = change.astype(float).reshape(*vertices.shape, 4, 3)
    posed[:, :, 1:] += posed[:, :, :1]
    chord = np.linalg.norm(posed, axis=-1)
    assert chord.max() < 1
    degrees = np.degrees(2 * np.arcsin(chord.max(2) / 2))
    distance = np.full(len(b.points), max(limits))
    distance[free] = 0
    for k in range(1, max(limits)):
        ring = b.faces[(distance[b.faces] < k).any(1)]
        distance[ring] = np.minimum(distance[ring], k)
    depth = distance[vertices]
    peaks = {k: float(degrees[depth >= k].max()) for k in limits}
    assert all(peaks[k] < cap for k, cap in limits.items()), peaks
    return degrees, depth, peaks


def shading_limits(b, free, vertices, tags, change):
    # profile_gradient solves one coupled derivative field for the whole
    # chart. Only the geometry stencil ends at one ring. Verify decay past
    # the stencil and require bit identity on protected and non-skin corners.
    locked = np.isin(vertices, list(b.hard)) | ~np.isin(tags, (1, 2))[:, None]
    assert not change[locked].any()
    normal = abs(change)
    assert normal[:, :, 6:].max() < 0.00015  # both blink deltas
    assert normal[tags != 1].max() < 0.00015
    limits = {0: 3, 1: 0.7, 2: 0.1, 4: 0.05, 7: 0.025, 10: 0.015}
    _, depth, peaks = normal_decay(b, free, vertices, change, limits)
    assert normal[depth >= 10].max() < 0.00015
    return {
        "normal_degrees_by_min_ring": peaks,
        "unchanged_normal_corners": int(locked.sum()),
        "outside_normal": float(normal[depth >= 2].max()),
        "far_normal": float(normal[depth >= 10].max()),
        "max_normal_component": float(normal.max()),
    }


def stable_channels(a, b, free):
    before, after = [oriented(d.faces) for d in (a, b)]
    lookup = {tuple(row): j for j, row in enumerate(before[0])}
    perm = np.array([lookup.get(tuple(row), -1) for row in after[0]])
    shared = perm >= 0
    old = perm[shared]
    assert len(np.unique(old)) == len(old) == len(a.faces) - 10
    assert len(a.faces) == len(b.faces)
    assert np.isin(b.faces[~shared], free).all()
    np.testing.assert_array_equal(a.tags[old], b.tags[shared])
    original = old[:, None], before[1][old]
    current = np.flatnonzero(shared)[:, None], after[1][shared]
    fixed = ~np.isin(after[0][shared], free)
    np.testing.assert_array_equal(a.keys[original][fixed], b.keys[current][fixed])
    change = a.light[original] - b.light[current]
    return {
        "unchanged_corners": int(fixed.sum()),
        **shading_limits(b, free, after[0][shared], b.tags[shared], change),
    }


def check_course(a, b, index, trace_quads):
    assert a.hard == b.hard and a.oral == b.oral
    assert a.sha256 != b.sha256 and b.floor > 0
    assert trace_quads(a) == trace_quads(b)
    assert (len(a.points), len(a.cells)) == (len(b.points), len(b.cells))
    assert len(b.paths) == len(a.paths) + 16
    np.testing.assert_array_equal(a.moves[1:], b.moves[1:])
    for name in (
        "retired",
        "hard",
        "jaw_bridge",
        "panels",
        "temple_return",
        "malar_step",
    ):
        assert a.source["surface_crown"][name] == b.source["surface_crown"][name], name
    bands = b.source["surface_bands"]
    assert {
        k: v
        for k, v in bands.items()
        if k not in ("cells", "paths", "coupled", "area_floor", "cheek_course")
    } == {
        k: v
        for k, v in a.source["surface_bands"].items()
        if k not in ("cells", "paths", "coupled", "area_floor")
    }
    plans = bands["cheek_course"]
    assert [z["side"] for z in plans] == [-1, 1]
    result = []
    old_cells, new_cells = [set(map(frozenset, x.cells)) for x in (a, b)]
    before, after = [set(map(tuple, oriented(x.faces)[0])) for x in (a, b)]
    for row in plans:
        side = row["side"]
        rows, cols, inside, free = course_layout(a, index, side)
        assert sorted(index[row["active"]]) == sorted(free)
        assert set(index[row["inside"]]) == set(inside)
        assert set(index[row["rim"]]) == set(
            a.cells[np.isin(a.cells, inside).any(1)].flat
        ) - set(inside)
        degrees = [Counter(d.cells.ravel()) for d in (a, b)]
        assert sorted(degrees[0][i] for i in inside) == [3, 3, 4, 4, 5, 5]
        assert all(degrees[1][i] == 4 for i in inside)
        for group in (rows, cols):
            follow(b.paths, group, 2, 2)
        for mark, faces, edits in (("source", before, after), ("split", after, before)):
            tri = set(map(tuple, oriented(index[row[mark]])[0]))
            assert len(tri) == 6 and tri <= faces and len(tri - edits) == 5
        for key, x, y in (
            ("removed", old_cells, new_cells),
            ("cells", new_cells, old_cells),
        ):
            chart = set(map(frozenset, index[row[key]]))
            assert len(chart) == 3 and chart <= x - y
        for d in (a, b):
            touched = np.isin(d.faces, free).any(1)
            assert (d.tags[touched] == 1).all()
            assert not d.moves[1:, d.faces[touched]].any()
        delta = b.points[free] - a.points[free]
        change = b.moves[0, free] - a.moves[0, free]
        sizes = [
            np.linalg.norm(x, axis=1).max() for x in (delta, change, delta + change)
        ]
        np.testing.assert_allclose(sizes, row["rest_key_open_mm"], atol=0.00025, rtol=0)
        assert max(sizes) < 2.5 and sizes[1] < 2
        result.append(
            {
                "side": side,
                "active": free.tolist(),
                "inside": inside.tolist(),
                "rows": rows.tolist(),
                "columns": cols.tolist(),
                "max_mm": list(map(float, sizes)),
            }
        )
    assert len(old_cells - new_cells) == len(new_cells - old_cells) == 6
    free = np.concatenate([r["active"] for r in result])
    for change in (a.points != b.points, a.moves[0] != b.moves[0]):
        np.testing.assert_array_equal(np.flatnonzero(change.any(1)), np.sort(free))
    return {"parent_sha256": a.sha256, "panels": result, **stable_channels(a, b, free)}
