"""Independently trace the two jaw banks and compare both real exports in Blender."""

import numpy as np
from course_audit import normal_decay, oriented
from physical_turn import follow
from surface_overlay import directed_rim


def spacing_layout(a, index, side):
    bands = a.source["surface_bands"]
    (plan,) = [
        r for r in bands["flanks"] if side * a.points[index[r["nodes"][0]], 0] > 0
    ]
    n = index[plan["nodes"]]
    (old,) = [r for r in bands["lower_relief"] if r["side"] == side]
    s = index[old["shoulder"]]
    assert {n[0], n[5]} <= a.hard
    assert np.array_equal(s[:10], n[[1, 2, 3, 4, 6, 7, 8, 21, 22, 23]])
    # The chart can be reconstructed from continuous rows of the preceding GLB.
    rows = follow(
        a.paths,
        np.array([[n[4], n[3]], [s[10], s[11]], [s[12], s[13]], [s[18], s[17]]]),
        0,
        4,
    )
    columns = follow(
        a.paths,
        np.array([[n[4], s[10]], [n[21], n[3]], [n[1], n[2]], [s[21], s[14]]]),
        0,
        3,
    )
    np.testing.assert_array_equal(
        rows[:, :4], np.array([columns[0, :4], *columns[1:, 1:]]).T
    )
    # Two short turns along the jaw and the lower triangle pair.
    lower = follow(a.paths, [[rows[1, 4], rows[0, 4]]], 0, 1)[0, -1]
    toe = follow(a.paths, [[s[21], lower]], 0, 1)[0, -1]
    cross = follow(a.paths, [[rows[0, 4], lower]], 0, 2)[0, 2:]
    below = follow(a.paths, [[n[1], cross[0]]], 0, 1)[0, -1]
    back = follow(a.paths, [cross], 0, 1)[0, -1]
    (last,) = [
        row for row in a.cells if n[19] in row and n[20] in row and n[8] not in row
    ]
    (stop,) = [
        v
        for v in last
        if v not in (n[19], n[20]) and np.any(a.tags[(a.faces == v).any(1)] == 2)
    ]
    (outer,) = set(last) - {n[19], n[20], stop}
    middle = follow(a.paths, [[outer, stop]], 0, 1)[0]
    (j,) = [i for i in a.paths[a.paths[:, 1] != stop] if set(i[::2]) == {outer, back}]
    cuts = np.array([n[[0, 5, 6, 22]], n[[0, 22, 23, 20]], [stop, outer, n[20], n[19]]])
    free = np.unique(
        np.r_[
            s,
            rows[:2].ravel(),
            rows[2, :5],
            rows[3, :4],
            lower,
            toe,
            cross,
            below,
            back,
            outer,
            j[1],
        ]
    )
    assert len(free) == 38
    assert not a.hard.intersection(free)
    return {
        "side": side,
        "active": free.tolist(),
        "shoulder": s.tolist(),
        "front": s[[0, 3, 7, 21]].tolist(),
        "rear": n[[22, 23, 20]].tolist(),
        "cuts": cuts.tolist(),
        "rows": rows.tolist(),
        "columns": columns.tolist(),
        "lower": middle.tolist(),
    }


def check_cuts(a, b, cuts):
    """Every declared change must be the other diagonal of the very same quad."""
    changes = []
    perimeters = []
    for mesh, parity in ((a, 0), (b, 1)):
        found = set()
        rings = []
        for q in cuts:
            pair = mesh.faces[np.isin(mesh.faces, q).all(1)]
            assert len(pair) == 2 and set(pair[0]) & set(pair[1]) == set(q[parity::2])
            assert set(pair.flat) == set(q)
            rings.append(directed_rim(pair))
            found.update(map(tuple, oriented(pair)[0]))
        perimeters.append(rings)
        assert len(found) == 2 * len(cuts)
        changes.append(found)
    assert perimeters[0] == perimeters[1]
    old, new = [set(map(tuple, oriented(d.faces)[0])) for d in (a, b)]
    assert old - new == changes[0] and new - old == changes[1]


