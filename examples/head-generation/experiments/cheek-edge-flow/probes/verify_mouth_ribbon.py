"""Audit mouth-to-cheek continuity against the same face before retopology."""

import argparse
import json
from pathlib import Path

import numpy as np
from disk_audit import MOUTH, prior_grid
from mouth_audit import check_uv, patch_distance, sector
from quad_projection import draw_surface, sheet
from verify_panel_balance import balance_domain
from verify_profile import load_export


def unchanged(before, after, plans):
    """IDs in the old interior are reused storage, not the same skin samples."""
    assert len(after.points) == len(before.points) + 14
    assert before.hard == after.hard
    restored = prior_grid(after.cells.tolist(), plans, MOUTH)
    np.testing.assert_array_equal(restored, before.cells)
    reused = [j for plan in plans for j in plan["inside"][:53]]
    keep = np.setdiff1d(np.arange(len(before.points)), reused)
    assert len(keep) == len(before.points) - 106
    active = balance_domain(before, after)
    assert set(active) <= set(keep)
    keep = np.setdiff1d(keep, active)
    np.testing.assert_array_equal(before.points[keep], after.points[keep])
    np.testing.assert_array_equal(before.moves[:, keep], after.moves[:, keep])
    rim = [j for plan in plans for j in plan["rim"]]
    assert set(rim) <= set(keep) and len(set(rim)) == 68
    domains = [plan["inside"] + plan["rim"] for plan in plans]

    def outside(faces):
        return ~np.any([np.isin(faces, nodes).all(1) for nodes in domains], axis=0)

    a, b = [d.faces[outside(d.faces)] for d in (before, after)]
    assert len(a) == len(b) == len(before.faces) - 276
    assert set(map(tuple, a)) == set(map(tuple, b))
    return {
        "unchanged_positions_and_three_keys": len(keep),
        "lower_balance": len(active),
        "outlying_faces": len(a),
    }


def verify(before, after, plan):
    old, new = sector(before, plan, False), sector(after, plan, True)
    uv = check_uv(before, after, plan)
    samples = []
    for t in np.linspace(0, 1, 17):
        src, a = old(t)
        dst, b = new(t)
        offsets = [patch_distance(src, dst), patch_distance(dst, src)]
        assert np.max(offsets) < 0.25
        for key in ("min_p10_median_margin_deg", "min_edge_mm"):
            assert np.all(np.asarray(b[key]) > np.asarray(a[key])), (t, key, a, b)
        assert np.all(np.array(b["p90_peak_turn_deg"]) < a["p90_peak_turn_deg"])
        assert b["p90_peak_turn_deg"][1] < 28 and b["p90_peak_ratio"][1] < 2.95
        assert b["p90_peak_fold_deg"][1] < 15
        assert b["center_stretch"][0] > 0.42 and b["center_stretch"][1] < 4.2
        assert b["corner_stretch"][0] > 0.30 and b["corner_stretch"][1] < 7.5
        if t == 1:
            lo, hi = b["center_stretch"]
            assert lo > a["center_stretch"][0] and hi < a["center_stretch"][1]
            assert b["corner_stretch"][1] < a["corner_stretch"][1]
        samples.append(
            {"open": float(t), "before": a, "after": b, "two_way_p90_peak_mm": offsets}
        )
    for key in ("p90_peak_ratio", "p90_peak_fold_deg"):
        a, b = [
            max(row[name][key][1] for row in samples) for name in ("before", "after")
        ]
        assert b < a
    return {"side": plan["side"], "uv": uv, "samples": samples}


def plate(before, after, results, dst):
    panels = []
    for row, name in zip(
        results[0]["samples"][::8], ("闭口", "半开", "张嘴"), strict=True
    ):
        for d, key, caption in (
            (before, "before", "原面带"),
            (after, "after", "重排后"),
        ):
            p = d.points + row["open"] * d.moves[0]
            m = row[key]
            peak = m["p90_peak_turn_deg"][1]
            shot = draw_surface(
                p,
                d.faces,
                d.cells,
                (18, 0, 0.166, -0.013, -0.353),
                600,
                rails=[m["peak_at"]],
            )
            panels.append((f"{name}　/　{caption}　转角峰值 {peak:.1f}°", shot))
    sheet(
        panels,
        2,
        "唇角到脸颊  /  六层面带",
        "同一机位、同一唇缝。红线标出各自在这块区域转弯最急的两条相连边，峰值位置会随开口变化。",
    ).save(dst)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("old_report", "new_report", "old_dir", "new_dir", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--plate", type=Path)
    args = parser.parse_args()
    before = load_export(args.old_report, args.old_dir)
    after = load_export(args.new_report, args.new_dir)
    plans = after.bands["mouth_ribbons"]
    result = unchanged(before, after, plans)
    result["sha256"] = [before.sha256, after.sha256]
    result["sectors"] = [verify(before, after, plan) for plan in plans]
    if args.plate:
        plate(before, after, result["sectors"], args.plate)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    print(
        "MOUTH_RIBBONS", result["sha256"], result["unchanged_positions_and_three_keys"]
    )


if __name__ == "__main__":
    main()
