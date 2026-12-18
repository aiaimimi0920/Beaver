"""Independently verify and draw both upper blink rails on the exported dense cage."""

import argparse
import json
from pathlib import Path

import numpy as np
from check_malar_buffer import check_mixed_keys
from compare_orbital_turn import hinges
from compare_surface_finish import clearance, measures
from compare_surface_insets import neighborhood
from malar_audit import orbit_for
from mouth_audit import frames, norm
from physical_turn import arc_turns, follow
from quad_projection import camera, draw_surface, sheet
from ribbon_glb import primitive
from swept_clearance import skin_clearance
from verify_malar_balance import unchanged_basis
from verify_profile import load_export
from verify_sparse_crown import channels

SPANS = (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10)


def normal_support(before, after):
    """Blink normals may change one ring farther than the moving vertices."""
    data = [primitive(d.folder / "semantic_face_export.glb") for d in (before, after)]
    stats = {}
    for key in ("MouthOpen", "blink.L", "blink.R"):
        (a, u), (b, v) = (entry[3][key] for entry in data)
        tri = data[0][1]
        moved = before.faces[(a[tri] != b[tri]).any(-1)]
        ring = np.unique(before.faces[np.isin(before.faces, moved).any(1)])
        fixed = ~np.isin(before.faces, ring)
        np.testing.assert_array_equal(u[tri][fixed], v[tri][fixed])
        diff = norm(u - v)
        assert diff.max() < 0.02
        stats[key] = {"affected": int((diff > 0).sum()), "max_chord": float(diff.max())}
    return stats


def compare_end(before, after, side, table, outer):
    key = 1 if side < 0 else 2
    lane = table[3:11] if outer else table[16:24]
    target = table[3:6, 1:2].T if outer else table[19:22, 1:].T
    grid = (table[:14] if outer else table[12:])[:, 1:].T
    ids = lane[:, 1:].ravel()
    ids = ids[before.moves[key, ids, 2] < 0]
    orb = orbit_for(after, side)
    source = orb["blink"]["upper"][int(not outer)]
    assert not (
        set(orb["locked"]) | after.hard | set(orb["canthus"]["active"])
    ).intersection(ids)
    assert len(ids) == 12 and (after.moves[key, ids, 2] < 0).all()
    np.testing.assert_array_equal(ids, source["active"])
    np.testing.assert_array_equal(target, source["goals"])
    delta = after.moves[key, ids] - before.moves[key, ids]
    np.testing.assert_allclose(delta, source["delta_mm"], rtol=0, atol=1e-8)
    travel = norm(delta)
    assert travel.min() > 0 and travel.max() < 0.14

    def incident(mesh):
        return mesh[np.isin(mesh, ids).any(1)]

    cells, rails, faces = map(incident, (after.cells, after.paths, after.faces))
    pairs = neighborhood(after.faces, np.unique(faces), after.hard)
    pairs = pairs[np.isin(pairs, ids).any((1, 2))]
    assert (len(cells), len(rails), len(pairs)) == (22, 42, 71 if outer else 73)
    assert (after.tags[np.isin(after.faces, ids).any(1)] == 1).all()
    touch = np.unique(np.r_[cells.ravel(), rails.ravel(), pairs.ravel(), grid.ravel()])
    assert not after.moves[[0, 3 - key]][:, touch].any()
    assert (side * after.points[touch, 0] > 0).all()
    proof = skin_clearance(after, faces, side, 0.1 if outer else 1.0)
    # Use the actual bilinear center tangents instead of the solver's diagonals.
    inverse = np.linalg.inv(np.linalg.qr(frames(after.points, cells))[1])
    lengths = norm(np.diff(after.points[rails], axis=1))
    samples = []
    for t in np.arange(1, 65) / 64:
        states = [d.points + t * d.moves[key] for d in (before, after)]
        angles = np.array([measures(p, target)[0] for p in states])
        arcs = np.stack([arc_turns(p, grid, SPANS, 1025, knots=True) for p in states])
        assert (angles[1] < angles[0]).all()
        # The second outer rail starts with three fixed stations.
        assert (arcs[1] - arcs[0] < 1e-9).all(), (side, outer, t, arcs[1] - arcs[0])
        assert (arcs[1, :, 3:] < arcs[0, :, 3:]).all()
        turns, spacing = np.array([measures(p, rails) for p in states]).transpose(
            1, 0, 2
        )
        folds = np.stack([hinges(p, pairs) for p in states])
        minimum = [np.min(norm(np.diff(p[rails], axis=1)) / lengths) for p in states]
        margin = np.array([clearance(p, cells).min() for p in states])
        assert 0 < margin[0] <= margin[1] and minimum[1] >= minimum[0] > 0
        for values in (turns, folds):
            assert values[1].max() < values[0].max()
            assert np.mean(values[1] ** 2) < np.mean(values[0] ** 2)
        assert spacing[1].max() <= spacing[0].max()
        worst = [
            (turns[1] - turns[0]).max(),
            (spacing[1] / spacing[0]).max(),
            (folds[1] - folds[0]).max(),
        ]
        assert np.all(np.array(worst) < [1, 1.03, 1]), (side, t, worst)
        stretch = np.stack(
            [
                np.linalg.svd(frames(p, cells) @ inverse, compute_uv=False)
                for p in states
            ]
        )
        extremes = []
        for v in (stretch[:, :, :1], stretch[:, :, 1:]):
            lo, hi = v[..., 1], v[..., 0]
            span = np.column_stack((lo.min((1, 2)), hi.max((1, 2))))
            assert span[1, 0] >= span[0, 0] and span[1, 1] <= span[0, 1], (
                side,
                outer,
                t,
                span,
            )
            assert lo[1].mean() > lo[0].mean() and hi[1].mean() < hi[0].mean()
            extremes.append(span)
        samples.append(
            {
                "blink": float(t),
                "goals_deg": angles.tolist(),
                "arc_peaks_deg": arcs.tolist(),
                "turn_rms": np.sqrt((turns**2).mean(1)).tolist(),
                "hinge_peak": folds.max(1).tolist(),
                "min_length_ratio": list(map(float, minimum)),
                "min_corner_sine": margin.tolist(),
                "worst_turn_ratio_fold": list(map(float, worst)),
                "center_corner_min_max": np.stack(extremes, axis=1).tolist(),
            }
        )
    np.testing.assert_allclose(
        samples[-1]["goals_deg"], source["closed_deg"], atol=1e-7, rtol=0
    )
    return {
        "side": side,
        "outer": outer,
        "active": ids.tolist(),
        "max_mm": float(travel.max()),
        "clearance": proof,
        "samples": samples,
    }


