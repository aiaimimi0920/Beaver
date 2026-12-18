"""Check the actual lower-lip / chin handoff over the full speech range."""

import argparse
import json
from pathlib import Path

import numpy as np
from compare_surface_finish import measures
from fan_audit import FRAME
from finish_audit import arc_layout
from physical_turn import arc_turns, follow
from plot_return_flow import plot
from quad_projection import camera, sheet
from surface_overlay import edges, track_bound
from verify_cheek_course import COLUMNS, check_pairs, inspect, speech_clearance
from verify_lower_relief import load

STEPS = np.linspace(0, 1, 65)
LARGER_IS_BETTER = [4, 7, 9, 11, 13]


def drift(a, b, inner):
    faces = [d.faces[np.isin(d.faces, inner).any(1)] for d in (a, b)]
    ids = np.unique(faces[0])
    np.testing.assert_array_equal(ids, np.unique(faces[1]))
    local = [np.searchsorted(ids, t) for t in faces]
    (left, rim), (right, border) = map(edges, local)
    np.testing.assert_array_equal(rim, border)
    bound = track_bound(
        a.points[ids],
        b.points[ids],
        a.moves[0, ids],
        b.moves[0, ids],
        local,
        [left, right],
        rim,
        FRAME,
        384,
    )
    assert bound["continuous_upper_mm"] < 0.15, bound
    return bound, speech_clearance(b, faces[1], 0.45)


def lines(row):
    body = row["inside"]
    rim = row["rim"]
    return [
        [rim[-1], body[3], body[2]],
        [body[0], body[3], body[4], body[11]],
        [rim[8], body[19], body[23], body[15]],
        [rim[6], body[17], body[23], body[21]],
        [body[16], body[17], body[18]],
        [body[18], body[19], body[20], rim[10]],
    ]


def retained(a, b, side):
    # Rewalk the original eleven paths in both exports. Never compare a
    # substitute shortcut, even when it ends at the same lip vertex.
    older, newer = [arc_layout(d, d.index, side) for d in (a, b)]
    keys = ("rows", "columns", "wrap", "lips")
    for key in keys:
        np.testing.assert_array_equal(older[key], newer[key])
    assert sum(len(newer[k]) for k in keys) == 11
    stats = {}
    for key, group, spans in (
        ("wrap", older["wrap"], (2, 4, 6, 8)),
        ("lip", older["lips"][1:], (2, 4, 6)),
    ):
        before, after = [
            np.array(
                [
                    arc_turns(
                        d.points + t * d.moves[0],
                        np.array(group),
                        spans,
                        513,
                        knots=True,
                    )[0]
                    for t in STEPS
                ]
            )
            for d in (a, b)
        ]
        delta = (after - before).max(0)
        if key == "wrap":
            # The uniform samples between knots move with total length.
            # Keep short windows within .001° and improve both long ones.
            assert delta[:2].max() < 0.001 and delta[2:].max() < -0.25, delta
        else:
            # At 2 and 4 mm the leading corner can switch segments in
            # mid-speech. Require each peak to fall at every sampled key.
            assert (delta < [-0.05, -0.15, -0.5]).all(), delta
        stats[key] = {
            "spans_mm": spans,
            "peak_deg": [v.max(0).tolist() for v in (before, after)],
            "max_change_deg": delta.tolist(),
        }
    return stats


