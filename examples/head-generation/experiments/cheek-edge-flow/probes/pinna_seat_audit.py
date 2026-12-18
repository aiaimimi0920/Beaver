"""Additional same-chart checks for the lower weld, cheek and expression streams."""

from itertools import pairwise

import numpy as np
from check_malar_buffer import check_mixed_keys
from disk_audit import boundary
from field_intersections import SAMPLES
from pinna_audit import hinge_angles, hinge_pairs


def registered_weld(data, panel):
    """Relate the authored targets to the welded GLB, including the bridge."""
    name = f"Ear hollow pinna {panel['side']}"
    (fit,) = [row for row in data.source["ear_root_fit"] if row["name"] == name]
    (seam,) = [row for row in data.source["ear_shared_seams"] if row["name"] == name]
    assert fit["root_vertices"] == 16 and seam["shared_manifold_root_edges"] == 15
    assert seam["edge_face_usage"] == [2]
    targets = np.asarray([fit["lower_bridge_root_position"], *fit["root_positions"]])
    assert targets.shape == (17, 3)
    np.testing.assert_allclose(
        targets * 1000 - [0, 0, 21],
        data.points[panel["root"][:-1]],
        rtol=0,
        atol=0.002,
    )
    return targets


def same_chart(a, b, plan):
    old = a.source["surface_crown"]["pinna"]
    capped = "caps" in plan
    retained = list(range(9, 14)) if capped else [0, *range(9, 17)]
    for field in ("source_vertices", "free", "skin_partitions"):
        assert old[field] == plan[field], field
    assert a.flags == b.flags and a.hard == b.hard
    np.testing.assert_array_equal(a.moves, b.moves)
    np.testing.assert_array_equal(a.tags, b.tags)
    assert len(plan["free"]) == 428
    for before, after in zip(old["panels"], plan["panels"], strict=True):
        for field in (
            "side",
            "root",
            "core",
            "rim",
            "rear",
            "cells",
            "slots",
            "front",
            "old_slots",
        ):
            assert before[field] == after[field], field
        prior = registered_weld(a, before)
        current = registered_weld(b, after)
        np.testing.assert_array_equal(prior[1:9], after["seat_input"])
        np.testing.assert_array_equal(prior[retained], current[retained])
        cells = before["cells"]
        triangles = a.faces[before["slots"]].reshape(-1, 2, 3)
        for cell, pair in zip(cells, triangles, strict=True):
            assert boundary(pair) == set(pairwise([*cell, cell[0]]))
    roots = np.array([p["root"] for p in old["panels"]])
    joints = roots[:, 1:9]
    np.testing.assert_array_equal(joints, plan["seat"])
    if capped:
        np.testing.assert_array_equal(
            [p["weld"] for p in plan["caps"]], roots[:, np.r_[0:3, 14:18]]
        )
        joints = roots[:, np.r_[0:9, 14:18]]
    else:
        np.testing.assert_array_equal(
            a.points[roots[:, [0, -1]]], b.points[roots[:, [0, -1]]]
        )
    travel = np.linalg.norm(b.points[joints] - a.points[joints], axis=2)
    assert (travel > 0).all() and travel.max() < 7.5
    # Only the terminals touch the open boundary. Its connectivity cannot
    # change, including the entire run under the jaw and chin.
    edges = boundary(a.faces)
    assert edges == boundary(b.faces)
    opened = {v for e in edges for v in e}
    allowed = set(roots[:, [0, -1]].ravel()) if capped else set()
    assert opened.intersection(joints.ravel()) == allowed
    return joints


def peak_turn(curve):
    step = np.diff(curve, axis=-2)
    length = np.linalg.norm(step, axis=-1, keepdims=True)
    if not (length > 0).all():
        raise ValueError("Collapsed attachment segment")
    step = step / length
    dot = (step[..., 1:, :] * step[..., :-1, :]).sum(-1)
    return float(np.degrees(np.arccos(np.clip(dot, -1, 1))).max())


def rear_heel_turn(curve, side):
    # Project the six free-edge stations at 135 degrees. This is a course,
    # not necessarily the silhouette: another triangle can hide part of it.
    x, y, z = np.moveaxis(curve, -1, 0)
    return peak_turn(np.stack(((side * x - y) / np.sqrt(2), z), axis=-1))


def weld_continuity(a, b, joints):
    # The skin triangles were already checked for exact correspondence.
    # Include the opposite edge of each affected triangle so a smooth weld
    # cannot be bought with a ridge one row further into the cheek.
    skin = b.faces[b.tags == 1]
    poses = [d.points + np.tensordot(SAMPLES, d.moves, axes=1) for d in (a, b)]
    results = []
    panels = b.source["surface_crown"]["pinna"]["panels"]
    for joint, panel in zip(joints, panels, strict=True):
        pairs = hinge_pairs(skin, np.isin(skin, joint).any(1))
        angles = np.stack([hinge_angles(p, skin[pairs]) for p in poses])
        p95 = np.quantile(angles, 0.95, axis=-1)
        peak = angles.max(-1)
        assert (p95[1] <= p95[0]).all() and (peak[1] <= peak[0]).all()
        rim, rear = (np.asarray(panel[key]) for key in ("rim", "rear"))
        heel = np.r_[rim[3:, 0], rear[1:4, 0]]
        side = panel["side"]
        turns = [rear_heel_turn(p[:, heel], side) for p in poses]
        assert turns[1] < min(45, turns[0]), (side, turns)
        results.append(
            {
                "side": side,
                "skin_hinges": len(pairs),
                "skin_p95_deg": p95.max(1).tolist(),
                "skin_peak_deg": peak.max(1).tolist(),
                "rear_heel_turn_deg": turns,
            }
        )
    return results


