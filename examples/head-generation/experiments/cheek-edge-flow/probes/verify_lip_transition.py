"""Compare the same skin perimeter, original speech vectors and physical spans."""

import argparse
import json
from pathlib import Path

import numpy as np
from compare_orbital_turn import hinges
from compare_surface_finish import clearance, measures
from compare_surface_insets import neighborhood
from disk_audit import TRANSITION, prior_grid
from mouth_audit import check_uv, frames, norm, patch_distance
from physical_turn import arc_turns, follow
from quad_projection import camera, draw_surface, sheet
from ribbon_glb import primitive
from verify_profile import load_export


def unchanged(before, after, plans):
    assert before.hard == after.hard
    np.testing.assert_array_equal(before.rows, after.rows)
    restored = prior_grid(after.cells.tolist(), plans, TRANSITION)
    np.testing.assert_array_equal(restored, before.cells)
    size = len(before.points)
    assert len(after.points) == size + 24
    active = [i for plan in plans for i in plan["inside"][:6]]
    assert len(set(active)) == 12 and not set(active).intersection(before.rows.flat)
    keep = np.setdiff1d(np.arange(size), active)
    np.testing.assert_array_equal(before.points[keep], after.points[keep])
    np.testing.assert_array_equal(before.moves[:, keep], after.moves[:, keep])
    np.testing.assert_allclose(before.moves[:, active], after.moves[:, active], rtol=0, atol=0.00012)
    assert not after.moves[1:, size:].any()
    domains = [plan["inside"] + plan["rim"] for plan in plans]

    def exterior(d):
        _, tri, _, _, maps = primitive(d.folder / "semantic_face_export.glb")
        mask = ~np.any([np.isin(d.faces, ids).all(1) for ids in domains], axis=0)
        layers = np.stack([uv[tri[mask]] for uv in maps], axis=2)
        return {tuple(f): uv.tobytes() for f, uv in zip(d.faces[mask], layers, strict=True)}

    old, new = map(exterior, (before, after))
    assert len(old) == len(before.faces) - 56 and old == new
    return {"unchanged_positions_and_keys": len(keep), "unchanged_faces_and_maps": len(old)}


def inspect_sector(data, plan, new):
    inside = plan["inside"] if new else plan["inside"][:6]
    nodes = inside + plan["rim"]
    grid = data.cells[np.isin(data.cells, nodes).all(1)]
    faces = data.faces[np.isin(data.faces, nodes).all(1)]
    paths = data.paths[np.isin(data.paths, inside).any(1)]
    assert len(grid) == (26 if new else 14) and len(faces) == 2 * len(grid)
    assert len(paths) == (43 if new else 25)
    assert not data.moves[1:, nodes].any()
    if not new:
        assert set(map(tuple, faces)) == {tuple(t[1:]) for t in plan["source"]}
    core = np.array(plan["core"] if new else plan["frame"])
    lines = core[:, 1:-1] if new else core[:, 2:-2]
    chains = follow(data.paths, lines.T, 2, 1)
    pairs = neighborhood(data.faces, nodes, data.hard)
    basis = np.linalg.inv(np.linalg.qr(frames(data.points, grid))[1])

    def measure(t):
        p = data.points + t * data.moves[0]
        turn, ratio = measures(p, paths)
        length = norm(p[grid] - p[np.roll(grid, 1, axis=1)])
        sigma = np.linalg.svd(frames(p, grid) @ basis, compute_uv=False)
        triples = np.lib.stride_tricks.sliding_window_view(chains, 3, axis=1)
        turns = measures(p, triples.reshape(-1, 3))[0].reshape(len(chains), -1)
        return p[faces], {
            "p90_peak_deg": np.percentile(turn, [90, 100]).tolist(),
            "peak_at": paths[turn.argmax()].tolist(),
            "arc_peak_2_4_6_8mm_deg": arc_turns(p, chains).tolist(),
            "chain_rss_deg": norm(turns).tolist(),
            "margin": float(clearance(p, grid).min()),
            "min_edge_mm": float(length.min()),
            "aspect": float((length.max(1) / length.min(1)).max()),
            "max_spacing_ratio": float(ratio.max()),
            "peak_fold_deg": float(hinges(p, pairs).max()),
            "center_stretch": np.percentile(sigma[:, 0], [0, 100]).tolist(),
            "corner_stretch": np.percentile(sigma[:, 1:], [0, 100]).tolist(),
        }

    return chains, measure


