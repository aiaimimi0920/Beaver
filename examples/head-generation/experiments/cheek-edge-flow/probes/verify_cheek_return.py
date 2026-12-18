"""Blender read-back: -- TAPER_DIR RETURN_DIR REPORT_JSON NEUTRAL_GUIDE."""

import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from cheek_projection import projection_report
from field_intersections import SAMPLES
from pinna_audit import (
    aligned_guide,
    ear_mask,
    end_curves,
    evaluate_guide,
    helix_courses,
    hinge_peaks,
)
from pinna_return_audit import verify_skin
from pinna_sections import measure_sections, rear_sweep
from pinna_taper_audit import profile_comparison
from ribbon_glb import primitive
from verify_crown_export import read
from verify_crown_fit import assembly, hits
from verify_pinna_finish import patch_quality, return_margin


def verify_panel(a, b, panel, guide, tri):
    side = panel["side"]
    slots = panel["slots"]
    front = panel["front"]
    rim, rear, cells = (np.array(panel[k]) for k in ("rim", "rear", "cells"))
    mask = ear_mask(b.tags, side)
    np.testing.assert_array_equal(np.flatnonzero(mask), sorted(slots))
    ear = b.faces[slots]
    assert len(ear) == 430 and len(cells) == 215 and front == 118
    quality = patch_quality(b, cells, slots, side, front)
    margin = return_margin(b, ear, rear, front)
    assert margin > 0.45, (side, margin)
    hinges = hinge_peaks(b.points, b.faces, mask)
    assert hinges["root"] < 70 and hinges["shell"] < 80, hinges
    sweep = rear_sweep(b.points, ear, rear, side)
    assert sweep["peak_mm"] < 0.09 and sweep["at_123_minus5_mm"] < 0.05, sweep
    helix = helix_courses(b.points, b.moves, cells, rim, SAMPLES)
    assert max(helix["peak_by_course_deg"]) < 30 and helix["adjacent_step_ratio"] < 2
    ends = end_curves(b.points, b.moves, ear, rim, side, SAMPLES)
    for result in ends.values():
        assert result["min_oblique_turn_deg"] > 0
        assert max(result["peak_dip_by_view_mm"]) < 0.05, result
    bowl = ear[: front * 2]
    poses = b.points[bowl] + np.tensordot(SAMPLES, b.moves[:, bowl], axes=1)
    i, j, k = np.moveaxis(poses, 2, 0)
    axes = np.cross(j - i, k - i)
    axes /= np.linalg.norm(axes, axis=-1, keepdims=True)
    normal = axes[..., 0] * side
    angle = np.radians(10)
    past = normal * np.cos(angle) + axes[..., 1] * np.sin(angle)
    assert normal.min() > 0 and past.min() > 0
    profile = profile_comparison(a, b, panel, guide, tri)
    new = profile["new"]
    limits = {
        "rail_3d_deg": 31,
        "rail_interior_3d_deg": 16,
        "rail_profile_deg": 31,
        "row_profile_deg": 15,
        "profile_peak_mm": 0.4,
        "mean_mm": 0.13,
        "profile_turn_deg": 16,
        "profile_reverse_deg": 2,
    }
    for key, limit in limits.items():
        assert new[key] < limit, (side, key, new)
    depths = profile["depth"]
    for key in ("surface_mae_mm", "outset_p95_mm", "outset_peak_mm"):
        assert depths["new"][key] < depths["old"][key], (side, key, depths)
    assert depths["new"]["outset_p95_mm"] < 0.4
    return {
        "side": side,
        "quality": quality,
        "helix_courses": helix,
        "end_curves": ends,
        "new_hinges_deg": hinges,
        "min_rear_edge_clearance_mm": float(margin),
        "rear_projection": sweep,
        "profile": profile,
        "min_front_dot_90": float(normal.min()),
        "min_front_dot_100": float(past.min()),
    }


def verify_guide(a, b, vertices, tri):
    silhouette = evaluate_guide(a, b, vertices, tri)
    for side in silhouette["sides"]:
        for key in ("mean_mm", "rear_mean_mm", "rear_maximum_mm"):
            assert side["new"][key] < side["old"][key], (side["side"], key, side)
    sections = measure_sections(a, b, vertices, tri)
    for row in sections["sides"]:
        for name in ("lobe", "bowl", "all"):
            for key in ("front", "rear", "thickness"):
                item = row["regions"][name][key]
                assert item["new_mae_mm"] < item["old_mae_mm"], (name, key, item)
    return {
        "silhouette": silhouette,
        "sections": sections,
        "projection": projection_report(a, b, vertices, tri),
    }


def main():
    before, after, out, ref = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    a, b = read(before), read(after)
    v, tri, _, poses, _ = primitive(ref)
    assert not poses and len(tri) == 4210
    plan = b.source["surface_crown"]["pinna"]
    skin = verify_skin(a, b, plan)
    panels = [
        verify_panel(a, b, p, aligned_guide(a.points, v), tri) for p in plan["panels"]
    ]
    cells = np.vstack([b.cells, *(p["cells"] for p in plan["panels"])])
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
            "cells": len(cells),
            "ear_cells": len(cells) - len(b.cells),
        },
        "hair": hair,
        "frozen_sha256": target[0],
        "ribbon_review": {
            "focus": "pinna",
            "panels": panels,
            "encoding": plan["shading"],
            "skin_partitions": plan["skin_partitions"],
            **skin,
        },
        **verify_guide(a, b, v, tri),
    }
    encoded = json.dumps(result, allow_nan=False, indent=2)
    with out.with_suffix(".npz").open("xb") as file:
        np.savez_compressed(
            file,
            new=b.points,
            new_open=b.points + b.moves[0],
            new_faces=b.faces,
            new_cells=cells,
            new_regions=b.tags,
            source_to_final=np.arange(len(a.points)),
        )
    with out.open("x", encoding="utf-8") as file:
        file.write(encoded + "\n")
    print("CHEEK_RETURN_VERIFIED", b.sha256, result["candidate"], len(hair))
    for row in result["projection"]["sides"]:
        print("CHEEK_PROFILE", row["side"], row["front"]["cheek"], row["rear"]["new"])


if __name__ == "__main__":
    main()