def compare_side(before, after, side):
    old, new = (orbit_for(d, side) for d in (before, after))
    for k in ("strip", "locked", "canthus"):
        assert old[k] == new[k]
    # Reconstruct the rails from the *previous* mesh, before reading new IDs.
    seed = np.asarray(old["strip"])[1::-1, :3]
    table = follow(before.paths, seed.T, 0, 25).T
    assert np.unique(table).size == table.size == 81
    valid = set(map(frozenset, before.cells))
    for k in range(len(table) - 1):
        for j in (0, 1):
            assert frozenset(table[k : k + 2, j : j + 2].flat) in valid
    ends = [compare_end(before, after, side, table, outer) for outer in (True, False)]
    active = np.concatenate([r["active"] for r in ends])
    key = 1 if side < 0 else 2
    changed = np.flatnonzero(norm(after.moves[key] - before.moves[key]) > 0)
    np.testing.assert_array_equal(changed, np.sort(active))
    assert not np.isin(changed, table[:, 0]).any()
    return {"side": side, "rails": table.tolist(), "ends": ends}


def plate(before, after, result, output):
    panels = []
    table = np.array(result["rails"])
    for row in result["ends"]:
        outer = row["outer"]
        yaw = 34 if outer else 5
        span = table[2:12] if outer else table[15:25]
        target = table[4, 1:2] if outer else table[20, 1:]
        aim = before.points + before.moves[1]
        dx, dy = camera(aim, (yaw, 0, 1, 0, 0), 1)[target, :2].mean(0) - 0.5
        for i, d in enumerate((before, after)):
            p = d.points + d.moves[1]
            skin = d.faces[np.isin(d.tags, (1, 2))]
            image = draw_surface(
                p,
                skin,
                d.cells,
                (yaw, 0, 0.104, dx, -dy),
                640,
                rails=span[:, 1:].T,
                posts=span,
                marked=target,
            )
            name = "精修前" if not i else "精修后"
            part = "外侧" if outer else "内侧"
            peak = max(row["samples"][-1]["goals_deg"][i])
            panels.append((f"{part}　/　{name}　最急转向 {peak:.2f}°", image))
    sheet(
        panels,
        2,
        "上眼睑  /  全闭眼时的两排支撑线",
        "皮肤层实导出。红线沿上睑，黄线为横截边，圆点标出转折站。位移未放大，角度按三维实长计算。",
    ).save(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("before_report", "before_dir", "after_report", "after_dir", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--plate", type=Path)
    args = parser.parse_args()
    a = load_export(args.before_report, args.before_dir)
    b = load_export(args.after_report, args.after_dir)
    unchanged_basis(a, b)
    channels(a, args.before_report)
    channels(b, args.after_report)
    np.testing.assert_array_equal(a.tags, b.tags)
    result = {
        "sha256": [a.sha256, b.sha256],
        "spans_mm": SPANS,
        "key_normals": normal_support(a, b),
        "sides": [compare_side(a, b, side) for side in (-1, 1)],
        "mixed_keys": check_mixed_keys(b.points, b.moves, b.cells),
    }
    if args.plate:
        plate(a, b, result["sides"][0], args.plate)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    print(
        "UPPER_LID",
        b.sha256,
        [r["samples"][-1]["goals_deg"] for s in result["sides"] for r in s["ends"]],
    )


if __name__ == "__main__":
    main()