def verify(before, after, plan):
    left, old = inspect_sector(before, plan, False)
    right, new = inspect_sector(after, plan, True)
    np.testing.assert_array_equal(left, right[:, [0, 1, 2, 4, 6, 7]])
    samples = []
    for t in np.linspace(0, 1, 17):
        src, a = old(t)
        dst, b = new(t)
        error = [patch_distance(src, dst), patch_distance(dst, src)]
        assert np.max(error) < 0.2
        assert b["p90_peak_deg"][1] < min(33, a["p90_peak_deg"][1])
        assert b["margin"] > 0.665 and b["min_edge_mm"] > 1.3
        assert b["max_spacing_ratio"] < 2.5 and b["aspect"] < 3.65
        assert b["peak_fold_deg"] < 15
        lo, hi = b["center_stretch"]
        assert lo > 0.79 and hi < 2.7
        lo, hi = b["corner_stretch"]
        assert lo > 0.62 and hi < 2.75
        peaks = [np.max(m["arc_peak_2_4_6_8mm_deg"], axis=0) for m in (a, b)]
        assert (peaks[1] < peaks[0]).all(), (t, peaks)
        assert norm(np.array(b["chain_rss_deg"])) < norm(np.array(a["chain_rss_deg"]))
        samples.append({"open": float(t), "before": a, "after": b, "two_way_p90_peak_mm": error})
    return {
        "side": plan["side"], "uv": check_uv(before, after, plan),
        "chains": [left.tolist(), right.tolist()], "samples": samples,
    }


def plate(before, after, row, dst):
    panels = []
    pivot = row["chains"][0][1][3]
    x, y = camera(before.points, (25, 0, 1, 0, 0), 1)[pivot, :2] - 0.5
    for item, name in zip(row["samples"][::8], ("闭口", "半开", "张嘴"), strict=True):
        for d, key, label, chains in zip(
            (before, after), ("before", "after"), ("原面带", "双支撑排"), row["chains"], strict=True
        ):
            p = d.points + item["open"] * d.moves[0]
            rails = np.asarray(chains)
            arc = np.max(item[key]["arc_peak_2_4_6_8mm_deg"], axis=0)
            pic = draw_surface(
                p, d.faces, d.cells, (25, 0, 0.19, x, -y), 560,
                rails=rails, posts=rails[:, [2, -2]].T,
            )
            panels.append((f"{name}　/　{label}　　　{arc[1]:.1f}°", pic))
    sheet(
        panels, 2, "下唇外侧至下颌　/　四条连续纵线",
        "红线为实际对边走向，黄色为相同边界。标注为沿边前后各 4 mm 的最大转角，不按网格密度计分。",
    ).save(dst)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("old_report", "new_report", "old_dir", "new_dir", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--plate", type=Path)
    args = parser.parse_args()
    before = load_export(args.old_report, args.old_dir)
    after = load_export(args.new_report, args.new_dir)
    plans = after.bands["lip_transitions"]
    result = unchanged(before, after, plans)
    result["sha256"] = [before.sha256, after.sha256]
    result["sectors"] = [verify(before, after, plan) for plan in plans]
    if args.plate:
        plate(before, after, result["sectors"][0], args.plate)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    print("LIP_TRANSITION", result["sha256"], result["unchanged_positions_and_keys"])


if __name__ == "__main__":
    main()
