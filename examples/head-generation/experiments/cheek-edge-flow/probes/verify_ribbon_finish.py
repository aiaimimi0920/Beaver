"""Blender background, read-only: -- OLD_DIR NEW_DIR OUTPUT_JSON [LOCAL_REFERENCE]."""

import json
import sys
from itertools import pairwise
from pathlib import Path

import numpy as np
from mathutils.bvhtree import BVHTree

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from check_malar_buffer import check_mixed_keys
from disk_audit import boundary, oriented_disk_mask
from field_intersections import SAMPLES
from ribbon_glb import primitive
from ribbon_views import compare_loft, region_metrics
from verify_crown_export import read, trace_quads
from verify_crown_fit import assembly, hits


def verify_disks(a, b, report):
    old_tips, new_tips = trace_quads(a), trace_quads(b)
    assert len(new_tips) < len(old_tips)
    assert boundary(a.skin) == boundary(b.skin)
    edge = {frozenset(pair) for pair in boundary(b.skin)}
    assert all(any(e <= tip for e in edge) for tip in new_tips)
    recorded = set()
    removed, added = set(), set()
    recycled = set()
    assert len(report["panels"]) == 8
    for p in report["panels"]:
        rim = p["rim"]
        front = set(pairwise(rim + rim[:1]))
        back = {pair[::-1] for pair in front}
        for d, key, taken in ((a, "old_slots", removed), (b, "slots", added)):
            slots = p[key]
            assert len(slots) == len(set(slots)) and taken.isdisjoint(slots)
            taken.update(slots)
            assert np.isin(d.tags[slots], [1, 2]).all()
            body = np.setdiff1d(d.faces[slots], rim)
            edges = boundary(d.faces[slots])
            assert edges in (front, back)
            direction = 1 if edges == front else -1
            patch = oriented_disk_mask(d.faces, rim, body, direction)
            np.testing.assert_array_equal(np.flatnonzero(patch), sorted(slots))
            assert 2 * len(body) + len(rim) - 2 == len(slots)
            if d is a:
                original = edges
                recycled.update(body)
            else:
                assert edges == original
                samples = {i for row in p["rows"] + p["tips"] for i in row}
                assert set(d.faces[slots].flat) == samples
        tips = {frozenset(t) for t in p["tips"]}
        assert tips == new_tips.intersection(map(frozenset, b.faces[p["slots"]]))
        recorded.update(tips)
        if p["name"] == "forehead":
            assert np.shape(p["rows"]) == (11, 23)
            # At the parting, check the actual exported silhouette in both
            # directions. A radial ramp that is too broad dents the last row.
            rows = b.points[np.asarray(p["rows"])]
            assert (rows[:, 0, 1] < rows[:, 1, 1]).all()
            dy, dz = np.diff(rows[:, 0, 1:], axis=0).T
            assert (dz > 0).all() and (np.diff(np.arctan2(dy, dz)) > 0).all()
        if p["name"] == "mandible":
            fold = p["fold"]
            for i, j in pairwise(fold):
                links = (b.faces == i).any(1) & (b.faces == j).any(1)
                assert sorted(b.tags[links]) == [1, 2]
    assert new_tips == recorded
    outside = np.setdiff1d(np.arange(len(a.faces)), list(removed))
    np.testing.assert_array_equal(
        outside, np.setdiff1d(np.arange(len(b.faces)), list(added))
    )
    np.testing.assert_array_equal(a.faces[outside], b.faces[outside])
    np.testing.assert_array_equal(a.tags[outside], b.tags[outside])
    return outside, sorted(recycled), [len(old_tips), len(new_tips)]


def check_streams(a, b, plan, outside):
    def protected(d):
        return {e: v for e, v in d.flags.items() if v[0] or v[2] or v[3]}

    assert a.oral == b.oral and a.hard == b.hard and protected(a) == protected(b)
    assert len(a.points) == plan["source_vertices"]
    active = np.unique(np.r_[plan["free"], plan["loft"], plan["brows"]])
    return active, verify_streams(a, b, active, outside, (1, 2, 29, 46))