def spacing_channels(a, b, free):
    """Check actual corner channel correspondence, even at changed triangle order."""
    (old, io), (new, inew) = map(oriented, (a.faces, b.faces))
    by_key = {tuple(f): j for j, f in enumerate(old)}
    index = np.array([by_key.get(tuple(f), -1) for f in new])
    take = np.flatnonzero(index >= 0)
    src = index[take]
    assert len(np.unique(src)) == len(take) == len(a.faces) - 12
    np.testing.assert_array_equal(a.tags[src], b.tags[take])
    old_idx = src[:, None], io[src]
    new_idx = take[:, None], inew[take]
    vertices = new[take]
    fixed = ~np.isin(vertices, free)
    np.testing.assert_array_equal(a.keys[old_idx][fixed], b.keys[new_idx][fixed])
    change = a.light[old_idx] - b.light[new_idx]
    # The chart ends on the crease. Unlike the mouth patch the normals
    # on its immediate fixed neighbours can change, not their positions.
    assert not change[~np.isin(b.tags[take], [1, 2])].any()
    assert abs(change[:, :, 6:]).max() < 0.00015
    limits = {0: 4.0, 1: 1.7, 2: 0.6, 4: 0.15, 7: 0.075, 10: 0.04}
    angle, _, peaks = normal_decay(b, free, vertices, change, limits)
    crease = float(angle[np.isin(vertices, list(b.hard))].max())
    assert crease < 1
    return {
        "matched": len(src),
        "unchanged_corners": int(fixed.sum()),
        "normal_degrees_by_min_ring": peaks,
        "crease_normal_degrees": crease,
    }


def unchanged_crown(a, b):
    # Area-weighted normals are solved before compaction. Quantization
    # diagnostics can change even when the entire malar stencil is frozen.
    previous, current = (d.source["surface_crown"] for d in (a, b))
    for k in previous.keys() | current.keys():
        if k not in ("shading", "malar_step"):
            assert previous[k] == current[k], k
    assert previous["malar_step"]["panels"] == current["malar_step"]["panels"]
    for group in (current, previous):
        assert group["shading"]["fans"] == 242
        assert group["shading"]["peak_deg"][1] < 0.009
        shade = group["malar_step"]["shading"]
        assert shade["fans"] == 14 and shade["adjusted"] == 0
        assert max(shade["peak_deg"]) < 0.0022


def check_spacing(a, b, index, trace_quads):
    assert a.hard == b.hard and a.flags == b.flags and a.oral == b.oral
    assert a.sha256 != b.sha256 and b.floor > 0
    assert len(a.faces) == len(b.faces) and trace_quads(a) == trace_quads(b)
    np.testing.assert_array_equal(a.moves[1:], b.moves[1:])
    np.testing.assert_array_equal(a.cells, b.cells)
    np.testing.assert_array_equal(a.paths, b.paths)
    first, last = [d.source["surface_bands"] for d in (a, b)]
    assert {
        k: v for k, v in last.items() if k not in ("area_floor", "jaw_spacing")
    } == {k: v for k, v in first.items() if k != "area_floor"}
    unchanged_crown(a, b)
    panels = [spacing_layout(a, index, side) for side in (-1, 1)]
    controls = []
    for panel, record in zip(panels, last["jaw_spacing"], strict=True):
        assert record["side"] == panel["side"]
        for k in ("cuts", "front", "rear"):
            np.testing.assert_array_equal(index[record[k]], panel[k])
        ids = index[record["active"]]
        np.testing.assert_array_equal(np.sort(ids), panel["active"])
        assert (b.points[ids, 0] * panel["side"] > 0).all()
        for d in (a, b):
            keep = np.isin(d.faces, ids).any(1)
            assert (d.tags[keep] == 1).all()
            assert not d.moves[1:, d.faces[keep]].any()
        shift = b.points[ids] - a.points[ids]
        key = b.moves[0, ids] - a.moves[0, ids]
        values = [
            float(np.linalg.norm(r, axis=-1).max()) for r in (shift, key, shift + key)
        ]
        np.testing.assert_allclose(
            values, record["rest_key_open_mm"], rtol=0, atol=0.00026
        )
        assert max(values) < 2.0 and values[1] < 0.45
        panel["max_mm"] = values
        controls.append(np.stack((shift, key)) * [-panel["side"], 1, 1])
    np.testing.assert_allclose(*controls, rtol=0, atol=0.00026)
    free = np.concatenate([r["active"] for r in panels])
    assert len(set(free)) == 76
    for field in (a.points != b.points, a.moves[0] != b.moves[0]):
        np.testing.assert_array_equal(np.flatnonzero(field.any(1)), np.sort(free))
    check_cuts(a, b, np.vstack([r["cuts"] for r in panels]))
    return dict(
        parent_sha256=a.sha256,
        panels=panels,
        marked_edges=len(a.flags),
        **spacing_channels(a, b, free),
    )
