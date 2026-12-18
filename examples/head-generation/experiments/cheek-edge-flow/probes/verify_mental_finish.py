"""Blender background, read-only: -- OLD_DIR NEW_DIR OUTPUT_JSON [LOCAL_REFERENCE]."""

import json
import sys
from itertools import product
from pathlib import Path

import numpy as np
from mathutils.bvhtree import BVHTree

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from field_intersections import SAMPLES
from mental_audit import check_partitions, speech_quality, verify_lower
from ribbon_glb import primitive
from ribbon_views import (
    WINDOWS,
    arc_statistics,
    camera,
    compare_loft,
    region_metrics,
    spatial_chords,
    visible_courses,
)
from verify_crown_export import read
from verify_crown_fit import assembly, hits
from verify_ribbon_finish import brow_gap, verify_streams

from surface_bands import surface_network

# Neutral orthographic fits: yaw, pitch, full face height and projection origin
# in the two submitted images. The centre band is also checked without the lip.
LIP = (4.31332, -24.12791, 2727.89721, 513.75293, -413.48898)
SOLE = (3.96935, -81.70799, 2099.29488, 871.95895, 632.09243)
FOCUS = (
    ("lip", LIP, (59, 230, 1100, 567)),
    ("chin", LIP, (59, 300, 1100, 567)),
    ("sole", SOLE, (773, 580, 1125, 774)),
)


def track(d):
    # Hold the baseline selection of visible stations throughout the entire
    # motion. A sharp turn leaving the rectangle cannot disappear from the test.
    result = {}
    links = {
        (u, j): v
        for i, j, k in surface_network(d.cells.tolist())[0]
        for u, v in ((i, k), (k, i))
    }
    for name, view, _, _, stops, through in visible_courses(d, FOCUS):
        frames = []
        for weight in np.linspace(0, 1, 65):
            pose = d.points + weight * d.moves[0]
            projected = camera(d.points, pose, view)[:, :2]
            frames.append(
                [arc_statistics(xyz, through)["max_deg"] for xyz in (pose, projected)]
            )
        neighbors = []
        for yaw, pitch in product((-10, -5, 0, 5, 10), (-6, -3, 0, 3, 6)):
            angle = (view[0] + yaw, view[1] + pitch, *view[2:])
            projected = camera(d.points, d.points, angle)[:, :2]
            neighbors.append(arc_statistics(projected, through)["p95_deg"])
        result[name] = {
            "stops": stops.tolist(),
            "equal_arc": {
                f"{pose}_{span}mm": spatial_chords(
                    d.points + weight * d.moves[0], through, links, span
                )
                for pose, weight in (("rest", 0), ("open", 1))
                for span in (4, 8)
            },
            "max_3d_screen_deg": frames,
            "neighbor_p95_deg": neighbors,
        }
    return result


def compare_courses(a, b):
    windows = (*WINDOWS, *FOCUS)
    old, new = region_metrics(a, windows), region_metrics(b, windows)
    for name in ("brow", "temple", "outer_eye"):
        assert old[name] == new[name], name
    # The rear jaw shares the lower perimeter. Preserve its turn and check
    # that the old junction hasn't merely moved to the side of the face.
    for name in ("lower_cheek", "rear_jaw"):
        assert new[name]["interruptions"] <= old[name]["interruptions"]
        for pose in ("rest_3d", "open_3d", "projected"):
            assert new[name][pose]["max_deg"] <= old[name][pose]["max_deg"] + 0.35
            assert new[name][pose]["p95_deg"] <= old[name][pose]["p95_deg"] + 0.35
    before, after = track(a), track(b)
    for name, _, _ in FOCUS:
        assert new[name]["interruptions"] == (2 if name == "lip" else 0)
        assert new[name]["interruptions"] < old[name]["interruptions"]
        for pose in ("rest_3d", "open_3d", "projected"):
            for key in ("p95_deg", "max_deg", "pitch_ratio_p95"):
                assert new[name][pose][key] < old[name][pose][key], (name, pose, key)
        curves = [np.array(x[name]["max_3d_screen_deg"]) for x in (before, after)]
        assert (curves[1] < curves[0]).all(), (name, np.max(curves[1] - curves[0], 0))
        assert np.all(
            np.array(after[name]["neighbor_p95_deg"]) < before[name]["neighbor_p95_deg"]
        )
        # A denser cage must improve more than single-edge statistics.
        for key, prior in before[name]["equal_arc"].items():
            candidate = after[name]["equal_arc"][key]
            assert candidate["complete"] >= prior["complete"]
            assert candidate["p95_deg"] < prior["p95_deg"], (name, key)
            if name in ("lip", "sole"):
                assert candidate["max_deg"] < prior["max_deg"], (name, key)
    return [old, new], [before, after]


def skin_distance(src, dst, support):
    result = []
    for weight in (0.0, 1.0):
        ref = src.points + weight * src.moves[0] - [0, 0, 1500]
        samples = dst.points[support] + weight * dst.moves[0, support] - [0, 0, 1500]
        tree = BVHTree.FromPolygons(ref.tolist(), src.skin.tolist(), all_triangles=True)
        distances = [tree.find_nearest(x)[-1] for x in samples]
        assert max(distances) < 0.85
        result.append(np.percentile(distances, [95, 100]).tolist())
    return result


def main():
    before, after, out, *ref = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    a, b = read(before), read(after)
    plan = b.source["surface_crown"]["mentum"]
    outside, retired, support, tips = verify_lower(a, b, plan)
    partitions = check_partitions(a, b, plan["panels"])
    proof = verify_streams(a, b, support, outside, (1, 2))
    quality = speech_quality(b, support)
    windows, tracks = compare_courses(a, b)
    parent, target = assembly(before), assembly(after)
    assert parent[:2] == target[:2]
    hair = [
        hits(b.points + np.tensordot(w, b.moves, axes=1), b.faces, target[2])
        for w in SAMPLES
    ]
    assert all(not row["crossed"] for row in hair), hair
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
            "focus": "mentum",
            "support": support.tolist(),
            "unpaired": tips,
            "brow_gap_mm": [brow_gap(a), brow_gap(b)],
            "windows": windows,
            "speech_tracks": tracks,
            "speech_quads": quality,
            "shading_partitions": partitions,
            "encoding": plan["shading"],
            "to_previous_mm": skin_distance(a, b, support),
            **proof,
        },
    }
    if ref:
        (guide,) = ref
        v, tri, _, poses, _ = primitive(guide)
        assert not poses and len(tri) == 4210
        loft = compare_loft(a, b, (v, tri))
        assert loft["old"] == loft["new"]
        result["loft"] = loft

    # Recycled interior IDs are not point correspondences.
    index = np.arange(len(a.points))
    index[retired] = -1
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
    print("RIBBON_MENTUM", b.sha256, tips, quality)


if __name__ == "__main__":
    main()
