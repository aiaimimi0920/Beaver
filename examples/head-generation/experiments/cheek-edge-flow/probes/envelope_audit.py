"""Rewalk the underside by exported incidence, not the generator's point IDs."""

import numpy as np
from physical_turn import follow
from temple_audit import norm


def check_layout(d, index, panel, sole):
    side = panel["side"]
    (sleeve,) = [p for p in d.source["surface_bands"]["sleeves"] if p["side"] == side]
    rails = index[sleeve["rails"]]
    cols = follow(d.paths, rails[:, -2:-5:-1].T, 0, 3)
    grid = np.array(panel["grid"])
    np.testing.assert_array_equal(grid, cols[:, 2:].T)
    follow(d.paths, grid, 0, 0)
    flank = np.array(panel["flank"])
    assert flank.shape == (16,) and sole["side"] == side
    r, inside = np.array(sole["rim"]), np.array(sole["inside"])
    np.testing.assert_array_equal(flank[[1, 2, 12, 14]], r[[8, 9, 7, 6]])
    np.testing.assert_array_equal(flank[[0, 10, 11, 13]], inside[[6, 5, 8, 4]])
    # Independent chains running through the two silhouette handoffs.
    for path in ([13, 0, 1, 8], [14, 12, 1, 3, 5, 9], [2, 3, 4], [4, 8, 15]):
        follow(d.paths, flank[path][None], 0, 0)
    cells = set(map(frozenset, d.cells))
    for q in ([0, 1, 3, 2], [1, 8, 4, 3], [2, 3, 5, 7], [12, 1, 0, 11]):
        assert frozenset(flank[q]) in cells
    anchor = set(d.faces[np.isin(d.faces, flank).any(1)].flat) & d.hard
    assert len(anchor) == 1
    for triple in ([3, 4, 5], [5, 6, 9]):
        assert frozenset(flank[triple]) | anchor in cells
    relative = np.r_[grid.ravel(), flank]
    assert len(set(relative)) == 28 and not d.hard.intersection(relative)
    assert (d.points[relative, 0] * side > 0).all()
    return relative


def check_oblique(d, panel, bank, sole, cells):
    """Rebuild the competing rims by cell incidence, including both poles."""
    e = np.array(panel["oblique"])
    assert e.shape == (21,) and e.dtype.kind in "iu"
    np.testing.assert_array_equal(e[[0, 6, 20]], sole["rim"][10:13])
    a, b, c, f, g, pole, h = e[:7]
    r, s, t, u, v, w = e[7:13]
    x, y, z, p, q, m, n, _ = e[13:]
    for cell in (
        (a, h, bank[19], bank[11]),
        (c, a, bank[11], bank[16]),
        (c, bank[16], b, x),
        (bank[16], bank[14], bank[18], b),
        (x, b, p, y),
        (b, bank[18], z, p),
        (bank[18], bank[15], pole, z),
        (pole, bank[15], bank[29], f),
        (f, bank[29], g, n),
        (bank[29], m, q, g),
        (bank[27], s, bank[3], bank[5]),
        (bank[26], v, s, bank[27]),
        (bank[26], bank[28], w, v),
        (v, w, t, r),
        (v, r, u, s),
    ):
        assert frozenset(cell) in cells
    for chain in ((h, a, c, x, y), (bank[3], s, v, w), (bank[28], w, t)):
        follow(d.paths, [chain], 0, 0)
    assert not np.isin(d.paths[:, 1], [pole, t]).any()
    return e


def polish_ids(panel):
    """The first recipe predates the extra oblique tracks."""
    base = np.r_[np.ravel(panel["grid"]), panel["flank"], panel["rear"]]
    if "oblique" not in panel:
        return base
    extra = np.array(panel["oblique"])
    assert extra.shape == (21,) and extra.dtype.kind in "iu"
    return np.r_[base, extra]


