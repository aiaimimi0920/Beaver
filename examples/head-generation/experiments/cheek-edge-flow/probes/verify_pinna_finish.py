"""Read-only: -- OLD_DIR NEW_DIR OUT [GUIDE [PRIOR_DIR [CAPPED_DIR]]]."""

import json
import sys
from itertools import pairwise
from pathlib import Path

import numpy as np
from mathutils.bvhtree import BVHTree

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from check_malar_buffer import check_mixed_keys
from disk_audit import boundary
from field_intersections import SAMPLES
from pinna_audit import ear_mask, end_curves, evaluate_guide, helix_courses, hinge_peaks
from pinna_caps_audit import verify_caps
from pinna_lobe_audit import verify_lobe
from pinna_seat_audit import same_chart, verify_seat_streams
from pinna_sections import evaluate_sections, rear_sweep
from pinna_taper_audit import verify_taper
from ribbon_glb import primitive
from verify_crown_export import read
from verify_crown_fit import assembly, hits
from verify_ribbon_finish import verify_streams


def return_margin(d, triangles, rear, front):
    """Keep the back edge inside the shell, not just free of a strict crossing."""
    ids, inv = np.unique(triangles[: 2 * front], return_inverse=True)
    faces = inv.reshape(-1, 3).tolist()
    line = rear[:, 0]
    fraction = np.linspace(0, 1, 9)[:, None]
    distances = []
    for weights in SAMPLES:
        p = d.points + np.tensordot(weights, d.moves, axes=1)
        p -= p[line[0]]
        tree = BVHTree.FromPolygons(p[ids].tolist(), faces, all_triangles=True)
        probes = p[line[:-1], None] + fraction * np.diff(p[line], axis=0)[:, None]
        for sample in probes.reshape(-1, 3):
            point, normal, _, dist = tree.find_nearest(sample)
            assert (np.asarray(point) - sample) @ normal > 0
            distances.append(dist)
    return min(distances)