def verify_streams(a, b, active, outside, changed_regions):
    assert np.isin(np.arange(len(a.points), len(b.points)), active).all()
    fixed = np.setdiff1d(np.arange(len(a.points)), active)
    np.testing.assert_array_equal(a.points[fixed], b.points[fixed])
    np.testing.assert_array_equal(a.moves[:, fixed], b.moves[:, fixed])
    exterior = ~np.isin(a.faces[outside], active)
    np.testing.assert_array_equal(a.keys[outside][exterior], b.keys[outside][exterior])
    # Eyes, oral geometry and ears, not just the areas visible in a frontal photo.
    frozen = np.flatnonzero(~np.isin(a.tags, changed_regions))
    assert np.isin(frozen, outside).all()
    np.testing.assert_array_equal(a.keys[frozen], b.keys[frozen])
    # An attached normal fan is re-encoded in the new tangent frame. The
    # runtime exports morph normals at 1e-4 steps. No unrelated fan may drift.
    ring = np.unique(a.faces[np.isin(a.faces, active).any(1)])
    attached = np.isin(a.faces[frozen], ring)
    error = abs(a.light[frozen] - b.light[frozen])
    assert not error[~attached].any()
    assert error[attached].max() < 0.00027
    assert b.floor > 0
    assert np.isfinite(b.light).all() and np.isfinite(b.keys).all()
    parts = np.flatnonzero(np.isin(b.tags, [1, 2]))
    uv = b.keys[parts, :, 3:5]
    area = np.linalg.det(uv[:, 1:] - uv[:, :1])
    oriented = (
        area
        * np.sign(b.points[b.faces[parts], 0].mean(1))
        * np.where(b.tags[parts] == 1, 1, -1)
    )
    assert (oriented > 1e-10).all()
    return {
        "outside_triangles": len(outside),
        "unchanged_vertices": len(fixed),
        "protected_edges": sum(bool(v[0] or v[2] or v[3]) for v in b.flags.values()),
        "attached_normal_component_max": float(error[attached].max()),
        "smallest_signed_uv": float(oriented.min()),
        "mixed_triangle_floor": b.floor,
        "quad_check": check_mixed_keys(b.points, b.moves, b.cells),
    }


def brow_gap(d):
    ids = np.unique(d.faces[np.isin(d.tags, [29, 46])])
    assert len(ids) == 96 and not d.moves[:, ids].any()
    v = d.points - [0, 0, 1500]
    tree = BVHTree.FromPolygons(v.tolist(), d.skin.tolist(), all_triangles=True)
    dist = [tree.find_nearest(v[i])[-1] for i in ids]
    assert min(dist) > 0.5 and max(dist) < 2
    return [min(dist), max(dist)]


def main():
    before, after, out, *ref = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    a, b = read(before), read(after)
    plan = b.source["surface_crown"]["continuous_ribbons"]
    outside, retired, tips = verify_disks(a, b, plan)
    support, proof = check_streams(a, b, plan, outside)
    parent, target = assembly(before), assembly(after)
    assert parent[:2] == target[:2]
    hair = [
        hits(b.points + np.tensordot(w, b.moves, axes=1), b.faces, target[2])
        for w in SAMPLES
    ]
    assert all(not row["crossed"] for row in hair), hair
    old, new = region_metrics(a), region_metrics(b)
    for window, baseline in old.items():
        latest = new[window]
        assert latest["interruptions"] < baseline["interruptions"], window
        for mode in ("rest_3d", "projected", "closed_3d", "open_3d"):
            for key in ("p95_deg", "max_deg"):
                assert latest[mode][key] < baseline[mode][key], (window, mode, key)
    result = {
        "sha256": [a.sha256, b.sha256],
        "candidate": {
            "vertices": len(b.points),
            "triangles": len(b.faces),
            "cells": len(b.cells),
            "mouth": b.oral,
        },
        "hair": hair,
        "frozen_sha256": target[0],
        "ribbon_review": {
            "support": support.tolist(),
            "unpaired": tips,
            "brow_gap_mm": [brow_gap(a), brow_gap(b)],
            "windows": [old, new],
            "encoding": plan["shading"],
            **proof,
        },
    }
    if ref:
        (guide,) = ref
        v, tri, _, poses, _ = primitive(guide)
        assert not poses and len(tri) == 4210
        result["loft"] = compare_loft(a, b, (v, tri))
        loft = result["loft"]
        for key in ("brow_mae_mm", "brow_peak_outward_mm", "shoulder_mae_mm"):
            assert loft["new"][key] < loft["old"][key], key
    index = np.arange(len(a.points))
    index[retired] = -1  # Storage reused inside disks is not a correspondence.
    with out.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    with out.with_suffix(".npz").open("xb") as file:
        np.savez_compressed(
            file,
            new=b.points,
            new_open=b.points + b.moves[0],
            new_faces=b.faces,
            new_cells=b.cells,
            new_regions=b.tags,
            source_to_final=index,
        )
    print("RIBBON_EXPORT", b.sha256, tips, proof)


if __name__ == "__main__":
    main()
