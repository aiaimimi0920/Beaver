"""Cross-check the exported lower blink at 64 weights and over continuous intervals."""

import argparse
import json
from pathlib import Path

import numpy as np
from compare_malar_coupling import compression_meter, vertical_stations
from compare_orbital_turn import blink_stations, hinges
from compare_surface_finish import clearance, measures
from compare_surface_insets import neighborhood
from lid_sweep_audit import sweep_chart
from mouth_audit import frames, norm
from physical_turn import arc_turns, follow
from plot_return_flow import plot
from quad_projection import camera, sheet
from swept_clearance import certify, skin_clearance
from verify_cheek_course import check_pairs
from verify_lower_relief import load
from verify_malar_balance import unchanged_basis
from verify_malar_step import triangle_angles

SPANS = (1, 2.5, 4, 6, 8)
COLUMNS = (
    "turn_rms",
    "turn_peak",
    "fold_rms",
    "fold_peak",
    "pitch_peak",
    "min_edge",
    "min_corner_sine",
    "min_center",
    "min_corner",
    "max_stretch",
    "min_triangle_deg",
    "mean_center",
    "mean_corner",
)


def skin_pairs(d, patch, side, gap, *, patch_slack=0.0):
    # Reject by a swept three-key box. For the remaining pairs, reserve
    # the whole possible mouth and opposite-eye movement before certifying
    # separation along this blink, not only at 65 sampled weights.
    skin = d.faces[np.isin(d.tags, [1, 2])]
    lower = d.points + np.minimum(d.moves, 0).sum(0)
    upper = d.points + np.maximum(d.moves, 0).sum(0)
    a = lower[patch].min(1)[:, None] - upper[skin].max(1)
    b = lower[skin].min(1) - upper[patch].max(1)[:, None]
    i, j = np.where((np.maximum(a, b) < gap).all(-1))
    other = ~(patch[i, :, None] == skin[j, None, :]).any((1, 2))
    rows, rest = patch[i[other]], skin[j[other]]
    channel = 1 if side < 0 else 2
    assert len(rows)
    reserve = norm(d.moves[[0, 3 - channel]]).sum(0)
    local = reserve[rows].max()
    assert local <= patch_slack
    extra = local + reserve[rest].max()
    pose = np.stack((d.points, d.points + d.moves[channel]), axis=1)
    proof = certify(pose[rows].swapaxes(1, 2), pose[rest].swapaxes(1, 2), gap + extra)
    return dict(pairs=len(rows), slack_mm=float(extra), lower_bound_mm=gap, **proof)


def hinge_tracks(faces, ids, hard):
    """Index a fold by its shared edge, even when an opposite corner changes."""
    local = faces[np.isin(faces, ids).any(1)]
    pairs = neighborhood(faces, np.unique(local), hard)
    pairs = pairs[np.isin(pairs, ids).any((1, 2))]
    keys = [tuple(sorted(set(a) & set(b))) for a, b in pairs]
    assert len(set(keys)) == len(keys) and all(len(k) == 2 for k in keys)
    order = sorted(range(len(keys)), key=keys.__getitem__)
    return [keys[i] for i in order], pairs[order]


def scan(d, ids, *, folds=None):
    cells, rails, faces = [
        g[np.isin(g, ids).any(1)] for g in (d.cells, d.paths, d.faces)
    ]
    pairs = hinge_tracks(d.faces, ids, d.hard)[1] if folds is None else folds
    edges = np.stack((cells, np.roll(cells, 1, 1)), 2).reshape(-1, 2)
    edges = np.unique(np.sort(edges, axis=1), axis=0)
    i, j = edges[np.isin(edges, ids).any(1)].T
    length = norm(d.points[i] - d.points[j])
    inverse = np.linalg.inv(np.linalg.qr(frames(d.points, cells))[1])
    assert (len(cells), len(rails), len(faces), len(pairs), len(i)) == (
        73,
        142,
        142,
        239,
        118,
    )

    def evaluate(p):
        a, b = measures(p, rails)
        fold = hinges(p, pairs)
        stretch = np.linalg.svd(frames(p, cells) @ inverse, compute_uv=False)
        low = stretch[:, :, -1]
        summary = np.array(
            [
                np.sqrt(np.mean(a * a)),
                a.max(),
                np.sqrt(np.mean(fold * fold)),
                fold.max(),
                b.max(),
                (norm(p[i] - p[j]) / length).min(),
                clearance(p, cells).min(),
                low[:, 0].min(),
                low[:, 1:].min(),
                stretch.max(),
                triangle_angles(p, faces).min(),
                low[:, 0].mean(),
                low[:, 1:].mean(),
            ]
        )
        return summary, (a, fold, np.log(b), -low[:, 0], -low[:, 1:], stretch[:, :, 0])

    return faces, evaluate


def sweep_routes(b, side):
    table, lanes, _ = sweep_chart(b, b.index, side)
    (strip,) = [
        row["orbit"]["strip"]
        for row in b.bands["insets"]
        if side * b.points[row["orbit"]["strip"][0][0], 0] > 0
    ]
    orbit = {"strip": strip, "blink": {"lanes": lanes}}
    across = blink_stations(orbit)
    down = vertical_stations(orbit, b.paths)
    target = np.vstack((across, down))
    follow(b.paths, target, 0, 0)
    outer = follow(b.paths, table[:10, 2:4].T, 1, 0)
    inner = follow(b.paths, table[9:, 2:3].T, 0, 1)
    tip = table[17:21, 2]
    medial = np.stack((tip[:3], tip[1:]))
    return target, (outer, inner), medial


