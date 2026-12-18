"""Compare the append-only cheek return to a capped, tapered parent."""

from itertools import pairwise

import numpy as np
from check_malar_buffer import check_mixed_keys
from disk_audit import boundary
from field_intersections import SAMPLES
from pinna_audit import ear_attachment, ear_mask, hinge_angles, hinge_pairs
from pinna_seat_audit import peak_turn, registered_weld


def verify_return(a, b, panel):
    side = panel["side"]
    extension = panel["return"]
    slots = extension["slots"]
    extra = np.array(extension["vertices"])
    face = b.faces[slots]
    root, heel = ear_attachment(b.faces, b.tags, side)
    np.testing.assert_array_equal(root, panel["root"])
    np.testing.assert_array_equal(heel, extension["heel"])
    expected = np.r_[np.array(panel["rim"])[3:, 0], np.array(panel["rear"])[1:3, 0]]
    np.testing.assert_array_equal(heel, expected)
    assert len(heel) == 5 and (np.diff(b.points[heel, 2]) > 0).all()
    assert len(set(extra)) == 4 and not b.moves[:, extra].any()
    assert face.shape == (10, 3) and np.all(b.tags[slots] == 1)
    assert np.isin(extra, face).all() and (extra >= len(a.points)).all()
    assert len(np.unique(face)) == 11
    # The return is a disk glued along four former heel edges and two
    # former jaw edges. The remaining four segments are its new outside.
    old_border = boundary(a.faces)
    outer = boundary(face)
    glued = {edge for edge in outer if edge[::-1] in old_border}
    assert len(outer) == 10 and len(glued) == 6
    assert set(pairwise(heel[::-side])) <= glued
    assert len(outer - glued) == 4 and (outer - glued) <= boundary(b.faces)
    pairs = face[:8].reshape(4, 2, 3)
    for cell, pair in zip(extension["cells"], pairs, strict=True):
        assert boundary(pair) == set(pairwise([*cell, cell[0]]))
    assert all(not set(t) <= set(q) for t in face[8:] for q in extension["cells"])
    xyz = b.points[face]
    normals = np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0])
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    light = (normals[:, None] * b.light[slots, :, :3]).sum(2)
    assert (side * normals[:, 0] > 0.4).all() and light.min() > 0.3
    for i in np.r_[extra, heel, root[:-1]]:
        assert not np.ptp(b.light[b.faces == i], axis=0).any(), i
    assert not np.ptp(
        b.light[(b.faces == root[-1]) & (b.tags == 1)[:, None]], axis=0
    ).any()
    assert np.ptp(b.light[b.faces == root[-1], :3], axis=0).any()
    registered_weld(b, panel)
    corner = np.array(extension["cells"])
    return {
        "side": side,
        "anterior_edges": len(root) - 1,
        "posterior_edges": len(heel) - 1,
        "skin_vertices": len(extra),
        "min_light_dot": float(light.min()),
        "quad_check": check_mixed_keys(b.points, b.moves, corner),
    }


def weld_quality(a, b, panel):
    root = np.array(panel["root"])
    skin = a.faces[a.tags == 1]
    near = hinge_pairs(skin, np.isin(skin, root[:9]).any(1))
    readings = []
    for d in (a, b):
        poses = d.points + np.tensordot(SAMPLES, d.moves, axes=1)
        angles = hinge_angles(poses, skin[near])
        readings.append(
            {
                "peak_deg": float(angles.max()),
                "p95_deg": float(np.quantile(angles, 0.95, axis=1).max()),
                "root_turn_deg": peak_turn(poses[:, root[:11]]),
            }
        )
    for name in ("peak_deg", "p95_deg"):
        assert readings[1][name] < readings[0][name], readings
    assert readings[1]["root_turn_deg"] < 30
    return readings


