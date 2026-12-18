"""Recover the outer eye through the exported strip and test the complete blink field."""

import numpy as np
from envelope_audit import check_projected_edit, check_rest_edit
from orbital_audit import temporal_banks
from physical_turn import follow
from surface_quality import corner_check
from temple_audit import norm


def arch_layout(d, index, side):
    row = temporal_banks(d, index, side)
    grid = np.array(row["active"])
    brow = follow(d.paths, np.array(row["posts"])[3:], 0, 2)[:, 6:]
    corner = np.array(row["canthus"])
    free = np.r_[grid, brow.ravel(), np.delete(corner, 12)]
    assert len(set(free)) == 55 and not set(free) & d.hard and corner[12] not in free
    assert (d.points[free, 0] * side > 0).all()
    # Protect the literal exit to the cheek, not just the old selection.
    crown = d.source["surface_crown"]
    for stage, name in (("malar_step", "cells"), ("orbit_finish", "active")):
        (panel,) = [p for p in crown[stage]["panels"] if p["side"] == side]
        assert not np.isin(free, panel[name]).any()
    return row, brow, free


def check_arch(a, b, index):
    panels = b.source["surface_crown"]["temple_arch"]
    assert [r["side"] for r in panels] == [-1, 1]
    result = []
    for key, panel in enumerate(panels, 1):
        side = panel["side"]
        _, _, free = arch_layout(a, index, side)
        np.testing.assert_array_equal(free, panel["active"])
        live = free[a.moves[key, free].any(1)]
        assert len(live) == 11 and (a.moves[key, live, 2] < 0).all()
        assert not np.isin(live, free[28:]).any()
        assert not a.moves[[0, 3 - key]][:, free].any()
        shift = norm(b.points[free] - a.points[free])
        np.testing.assert_allclose(shift.max(), panel["max_mm"], rtol=0, atol=1e-8)
        cells = b.cells[np.isin(b.cells, free).any(1)]
        corners = corner_check(b.points, b.moves[key], cells)
        assert not corners["uncertified"] and corners["count"] == 296
        result.append(free)
    proof, mask = check_rest_edit(a, b, "temple_arch", result, 288)
    assert proof["projected_corners"] == 660 and (b.tags[mask.any(1)] == 1).all()
    return check_arch_light(a, b, proof, mask, result)


def check_arch_light(a, b, proof, mask, result):
    # The generator keeps painted UVs fixed (not projected to new barycentrics).
    # All three charts retain their original orientation on every triangle.
    selected = mask.any(1)
    for begin in (3, 5, 7):
        x, y = [d.keys[selected, :, begin : begin + 2].astype(float) for d in (a, b)]
        u, v = [np.linalg.det(w[:, 1:] - w[:, :1]) for w in (x, y)]
        assert (np.sign(u) == np.sign(v)).all()
    angles = []
    for k, ids in enumerate(result, 1):
        ring = np.unique(b.faces[np.isin(b.faces, ids).any(1)])
        affected = np.isin(b.faces, ring)
        assert not b.moves[[0, 3 - k]][:, ring].any()
        u, v = a.light[affected], b.light[affected]
        other = np.r_[3:6, (4 - k) * 3 : (5 - k) * 3]
        assert abs(u[:, other] - v[:, other]).max() < 0.0002
        section = slice((k + 1) * 3, (k + 2) * 3)
        records = []
        for t in np.linspace(0, 1, 65):
            x, y = [w[:, :3] + t * w[:, section] for w in (u, v)]
            deg = np.degrees(np.arctan2(norm(np.cross(x, y)), (x * y).sum(-1)))
            records.append(float(deg.max()))
        assert records[0] < 0.025 and max(records) < 0.5, (records[0], max(records))
        angles.append(records)
    return dict(proof, blink_normal_error_deg=angles)


def check_glide(a, b, index):
    """Recover the moving wedge by incidence; its outer supports stay still."""
    np.testing.assert_array_equal(a.moves[0], b.moves[0])
    panels = b.source["surface_crown"]["upper_glide"]
    assert [r["side"] for r in panels] == [-1, 1]
    result, corrections, controls = [], [], []
    for key, panel in enumerate(panels, 1):
        side = panel["side"]
        row, _, arch = arch_layout(a, index, side)
        posts = np.array(row["posts"])
        live = arch[a.moves[key, arch].any(1)]
        anchors = np.r_[
            posts[1, 2:4], posts[2:4, 3:5].ravel(), posts[0, 2:5], posts[1, 4]
        ]
        ids = np.r_[live, anchors]
        assert len(live) == 11 and len(set(ids)) == 21 and set(ids) <= set(arch)
        assert set(posts[:, 0]) <= a.hard
        assert not np.isin(ids, posts[:, :2]).any()
        np.testing.assert_array_equal(ids, panel["active"])
        delta = b.moves[key] - a.moves[key]
        np.testing.assert_array_equal(np.flatnonzero(delta.any(1)), np.sort(live))
        assert (b.moves[key, live, 2] < 0).all() and (a.moves[key, live, 2] < 0).all()
        assert (
            not b.moves[key, anchors].any() and not a.moves[[0, 3 - key]][:, ids].any()
        )
        np.testing.assert_allclose(delta[ids], panel["key_delta_mm"], rtol=0, atol=1e-8)
        corrections.append(delta[ids] * [side, 1, 1])
        controls.append(ids)
        peak = float(norm(delta).max())
        full = float(norm(b.points[ids] - a.points[ids] + delta[ids]).max())
        assert peak < 0.125 and full < 0.14
        masks = np.isin(b.faces, ids)
        faces = masks.any(1)
        assert masks.sum() == 126 and faces.sum() == 64 and (b.tags[faces] == 1).all()
        cells = b.cells[np.isin(b.cells, ids).any(1)]
        corners = corner_check(b.points, b.moves[key], cells)
        assert not corners["uncertified"] and corners["count"] == 136
        ring = np.unique(b.faces[faces])
        assert not a.hard.intersection(ring)
        fixed = ~np.isin(b.faces, live)
        section = slice(9 + 3 * key, 12 + 3 * key)
        np.testing.assert_array_equal(a.keys[fixed, section], b.keys[fixed, section])
        result.append(
            {
                "side": side,
                "active": ids.tolist(),
                "key_change_mm": peak,
                "closed_mm": full,
                "corners": corners["count"],
            }
        )
    np.testing.assert_allclose(*corrections, rtol=0, atol=0.00015)
    proof, mask = check_projected_edit(a, b, "upper_glide", controls, 128)
    assert proof["max_mm"] < 0.125
    return check_arch_light(a, b, dict(proof, panels=result), mask, controls)
