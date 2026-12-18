"""Check the two-sector chin fit through speech on both sides of the exported face."""

import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from compare_surface_finish import measures
from physical_turn import follow
from plot_return_flow import plot
from quad_projection import camera, sheet
from surface_overlay import edges, track_bound
from verify_cheek_course import COLUMNS, check_pairs, inspect, speech_clearance
from verify_lower_relief import load
from verify_sparse_crown import survivors


def drift(a, b, old, new, inv):
    """Identify the common rim in parent space, ignoring the five retired slots."""
    assert not a.moves[1:, old].any() and not b.moves[1:, new].any()
    ids = np.unique(old)
    live = np.unique(new)
    assert set(inv[live]) < set(ids)
    slots = np.searchsorted(ids, inv[live])
    faces = [np.searchsorted(ids, t) for t in (old, inv[new])]
    (left, rim), (right, other) = map(edges, faces)
    np.testing.assert_array_equal(rim, other)
    start, va = a.points[ids], a.moves[0, ids]
    # Unreferenced samples are absent from the overlay, not snapped to a rim.
    finish, vb = start.copy(), va.copy()
    finish[slots] = b.points[live]
    vb[slots] = b.moves[0, live]
    return track_bound(start, finish, va, vb, faces, [left, right], rim, np.eye(3), 128)


def lines(row):
    rim = row["rim"]
    start, bend, pole, wing, cap, rail, jaw, back, _ = row["inside"]
    return [
        [rim[0], start, rail, rim[9]],
        [rim[1], bend, cap, jaw],
        [rim[-1], start, bend, pole],
        [rim[-2], rail, cap, wing, back],
    ]


def compare(a, b, row, inv):
    parent = a.index[row["source_inside"]]
    inner = row["inside"]
    before, after = inspect(a, parent), inspect(b, inner)
    assert (
        before["cells"],
        before["stations"],
        before["triangles"],
        before["hinges"],
    ) == (21, 23, 39, 65)
    assert (after["cells"], after["stations"], after["triangles"], after["hinges"]) == (
        16,
        25,
        29,
        50,
    )
    delta = np.subtract(after["samples"], before["samples"])
    delta[:, [4, 7, 9, 11, 13]] *= -1
    assert delta.max() < 1e-8, delta.max(0)
    assert (delta[:, [0, 1, 2, 4, 5, 6, 7, 8, 13]] < 0).all()
    assert (delta[1:, [9, 10, 12]] < 0).all()
    assert after["peaks"][6] < 22 and after["peaks"][13] > 3.6
    old = a.faces[np.isin(a.faces, parent).any(1)]
    new = b.faces[np.isin(b.faces, inner).any(1)]
    bound = drift(a, b, old, new, inv)
    assert bound["continuous_upper_mm"] < 0.15, bound
    routes = lines(row)
    for line in routes:
        follow(b.paths, [line], 0, 0)
    original = a.paths[np.isin(a.paths, parent).any(1)]
    shared = np.array(sorted(set(map(tuple, original)) & set(map(tuple, inv[b.paths]))))
    assert len(shared) == 14
    now = np.searchsorted(inv, shared)
    gains = []
    for t in np.linspace(0, 1, 65):
        prior = measures(a.points + t * a.moves[0], shared)[0]
        current = measures(b.points + t * b.moves[0], now)[0]
        gains.append(current - prior)
    worst = np.max(gains, axis=0)
    assert worst.max() < 3.9
    return {
        "side": row["side"],
        "before": before,
        "after": after,
        "lines": routes,
        "surface": bound,
        "clearance": speech_clearance(b, new, 0.85),
        "retained_triples": shared.tolist(),
        "max_turn_change_deg": worst.tolist(),
    }


def plate(a, b, row, stats, path):
    parent = a.index[row["source_inside"]]
    outer = parent[[0, 12, 2, 3, 13, 5, 0]]
    box = parent[[1, 4, 10, 9, 1]]
    routes = lines(row)
    marked = parent[[0, 1, 5, 9, 10, 11, 13]]
    x, y = camera(a.points, (-23, -79, 1, 0, 0), 1)[parent[4], :2] - 0.5
    spec = (-23, -79, 0.14, x, -y)
    panels = []
    for t, pose in ((0, "中性"), (1, "张嘴")):
        for name, d, rails, posts, stops in (
            ("before", a, [outer, box], (), marked),
            ("after", b, routes[:2], routes[2:], row["inside"][2:3]),
        ):
            values = stats[name]["samples"][64 * t]
            title = f"{pose}　{len(stops)} 个分流点　最短边 {values[13]:.2f} mm　折角峰值 {values[6]:.2f}°"
            panels.append((title, plot(d, spec, 620, rails, posts, stops, weight=t)))
    sheet(
        panels,
        2,
        "下巴底面　/　仰视同一侧，保留正脸三排横线",
        "左：原来的七格小环。右：两条横排与两条纵列穿过原收口。圆点为三向或五向交点，折角按真实相邻三角计算。",
    ).save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("before", "after"):
        parser.add_argument(key, nargs=2, type=Path, metavar=("REPORT", "DIR"))
    parser.add_argument("crossings", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    image = args.output.with_suffix(".png")
    if image.exists() or args.output.exists():
        raise FileExistsError(args.output)
    a, b = load(*args.before), load(*args.after)
    receipt = json.loads(args.after[0].read_bytes())
    assert receipt["chin_sole"]["parent_sha256"] == a.sha256
    inv = survivors(receipt, "chin_sole", len(b.points))
    np.testing.assert_array_equal(a.rows, inv[b.rows])
    np.testing.assert_array_equal(a.points[a.rows], b.points[b.rows])
    np.testing.assert_array_equal(a.moves[:, a.rows], b.moves[:, b.rows])
    check_pairs(
        a,
        SimpleNamespace(faces=inv[b.faces], sha256=b.sha256),
        json.loads(args.crossings.read_bytes()),
    )
    panels = b.source["surface_crown"]["chin_sole"]
    sides = [compare(a, b, row, inv) for row in panels]
    result = {"sha256": [a.sha256, b.sha256], "columns": COLUMNS, "sides": sides}
    plate(a, b, panels[1], sides[1], image)
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(result, f, allow_nan=False, indent=2)
    for side in sides:
        print("CHIN_SOLE", side["side"], side["surface"], side["after"]["peaks"])


if __name__ == "__main__":
    main()