def check_polish(d, index, panel, sole):
    """Match physical cells and the unpaired port, separately from the solver walk."""
    side = panel["side"]
    prior = d.source["surface_crown"]["jaw_envelope"]
    (old,) = [p for p in prior if p["side"] == side]
    check_layout(d, index, old, sole)
    grid = np.array(panel["grid"])
    rear = np.array(panel["rear"])
    bank = np.array(panel["flank"])
    assert grid.shape == (4, 4) and rear.shape == (8,) and bank.shape == (31,)
    np.testing.assert_array_equal(grid[:, :3], old["grid"])
    np.testing.assert_array_equal(grid[1:, 3], sole["rim"][:3])
    np.testing.assert_array_equal(bank[9:25], old["flank"])
    follow(d.paths, grid, 0, 0)
    follow(d.paths, np.vstack((grid[:, :3], rear[:3])).T, 0, 0)
    follow(d.paths, rear[:6][None], 0, 0)
    n = [index[f["nodes"]] for f in d.source["surface_bands"]["flanks"]]
    (collar,) = [g for g in n if d.points[g[0], 0] * side > 0]
    np.testing.assert_array_equal(
        bank[[0, 1, 2, 3, 6, 7, 8, 15, 29, 30]],
        collar[[20, 8, 9, 19, 7, 23, 10, 1, 2, 22]],
    )
    cells = set(map(frozenset, d.cells))
    for ids in (
        [0, 1, 2, 3],
        [0, 3, 4, 5],
        [1, 6, 7, 0],
        [13, 17, 4, 5],
        [23, 25, 24, 21],
        [25, 26, 27, 24],
        [25, 23, 28, 26],
        [24, 27, 5, 17],
    ):
        assert frozenset(bank[ids]) in cells
    assert frozenset(rear[4:]) in cells
    assert frozenset([bank[23], bank[28], rear[5], rear[6]]) in cells
    assert frozenset([grid[-1, -1], rear[7], rear[3], rear[4]]) in cells
    port = bank[[2, 3, 8]]
    assert np.isin(d.faces, port).all(1).sum() == 1
    assert not (np.isin(d.cells, port).sum(1) == 3).any()
    relative = polish_ids(panel)
    if "oblique" in panel:
        check_oblique(d, panel, bank, sole, cells)
        from collections import Counter

        # This audit also runs in Blender's embedded Python (no SciPy).
        sel = set(relative)
        edge_counts = Counter(
            (min(i, j), max(i, j))
            for f in d.faces
            for i, j in zip(f, np.roll(f, 1))
            if i in sel or j in sel
        )
        assert set(edge_counts.values()) == {2}
    assert len(set(relative)) == (76 if "oblique" in panel else 55)
    assert not d.hard.intersection(relative)
    assert (d.points[relative, 0] * side > 0).all()
    return relative


def check_rest_edit(a, b, stage, controls, count):
    """Only base positions and their SDF projection may change at the controls."""
    np.testing.assert_array_equal(a.moves, b.moves)
    np.testing.assert_array_equal(a.keys[..., 12:], b.keys[..., 12:])
    return check_projected_edit(a, b, stage, controls, count)


def check_projected_edit(a, b, stage, controls, count):
    """Audit the common projection; each caller also checks its exact blink mask."""
    old, new = [d.source["surface_crown"] for d in (a, b)]
    assert new.keys() - old.keys() == {stage}
    assert old == {k: v for k, v in new.items() if k != stage}
    assert a.source["surface_bands"] == b.source["surface_bands"]
    assert a.sha256 != b.sha256 and a.hard == b.hard and a.flags == b.flags
    assert a.oral == b.oral and a.floor == b.floor
    for name in ("faces", "tags", "cells", "paths"):
        np.testing.assert_array_equal(getattr(a, name), getattr(b, name))
    moved = np.asarray(controls)
    change = b.points - a.points
    np.testing.assert_array_equal(np.flatnonzero(norm(change)), np.sort(moved.ravel()))
    error = norm(change[moved[0]] * [-1, 1, 1] - change[moved[1]])
    assert error.max() < 0.00015 and norm(change).max() < 0.25
    # No extra speech weights, UV slide or re-ordered triangle corners.
    mask = np.isin(b.faces, moved)
    touched = mask.any(1)
    assert touched.sum() == count and np.isin(b.tags[touched], [1, 2]).all()
    ring = np.unique(b.faces[touched])
    np.testing.assert_array_equal(a.keys[~mask], b.keys[~mask])
    for columns in (slice(3, 5), slice(7, 12)):
        np.testing.assert_array_equal(a.keys[..., columns], b.keys[..., columns])
    x, _, z = b.points[b.faces[mask]].T
    sdf = np.column_stack((0.5 + x / 235, 1 - (z + 21 - 1500) / 310))
    np.testing.assert_allclose(sdf, b.keys[mask, 5:7], rtol=0, atol=1e-7)
    affected = np.isin(b.faces, ring)
    np.testing.assert_array_equal(a.light[~affected], b.light[~affected])
    return {
        "parent_sha256": a.sha256,
        "moved": sorted(moved.ravel().tolist()),
        "triangles": int(touched.sum()),
        "fixed_triangles": int((~touched).sum()),
        "projected_corners": int(mask.sum()),
        "max_mm": float(norm(change).max()),
        "mirror_error_mm": float(error.max()),
    }, mask


