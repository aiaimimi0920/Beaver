"""Reconstruct the exported lip wing from the mouth, independent of the fit grid."""

import numpy as np
from course_audit import normal_decay
from finish_audit import arc_layout, wing_layout
from temple_audit import norm


def wing_tracks(d, index, side):
    row = wing_layout(d, index, side)
    grid = np.asarray(row["grid"])
    low = arc_layout(d, index, side)
    # Derive the movable stations from lengths on each of the five
    # tracks, never from the ordering of a fit's displacement table.
    ends = (8, 9, 9, 8, 7)
    ids = np.concatenate(
        [
            lane[int(i == 0) : end]
            for i, (lane, end) in enumerate(zip(grid, ends, strict=True))
        ]
    )
    assert len(set(ids)) == 40 and not d.hard.intersection(ids)
    assert set(ids) <= set(row["active"])
    assert not np.isin(ids, low["active"]).any()
    assert not d.moves[1:, ids].any()
    assert (d.points[ids, 0] * side > 0).all()
    return row, ids


def check_wing_turn(a, b, index, trace_quads):
    old, new = [d.source["surface_crown"] for d in (a, b)]
    assert "medial_fan" in old and "wing_turn" not in old
    assert {k: v for k, v in new.items() if k != "wing_turn"} == old
    assert a.source["surface_bands"] == b.source["surface_bands"]
    assert a.sha256 != b.sha256 and a.hard == b.hard and a.flags == b.flags
    assert a.oral == b.oral and a.floor == b.floor
    assert trace_quads(a) == trace_quads(b)
    for name in ("faces", "tags", "cells", "paths", "moves"):
        np.testing.assert_array_equal(getattr(a, name), getattr(b, name))
    np.testing.assert_array_equal(a.keys[..., 9:], b.keys[..., 9:])
    plan = new["wing_turn"]
    controls = []
    for side, panel in zip((-1, 1), plan["panels"], strict=True):
        assert side == panel["side"]
        _, ids = wing_tracks(a, index, side)
        np.testing.assert_array_equal(ids, panel["active"])
        delta = b.points[ids] - a.points[ids]
        np.testing.assert_allclose(
            norm(delta).max(), panel["max_mm"], rtol=0, atol=1.0e-8
        )
        assert 0 < norm(delta).min() <= norm(delta).max() < 0.25
        controls.append(ids)
    change = b.points - a.points
    free = np.concatenate(controls)
    np.testing.assert_array_equal(np.flatnonzero(norm(change)), np.sort(free))
    symmetry = norm(change[controls[0]] * [-1, 1, 1] - change[controls[1]])
    assert symmetry.max() < 0.00015
    inside = np.isin(b.faces, free)
    tri = b.faces[inside.any(1)]
    assert len(tri) == 210 and inside.sum() == 480 and not a.hard.intersection(tri.flat)
    assert (b.tags[inside.any(1)] == 1).all() and not b.moves[1:, tri].any()
    np.testing.assert_array_equal(a.keys[~inside], b.keys[~inside])
    rim = plan["rim"]
    assert rim["fans"] == len(np.setdiff1d(tri, free)) == 54
    assert plan["shading"]["fans"] == 80
    assert 0 <= rim["peak_chord"][1] <= rim["peak_chord"][0]
    diff = a.light - b.light
    degrees, depth, peaks = normal_decay(
        b, free, b.faces, diff, {0: 2, 1: 0.7, 2: 1e-9}
    )
    assert not diff[(depth >= 2) | np.isin(b.faces, list(b.hard))].any()
    base = norm(diff[..., :3])
    assert base.max() < 0.01 and base[~inside].max() < 0.00027
    assert not diff[b.tags != 1].any()
    return {
        "parent_sha256": a.sha256,
        "moved": np.sort(free).tolist(),
        "max_mm": float(norm(change).max()),
        "mirror_error_mm": float(symmetry.max()),
        "fixed_triangles": len(b.faces) - len(tri),
        "projected_corners": int(inside.sum()),
        "normal_degrees_by_min_ring": peaks,
        "fixed_normal_chord": float(base[~inside].max()),
        "max_normal_chord": float(base.max()),
        "max_rim_angle_deg": float(degrees[depth == 1].max()),
    }