def patch_quality(d, cells, slots, side, front):
    # UV islands may split GLB vertex indices, never the light across the
    # rolled rim. Include the three exported morph-normal delta streams.
    tri = d.faces[slots]
    vectors = d.light[slots]
    lookup = np.zeros((len(d.points), vectors.shape[-1]))
    lookup[tri] = vectors
    np.testing.assert_array_equal(lookup[tri], vectors)
    a, b, c = np.moveaxis(d.points[tri], 1, 0)
    normal = np.cross(b - a, c - a)
    normal /= np.linalg.norm(normal, axis=1)[:, None]
    alignment = (normal[:, None] * vectors[:, :, :3]).sum(2)
    assert alignment.min() > 0
    # Require consistent signed areas on the paint and detail atlas.
    # UV2 is the lighting projection, not an unfolded surface.
    uv = d.keys[slots, :, 3:5]
    detail = d.keys[slots, :, 7:9] * [1, -1] + [0, 1]
    np.testing.assert_allclose(uv, (0.60, 0.50) + 0.35 * detail, atol=2e-7, rtol=0)
    area = np.linalg.det(uv[:, 1:] - uv[:, :1]) * side
    assert (area > 1e-8).all()
    assert detail[: front * 2, :, 1].min() > 0.20 > detail[front * 2 :, :, 1].max()
    xyz = d.points[cells]
    a, b = (np.roll(xyz, k, 1) - xyz for k in (-1, 1))
    length = np.linalg.norm(a, axis=2)
    cross = np.cross(a, b)
    axis = cross.mean(1)
    axis /= np.linalg.norm(axis, axis=1)[:, None]
    sine = (cross * axis[:, None]).sum(2) / (length * np.linalg.norm(b, axis=2))
    ratio = length.max(1) / length.min(1)
    assert length.min() > 1.4 and sine.min() > 0.65 and ratio.max() < 3.2, {
        "side": side,
        "shortest_edge_mm": (int(length.argmin() // 4), float(length.min())),
        "smallest_corner_sine": (int(sine.argmin() // 4), float(sine.min())),
        "largest_edge_ratio": (int(ratio.argmax()), float(ratio.max())),
    }
    return {
        "min_light_dot": float(alignment.min()),
        "min_oriented_uv": float(area.min()),
        "min_corner_sine": float(sine.min()),
        "max_ratio": float(ratio.max()),
        "min_edge_mm": float(length.min()),
        **check_mixed_keys(d.points, d.moves, cells),
    }


def verify_patches(a, b, plan):
    assert a.oral == b.oral and a.hard == b.hard
    if "seat" in plan:
        joints = same_chart(a, b, plan)
    else:
        assert plan["source_vertices"] == len(a.points)
        joints = None
    np.testing.assert_array_equal(a.cells, b.cells)
    assert [r["side"] for r in plan["panels"]] == [-1, 1]
    summaries = []
    retired, active, grids = [], [], []
    for p in plan["panels"]:
        side = p["side"]
        root = p["root"]
        assert len(set(root)) == len(root) == 18
        assert (np.diff(b.points[root, 2]) > 0).all()
        before, after = (ear_mask(d.tags, side) for d in (a, b))
        new = p["slots"]
        old = p["old_slots"] if joints is None else new
        np.testing.assert_array_equal(np.flatnonzero(before), sorted(old))
        np.testing.assert_array_equal(np.flatnonzero(after), sorted(new))
        for d, mask in ((a, before), (b, after)):
            current = d.faces[mask]
            shared = np.intersect1d(current, d.faces[~mask])
            np.testing.assert_array_equal(shared, sorted(root))
            assert set(pairwise(root[::-side])) <= boundary(current)
            assert set(pairwise(root[::side])) <= boundary(d.faces[d.tags == 1])
        triangles = b.faces[new]
        cells = np.asarray(p["cells"])
        assert len(cells) * 2 == len(new)
        for cell, pair in zip(cells, triangles.reshape(-1, 2, 3), strict=True):
            assert boundary(pair) == set(pairwise([*cell, cell[0]]))
        # Compare the connected panel, all five C strips and the return
        # with actual triangle pairs, not just a reported cell count.
        core, rim, rear = (np.asarray(p[k]) for k in ("core", "rim", "rear"))
        chart = np.vstack(
            [
                np.lib.stride_tricks.sliding_window_view(g, (2, 2)).reshape(-1, 4)
                for g in (core, rim, rear)
            ]
        )
        np.testing.assert_array_equal(np.sort(chart, axis=1), np.sort(cells, axis=1))
        # Identify the front by membership, independently of solver offsets
        # and diagonal choices. A single reversed triangle draws a dark line
        # in profile even if the exported shading vectors look continuous.
        front = triangles[
            np.isin(triangles, np.r_[core.ravel(), rim[:4].ravel()]).all(1)
        ]
        assert len(front) == 236
        np.testing.assert_array_equal(front, triangles[: 2 * p["front"]])
        lobe = np.isin(front, rim[:4, :6]).all(1)
        assert lobe.sum() == 30
        poses = b.points[front] + np.tensordot(SAMPLES, b.moves[:, front], axes=1)
        i, j, k = np.moveaxis(poses, 2, 0)
        axes = np.cross(j - i, k - i)
        axes /= np.linalg.norm(axes, axis=-1, keepdims=True)
        facing = side * axes[..., 0]
        angle = np.radians(10)
        past = facing * np.cos(angle) + axes[..., 1] * np.sin(angle)
        assert facing.min() > 0 and past.min() > 0, (side, facing.min(), past.min())
        loop = np.r_[rim[3:, 0], rear[1:-1, 0], rim[:2:-1, -1], root[-2:0:-1]]
        assert len(loop) == len(set(loop))
        directed = loop[::side].tolist()
        assert boundary(triangles) == set(pairwise([*directed, directed[0]]))
        assert len(np.unique(triangles)) * 2 == len(new) + len(loop) + 2
        if joints is None:
            retired.extend(np.setdiff1d(a.faces[old], root))
        active.extend(np.setdiff1d(triangles, root))
        grids.append(cells)
        peak = hinge_peaks(a.points, a.faces, before)
        current = hinge_peaks(b.points, b.faces, after)
        assert current["root"] < min(70, peak["root"])
        assert current["shell"] < min(80, peak["shell"])
        quality = patch_quality(b, cells, new, side, p["front"])
        if plan.get("vault"):
            assert rear.shape == (12, 6) and not b.moves[:, rear].any()
            previous = rear_sweep(a.points, a.faces[old], rear, side)
            sweep = rear_sweep(b.points, triangles, rear, side)
            assert sweep["peak_mm"] < min(0.09, previous["peak_mm"]), (side, sweep)
            assert sweep["at_123_minus5_mm"] < 0.05, (side, sweep)
            quality["rear_projection"] = {"old": previous, "new": sweep}
        margin = return_margin(b, triangles, rear, p["front"])
        assert margin > 0.45, (side, margin)
        courses = helix_courses(b.points, b.moves, cells, rim, SAMPLES)
        assert max(courses["peak_by_course_deg"]) < 30
        assert courses["adjacent_step_ratio"] < 2
        ends = end_curves(b.points, b.moves, triangles, rim, side, SAMPLES)
        for end in ends.values():
            assert end["min_oblique_turn_deg"] > 0, (side, end)
            assert max(end["peak_dip_by_view_mm"]) < 0.05, (side, end)
        summaries.append(
            {
                "side": side,
                "old_hinges_deg": peak,
                "new_hinges_deg": current,
                "root_edges": len(root) - 1,
                "min_lobe_profile_dot": float(facing[:, lobe].min()),
                "min_front_dot_90": float(facing.min()),
                "min_front_dot_100": float(past.min()),
                "min_rear_edge_clearance_mm": margin,
                "helix_courses": courses,
                "end_curves": ends,
                "quality": quality,
            }
        )
    active = np.asarray(sorted(active))
    np.testing.assert_array_equal(active, sorted(plan["free"]))
    assert len(np.unique(active)) == len(active) and not b.moves[:, active].any()
    assert not set(active).intersection(b.hard)
    assert not any(set(edge).intersection(active) for edge in b.flags)
    assert {
        e: v for e, v in a.flags.items() if not set(e).intersection(retired)
    } == b.flags
    roots = {i for panel in plan["panels"] for i in panel["root"]}
    assert sorted(e for e, v in b.flags.items() if v[1] and roots.intersection(e)) == [
        tuple(edge) for edge in plan["skin_partitions"]
    ]
    outside = []
    for d in (a, b):
        outside.append(np.flatnonzero(~(ear_mask(d.tags, -1) | ear_mask(d.tags, 1))))
    np.testing.assert_array_equal(*outside)
    outside = outside[0]
    np.testing.assert_array_equal(a.faces[outside], b.faces[outside])
    np.testing.assert_array_equal(a.tags[outside], b.tags[outside])
    if joints is None:
        streams = verify_streams(a, b, active, outside, (47, 48, 147, 148, 157, 158))
    else:
        active, streams = verify_seat_streams(a, b, active, outside, joints)
    return summaries, np.vstack(grids), retired, active, streams


def main():
    before, after, out, *ref = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    a, b = read(before), read(after)
    plan = b.source["surface_crown"]["pinna"]
    panels, ears, retired, support, proof = verify_patches(a, b, plan)
    parent, target = assembly(before), assembly(after)
    assert parent[:2] == target[:2]
    hair = [
        hits(b.points + np.tensordot(w, b.moves, axes=1), b.faces, target[2])
        for w in SAMPLES
    ]
    assert all(not row["crossed"] for row in hair), hair
    cells = np.vstack((b.cells, ears))
    result = {
        "sha256": [a.sha256, b.sha256],
        "candidate": {
            "vertices": len(b.points),
            "triangles": len(b.faces),
            "cells": len(cells),
            "ear_cells": len(ears),
        },
        "hair": hair,
        "frozen_sha256": target[0],
        "ribbon_review": {
            "focus": "pinna",
            "support": support.tolist(),
            "panels": panels,
            "encoding": plan["shading"],
            "skin_partitions": plan["skin_partitions"],
            **proof,
        },
    }
    if ref:
        guide, *previous = ref
        v, tri, _, poses, _ = primitive(guide)
        assert not poses and len(tri) == 4210
        if "caps" in plan:
            if "taper" in plan:
                prior, capped = previous
                result["taper"] = verify_taper(read(capped), b, v, tri)
            else:
                (prior,) = previous
            result["caps"] = verify_caps(
                read(prior), b, v, tri, taper=result.get("taper")
            )
        elif previous:
            (prior,) = previous
            result["lobe"] = verify_lobe(read(prior), b, v, tri)
        result["silhouette"] = evaluate_guide(a, b, v, tri)
        if "seat" in plan:
            result["sections"] = evaluate_sections(a, b, v, tri)
        for row in result["silhouette"]["sides"]:
            # The rolled return must keep the depth gains of the seated
            # version and improve every measured view, not just group means.
            if plan.get("vault"):
                metrics = ("mean_by_yaw_mm", "rear_mean_by_yaw_mm")
            elif "seat" in plan:
                metrics = ("mean_mm", "rear_mean_mm")
            else:
                metrics = ("mean_by_yaw_mm", "rear_mean_by_yaw_mm", "crest_mean_mm")
            for key in metrics:
                assert np.all(np.array(row["new"][key]) < row["old"][key]), (
                    row["side"],
                    key,
                )
            for key in (
                "lobe_mean_mm",
                "maximum_mm",
                "rear_maximum_mm",
            ):
                assert row["new"][key] < row["old"][key], (row["side"], key)
            print(
                "PINNA_ENVELOPE",
                row["side"],
                row["old"]["mean_mm"],
                row["new"]["mean_mm"],
                "rear",
                row["old"]["rear_mean_mm"],
                row["new"]["rear_mean_mm"],
            )
    index = np.arange(len(a.points))
    index[retired] = -1
    with out.open("x", encoding="utf-8") as fp:
        json.dump(result, fp, allow_nan=False, indent=2)
    with out.with_suffix(".npz").open("xb") as fp:
        np.savez_compressed(
            fp,
            new=b.points,
            new_open=b.points + b.moves[0],
            new_faces=b.faces,
            new_cells=cells,
            new_regions=b.tags,
            source_to_final=index,
        )
    print("PINNA_VERIFIED", b.sha256, result["candidate"], panels, proof)


if __name__ == "__main__":
    main()