def verify_skin(a, b, plan):
    old = a.source["surface_crown"]["pinna"]
    assert "taper" in old and "taper" not in plan
    assert a.oral == b.oral and a.hard == b.hard and a.flags == b.flags
    for key in ("free", "seat", "vault", "skin_partitions", "source_vertices"):
        assert old[key] == plan[key], key
    n, m = len(a.points), len(a.faces)
    assert len(b.points) == n + 8 and len(b.faces) == m + 20
    np.testing.assert_array_equal(a.faces, b.faces[:m])
    np.testing.assert_array_equal(a.tags, b.tags[:m])
    np.testing.assert_array_equal(a.moves, b.moves[:, :n])
    assert not b.moves[:, n:].any()
    np.testing.assert_array_equal(a.cells, b.cells[:-8])
    assert b.floor > 0 and np.isfinite(b.keys).all() and np.isfinite(b.light).all()
    for channel in (slice(3, 5), slice(7, None)):
        np.testing.assert_array_equal(a.keys[:, :, channel], b.keys[:m, :, channel])
    changed = np.flatnonzero((a.points != b.points[:n]).any(1))
    added, slots, grid, allowed, summary = [], [], [], [], []
    for prev, panel in zip(old["panels"], plan["panels"], strict=True):
        for key in (
            "side",
            "root",
            "rim",
            "rear",
            "core",
            "cells",
            "slots",
            "old_slots",
            "front",
        ):
            assert prev[key] == panel[key], key
        entry = verify_return(a, b, panel)
        entry["skin_angles"] = weld_quality(a, b, panel)
        summary.append(entry)
        patch = panel["return"]
        added.extend(patch["vertices"])
        slots.extend(patch["slots"])
        grid.extend(patch["cells"])
        side = panel["side"]
        skin = np.array(patch["skin"])
        assert np.isin(skin, a.faces[np.isin(a.tags, [1, 2])]).all()
        assert (a.points[skin, 0] * side > 20).all()
        shell = np.array(patch["sweep"])
        assert np.isin(shell, plan["free"]).all() and len(np.unique(shell)) == 110
        rim, core, rear = (np.array(panel[k]) for k in ("rim", "core", "rear"))
        controls = np.r_[
            rim[:, 1:11].ravel(),
            core[1:8, 1:5].ravel(),
            rear[1:5, 1:5].ravel(),
            rim[4:, 0],
            rear[1:5, 0],
        ]
        np.testing.assert_array_equal(sorted(shell), sorted(controls))
        allowed.extend(np.r_[skin, shell])
        # Every free crest point and the support of both blink keys stay fixed.
        top = np.intersect1d(np.unique(a.faces[ear_mask(a.tags, side)]), plan["free"])
        locked = np.setdiff1d(top, shell)
        np.testing.assert_array_equal(a.points[locked], b.points[locked])
    assert np.isin(changed, allowed).all() and not a.moves[1:, changed].any()
    np.testing.assert_array_equal(added, np.arange(n, n + 8))
    np.testing.assert_array_equal(slots, np.arange(m, m + 20))
    np.testing.assert_array_equal(grid, b.cells[-8:])
    # No extra holes or flipped half-edges outside the two attached disks.
    before, after = boundary(a.faces), boundary(b.faces)
    assert len(before - after) == 12 and len(after - before) == 8
    for i, j in before - after:
        assert (j, i) in boundary(b.faces[m:])
    for i, j in after - before:
        assert (i, j) in boundary(b.faces[m:])
    support = np.r_[changed, added]
    fixed = ~np.isin(a.faces, changed)
    np.testing.assert_array_equal(a.keys[fixed], b.keys[:m][fixed])
    mask = np.isin(b.faces, support)
    uv2 = (b.points[b.faces[mask]][:, [0, 2]] - [0, 1479]) / [235, -310] + [0.5, 1]
    np.testing.assert_allclose(
        b.keys[mask][:, 5:7], np.clip(uv2, 0, 1), rtol=0, atol=2e-7
    )
    skin = np.isin(b.tags, [1, 2])
    uv = b.keys[skin, :, 3:5]
    signed = np.linalg.det(uv[:, 1:] - uv[:, :1]) * np.where(b.tags[skin] == 1, 1, -1)
    signed *= np.sign(b.points[b.faces[skin], 0].mean(1))
    assert signed.min() > 1e-10
    # The atlas and unconnected light fans must stay intact. Blender's
    # quantizer may adjust a corner at the far end of an affected spoke.
    local = np.unique(a.faces[(~fixed).any(1)])
    away = ~np.isin(a.faces, local)
    np.testing.assert_array_equal(a.light[away], b.light[:m][away])
    cells = a.cells[np.isin(a.cells, changed).any(1)]
    old_xyz = a.points[cells]
    old_axis = np.cross(
        np.roll(old_xyz, -1, 1) - old_xyz, np.roll(old_xyz, 1, 1) - old_xyz
    ).mean(1)
    old_axis /= np.linalg.norm(old_axis, axis=1)[:, None]
    poses = b.points[cells] + np.tensordot(SAMPLES, b.moves[:, cells], axes=1)
    x, y = (np.roll(poses, i, 2) - poses for i in (-1, 1))
    signed_corner = (np.cross(x, y) * old_axis[None, :, None]).sum(-1)
    signed_corner /= np.linalg.norm(x, axis=-1) * np.linalg.norm(y, axis=-1)
    assert signed_corner.min() > 0.45, signed_corner.min()
    return {
        "support": support.tolist(),
        "seat": summary,
        "unchanged_vertices": n - len(changed),
        "unchanged_motion_vertices": n,
        "smallest_signed_uv": float(signed.min()),
        "smallest_signed_corner": float(signed_corner.min()),
        "min_mixed_triangle": b.floor,
        "quad_check": check_mixed_keys(b.points, b.moves, b.cells),
    }