def compare(a, b, side):
    key = 1 if side < 0 else 2
    _, lanes, ids = sweep_chart(a, a.index, side)
    _, _, verified = sweep_chart(b, b.index, side)
    np.testing.assert_array_equal(ids, verified)
    np.testing.assert_array_equal(
        np.flatnonzero((a.moves[key] != b.moves[key]).any(1)), np.sort(ids)
    )
    target, (outer, inner), medial = sweep_routes(b, side)
    gauge = compression_meter(a.points, a.cells, lanes)
    faces, test = scan(b, ids)
    history = []
    sign = np.array([-1] * 5 + [1] * 4 + [-1] + [1] * 3)
    for i in range(65):
        t = i / 64
        poses = [d.points + t * d.moves[key] for d in (a, b)]
        turns = np.stack([measures(p, target)[0] for p in poses])
        limits = np.stack([gauge(p) for p in poses])
        nose = np.stack([measures(p, medial)[0] for p in poses])
        arcs = np.stack(
            [
                np.vstack(
                    [
                        arc_turns(p, lines, SPANS, 513, knots=True)
                        for lines in (outer, inner)
                    ]
                )
                for p in poses
            ]
        )
        (old, left), (new, right) = map(test, poses)
        loss = np.array([np.max(v - u) for u, v in zip(left, right, strict=True)])
        if i:
            assert (turns[1] < turns[0]).all() and (nose[1] < nose[0]).all(), (
                side,
                t,
                turns,
                nose,
            )
            assert (limits[1] > limits[0]).all(), (side, t, limits)
            assert (arcs[1] < arcs[0]).all(), (side, t, arcs[1] - arcs[0])
            assert ((new - old) * sign >= -1e-8).all(), (
                side,
                t,
                dict(zip(COLUMNS, (new - old) * sign)),
            )
            assert (loss < [4, 2.1, 0.07, 0.02, 0.034, 0.07]).all(), (side, t, loss)
        history.append(
            {
                "blink": t,
                "targets": turns.tolist(),
                "edge_center_sine": limits.tolist(),
                "inner": nose.tolist(),
                "equal_mm": arcs.tolist(),
                "patch": [old.tolist(), new.tolist()],
                "worst_turn_fold_logpitch_center_corner_extension": loss.tolist(),
            }
        )
    assert turns[1, :4].max() < 25.5 and turns[1, 4:].max() < 26.6
    assert nose[1].max() < 29.5
    return {
        "side": side,
        "samples": history,
        "max_change_mm": float(norm(a.moves[key, ids] - b.moves[key, ids]).max()),
        "clearance": skin_clearance(b, faces, side, 0.02),
        "nonadjacent": skin_pairs(b, faces, side, 0.4),
    }


def plate(a, b, stats, path):
    views = []
    table, lanes, _ = sweep_chart(a, a.index, -1)
    final = stats["samples"][-1]
    for outer in (True, False):
        yaw = 27 if outer else 8
        rails = table[1:8, 2:4].T if outer else table[15:, 2:3].T
        posts = table[2:6, 1:] if outer else table[17:21, 1:4]
        aim = lanes if outer else table[18:20, 2:3]
        center = camera(a.points + a.moves[1], (yaw, 0, 1, 0, 0), 1)[aim, :2]
        x, y = center.mean((0, 1)) - 0.5
        view = (yaw, 0, 0.104 if outer else 0.082, x, -y)
        for k, d in enumerate((a, b)):
            picture = plot(d, view, 624, rails, posts, aim.ravel(), key=1, weight=1)
            label = ("原版", "精修")[k]
            if outer:
                angles = final["targets"][k]
                text = f"外侧　{label}　横向 {max(angles[:4]):.2f}°　纵向 {max(angles[4:]):.2f}°"
            else:
                theta = max(final["inner"][k])
                text = f"内侧　{label}　两处横向转折峰值 {theta:.2f}°"
            views.append((text, picture))
    sheet(
        views,
        2,
        "下眼睑至颧骨　/　全闭眼，同机位",
        "红线沿眼眶，黄线从下眼睑通向面颊。圆点是比较的测站；未放大位移，角度按三维实边计算。",
    ).save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("before", "after"):
        parser.add_argument(key, nargs=2, type=Path, metavar=("REPORT", "DIR"))
    parser.add_argument("crossings", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    a, b = load(*args.before), load(*args.after)
    receipt = json.loads(args.after[0].read_bytes())["lid_sweep"]
    assert a.sha256 == receipt["parent_sha256"]
    unchanged_basis(a, b)
    np.testing.assert_array_equal(a.index, b.index)
    np.testing.assert_array_equal(a.tags, b.tags)
    cross = json.loads(args.crossings.read_bytes())
    # A key-only edit has no neutral patch in field_intersections. Compare
    # actual triangle identities, not only the counts of each region pair.
    check_pairs(a, b, cross)
    assert cross["trial"] == cross["base"]
    sides = [compare(a, b, side) for side in (-1, 1)]
    result = {
        "sha256": [a.sha256, b.sha256],
        "spans_mm": SPANS,
        "columns": COLUMNS,
        "sides": sides,
    }
    plate(a, b, sides[0], args.out.with_suffix(".png"))
    with args.out.open("x", encoding="utf-8") as file:
        json.dump(result, file, allow_nan=False, indent=2)
    for side in sides:
        last = side["samples"][-1]
        print(
            "LOWER_LID",
            side["side"],
            side["max_change_mm"],
            last["targets"][1],
            last["edge_center_sine"][1],
            last["patch"][1],
        )


if __name__ == "__main__":
    main()