def compare(a, b, row):
    ids = row["inside"]
    core = ids[:7]
    stats = {"side": row["side"], "routes": lines(row)}
    for line in stats["routes"]:
        follow(b.paths, [line], 0, 0)
    for label, old, new, counts in (
        ("handoff", ids, ids, [(47, 66, 92, 152), (47, 72, 92, 152)]),
        ("center", core + [ids[23]], core, [(14, 16, 27, 47), (13, 16, 25, 44)]),
    ):
        first, last = inspect(a, old), inspect(b, new)
        for v, numbers in zip((first, last), counts, strict=True):
            assert (
                tuple(v[k] for k in ("cells", "stations", "triangles", "hinges"))
                == numbers
            )
        # All fourteen range extrema; separately gate the changes at each
        # weight so a better final position cannot hide an intermediate fold.
        change = np.subtract(last["peaks"], first["peaks"])
        change[LARGER_IS_BETTER] *= -1
        assert (change < 0).all(), (label, change)
        diff = np.subtract(last["samples"], first["samples"])
        diff[:, LARGER_IS_BETTER] *= -1
        if label == "handoff":
            assert diff[:, 2:].max() < 1e-8, diff.max(0)
            assert diff[:, 0].max() < 0.25 and diff[:, 1].max() < 0.8
        else:
            assert last["peaks"][13] > 1.27 and last["peaks"][11] > 0.39
            # The central sample set changes from 14 to 13 cells. Record the
            # crossover instead of claiming every single weight improved.
            assert (diff.max(0)[:6] < [2.45, 6.3, 0.055, 0, 0.21, 0.085]).all()
            assert diff[:, 6:].max() < 1e-8
        stats[label] = [first, last]
        stats[label + "_max_regression"] = diff.max(0).tolist()
        stats[label + "_worst_weight"] = STEPS[diff.argmax(0)].tolist()
    old = a.paths[np.isin(a.paths, ids).any(1)]
    same = np.asarray(sorted(set(map(tuple, old)) & set(map(tuple, b.paths))))
    assert len(same) == 63
    growth = []
    for t in STEPS:
        start, end = [measures(d.points + t * d.moves[0], same)[0] for d in (a, b)]
        growth.append(end - start)
    peak = float(np.max(growth))
    assert peak < 3.9, peak
    stats["worst_shared_turn_rise_deg"] = peak
    stats["prior_arcs"] = retained(a, b, row["side"])
    stats["surface"], stats["clearance"] = drift(a, b, ids)
    return stats


def plate(a, b, panels, sides, path):
    pics = []
    pivot = panels[0]["rim"][-1]
    x, y = camera(a.points, (0, 0, 1, 0, 0), 1)[pivot, :2] - 0.5
    for t, pose in ((0, "中性"), (0.5, "半张嘴"), (1, "张嘴")):
        for j, d in enumerate((a, b)):
            reds, yellows, marks = [], [], []
            for row in panels:
                body = row["inside"]
                if j:
                    paths = lines(row)
                    reds.extend([paths[0], paths[2]])
                    yellows.extend([paths[1], paths[3]])
                else:
                    reds.extend([[pivot, body[3], body[2]], [pivot, body[23], body[2]]])
                marks.extend(i for i in body if np.sum(d.cells == i) != 4)
            if not j:
                marks.append(pivot)
            view = (0, 0, 0.197, x, -y)
            picture = plot(d, view, 614, reds, yellows, marks, weight=t)
            metrics = sides[1]["center"][j]["samples"][round(64 * t)]
            stage = ("原版", "重接后")[j]
            text = f"{pose}　/　{stage}　中央最短边 {metrics[13]:.2f} mm　折角 {metrics[6]:.1f}°"
            pics.append((text, picture))
    sheet(
        pics,
        2,
        "下唇至下巴　/　拆开中线六向汇流，补到两侧转弯处",
        "左：中央两条支路挤在一起。右：横排与纵列分开穿过。圆点是非四向交点，图中不画导出对角线。",
    ).save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("before", "after"):
        parser.add_argument(key, nargs=2, type=Path, metavar=("REPORT", "DIR"))
    parser.add_argument("crossings", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    img = args.output.with_suffix(".png")
    if img.exists() or args.output.exists():
        raise FileExistsError(args.output)
    a, b = load(*args.before), load(*args.after)
    assert (
        json.loads(args.after[0].read_bytes())["chin_fan"]["parent_sha256"] == a.sha256
    )
    np.testing.assert_array_equal(a.index, b.index)
    np.testing.assert_array_equal(a.moves[1:], b.moves[1:])
    np.testing.assert_array_equal(a.rows, b.rows)
    np.testing.assert_array_equal(a.points[a.rows], b.points[b.rows])
    np.testing.assert_array_equal(a.moves[:, a.rows], b.moves[:, b.rows])
    check_pairs(a, b, json.loads(args.crossings.read_bytes()))
    panels = b.source["surface_crown"]["chin_fan"]
    sides = [compare(a, b, row) for row in panels]
    plate(a, b, panels, sides, img)
    result = {"sha256": [a.sha256, b.sha256], "columns": COLUMNS, "sides": sides}
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    for s in sides:
        print("CHIN_FAN", s["side"], s["surface"], s["center"][1]["peaks"])


if __name__ == "__main__":
    main()