def joint_quality(a, b, joints):
    cells = b.cells[np.isin(b.cells, joints).any(axis=1)]
    assert set(joints.ravel()) <= set(cells.ravel())
    # Compare against the old cell orientation, not a local normal that
    # would flip together with a newly inverted cheek patch.
    old = a.points[cells]
    cross = np.cross(np.roll(old, -1, 1) - old, np.roll(old, 1, 1) - old)
    n = cross.mean(1)
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    poses = b.points[cells] + np.tensordot(SAMPLES, b.moves[:, cells], axes=1)
    u, v = [np.roll(poses, j, 2) - poses for j in (-1, 1)]
    sine = (np.cross(u, v) * n[None, :, None]).sum(-1)
    sine /= np.linalg.norm(u, axis=-1) * np.linalg.norm(v, axis=-1)
    assert sine.min() > 0.45
    roots = [p["root"][:11] for p in b.source["surface_crown"]["pinna"]["panels"]]
    sharp = [peak_turn(d.points[roots]) for d in (a, b)]
    assert sharp[1] < min(30, sharp[0])
    return {
        "indices": joints.tolist(),
        "registered_edges_per_side": 15,
        "max_shift_mm": float(
            np.linalg.norm(b.points[joints] - a.points[joints], axis=2).max()
        ),
        "neighbor_cells": len(cells),
        "min_signed_corner_against_parent": float(sine.min()),
        "lower_weld_peak_deg": sharp,
        "continuity_by_side": weld_continuity(a, b, joints),
    }


def verify_seat_streams(a, b, active, outside, joints):
    support = np.union1d(active, joints)
    fixed = np.setdiff1d(np.arange(len(a.points)), support)
    np.testing.assert_array_equal(a.points[fixed], b.points[fixed])
    plan = b.source["surface_crown"]["pinna"]
    assert len(support) == (454 if "caps" in plan else 444)
    faces = a.faces[outside]
    joint = np.isin(faces, joints)
    assert np.all(a.tags[outside][joint.any(axis=1)] == 1)
    np.testing.assert_array_equal(a.keys[outside][~joint], b.keys[outside][~joint])
    # On a re-seated corner only position and UV2 may follow the new weld.
    for channel in (slice(3, 5), slice(7, None)):
        np.testing.assert_array_equal(
            a.keys[outside][joint][:, channel], b.keys[outside][joint][:, channel]
        )
    source = b.points[b.faces][:, :, [0, 2]]
    mask = np.isin(b.faces, joints)
    projected = (source[mask] - [0, 1479]) / [235, -310] + [0.5, 1]
    np.testing.assert_allclose(
        b.keys[mask][:, 5:7], np.clip(projected, 0, 1), atol=2e-7, rtol=0
    )
    # Only the existing upper terminal has separate temple and pinna fans.
    # Verify all four light streams within each fan, not only the rest pose.
    roots = [p["root"] for p in plan["panels"]]
    tips = {root[-1] for root in roots}
    for i in joints.ravel():
        if i in tips:
            fans = [
                b.light[(b.faces == i) & mask[:, None]]
                for mask in (b.tags == 1, b.tags != 1)
            ]
            assert not np.array_equal(fans[0][0, :3], fans[1][0, :3])
        else:
            fans = [b.light[b.faces == i]]
        for fan in fans:
            assert not np.ptp(fan, axis=0).any(), i
    near = np.unique(faces[joint.any(axis=1)])
    attached = np.isin(faces, np.union1d(roots, near))
    error = abs(a.light[outside] - b.light[outside])
    assert not error[~attached].any()
    drift = float(error[attached & ~joint].max())
    assert drift < 0.00027, drift
    assert np.isfinite(b.keys).all() and np.isfinite(b.light).all() and b.floor > 0
    parts = np.flatnonzero(np.isin(b.tags, [1, 2]))
    uv = b.keys[parts, :, 3:5]
    area = np.linalg.det(uv[:, 1:] - uv[:, :1])
    area *= np.sign(b.points[b.faces[parts], 0].mean(1)) * np.where(
        b.tags[parts] == 1, 1, -1
    )
    assert (area > 1e-10).all()
    return support, {
        "seat": joint_quality(a, b, joints),
        "outside_triangles": len(outside),
        "unchanged_vertices": len(fixed),
        "unchanged_motion_vertices": len(a.points),
        "protected_edges": sum(bool(v[0] or v[2] or v[3]) for v in b.flags.values()),
        "attached_normal_component_max": drift,
        "smallest_signed_uv": float(area.min()),
        "mixed_triangle_floor": b.floor,
        "quad_check": check_mixed_keys(b.points, b.moves, b.cells),
    }