def check_envelope(a, b, index, *, polish=False):
    stage = "jaw_polish" if polish else "jaw_envelope"
    new = b.source["surface_crown"]
    panels = new[stage]
    assert [row["side"] for row in panels] == [-1, 1]
    layout = check_polish if polish else check_layout
    controls = [
        layout(b, index, panel, sole)
        for panel, sole in zip(panels, new["chin_sole"], strict=True)
    ]
    count = {28: 184, 55: 320, 76: 412}[len(controls[0])]
    return check_speech_edit(a, b, stage, controls, count)


def check_speech_edit(a, b, stage, controls, count):
    """Measure every affected normal, not only the vertices with a new position."""
    proof, mask = check_rest_edit(a, b, stage, controls, count)
    ring = np.unique(b.faces[mask.any(1)])
    assert not b.moves[1:, ring].any()
    affected = np.isin(b.faces, ring)
    u, v = a.light[affected], b.light[affected]
    assert not np.any(abs(u[:, 6:] - v[:, 6:]) > 0.0002)
    angles = []
    for t in np.linspace(0, 1, 65):
        x, y = [n[:, :3] + t * n[:, 3:6] for n in (u, v)]
        angle = np.degrees(np.arctan2(norm(np.cross(x, y)), (x * y).sum(-1)))
        angles.append(float(angle.max()))
    assert angles[0] < 0.025 and max(angles) < 0.45, (angles[0], max(angles))
    return dict(proof, speech_normal_error_deg=angles)


def check_shoulder(a, b):
    """Reconstruct the contacts from the actual fan; the centre and jaw stay fixed."""
    crown = b.source["surface_crown"]
    panels = crown["chin_shoulder"]
    assert [r["side"] for r in panels] == [-1, 1]
    controls = []
    for row, fan, jaw in zip(
        panels, crown["chin_fan"], crown["jaw_polish"], strict=True
    ):
        assert row["side"] == fan["side"] == jaw["side"]
        ids = np.asarray(row["active"])
        assert ids.shape == (16,) and len(set(ids)) == 16
        inside, rim = np.array(fan["inside"]), np.array(fan["rim"])
        np.testing.assert_array_equal(ids[[7, 4, 3, 0, 1, 5, 6, 8, 2]], inside[15:24])
        np.testing.assert_array_equal(ids[[14, 13, 11, 9, 10, 12, 15]], rim[4:11])
        np.testing.assert_array_equal(
            follow(a.paths, ids[[[10, 1], [11, 3]]], 0, 2)[:, 2:], ids[[[2, 7], [2, 6]]]
        )
        assert not np.isin(ids, polish_ids(jaw)).any() and not a.hard.intersection(ids)
        assert (a.points[ids, 0] * row["side"] > 0).all()
        assert not np.isin(a.paths[:, 1], ids[[0, 4, 6, 7]]).any()
        cells = a.cells[np.isin(a.cells, ids).any(1)]
        assert len(cells) == 25 and (cells == ids[0]).sum() == 3
        assert frozenset(ids[:4]) in set(map(frozenset, cells))
        change = norm(b.points[ids] - a.points[ids])
        np.testing.assert_allclose(change.max(), row["max_mm"], rtol=0, atol=1e-8)
        controls.append(ids)
    stats = check_speech_edit(a, b, "chin_shoulder", controls, 94)
    assert stats["projected_corners"] == 192
    mask = np.isin(b.faces, controls).any(1)
    assert (b.tags[mask] == 1).all() and not b.hard.intersection(b.faces[mask].flat)
    for start in (3, 5, 7):
        x, y = [d.keys[mask, :, start : start + 2].astype(float) for d in (a, b)]
        det = [np.linalg.det(w[:, 1:] - w[:, :1]) for w in (x, y)]
        np.testing.assert_array_equal(*map(np.sign, det))
    return stats
