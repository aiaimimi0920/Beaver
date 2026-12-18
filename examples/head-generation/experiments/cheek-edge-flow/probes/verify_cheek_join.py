"""Follow the same through-path across the movable cheek and fixed oral rim."""

import argparse
import json
from pathlib import Path

import numpy as np
from quad_projection import camera, draw_surface, sheet
from verify_panel_balance import score, windows
from verify_profile import load_export


def on_side(rows, side):
    (row,) = [row for row in rows if row["side"] == side]
    return row


def join_stations(before, after, side):
    cheek = windows(before, side)["cheek"]
    rim = on_side(after.bands["mouth_ribbons"], side)
    shoulder = on_side(after.bands["shoulders"], side)
    through = before.paths
    incoming = through[np.isin(through, shoulder["active"]).any(1)]
    oral = through[np.isin(through, rim["inside"]).any(1)]
    support = through[np.isin(through, shoulder["active"] + rim["inside"]).any(1)]
    assert (len(cheek), len(incoming), len(oral), len(support)) == (114, 197, 128, 319)
    # Adjacent four-valent continuations share an edge, not just a vertex.
    # No nearest-direction jump through a three- or five-valent junction.
    target = cheek[score(before.points, cheek).argmax()]
    around = through[np.isin(through, target).sum(1) >= 2]
    assert len(around) == 3 and target[1] in shoulder["active"]
    assert sum(np.isin(around, rim["inside"]).any(1)) == 1
    return {
        "cheek": cheek,
        "incoming": incoming,
        "oral": oral,
        "union": support,
        "adjacent": around,
    }


def contrast(old, new, zone):
    a, b = [score(v, zone) for v in (old, new)]
    increase = (b - a).argmax()
    return {
        "mean_deg": [float(x.mean()) for x in (a, b)],
        "p90_peak_deg": np.percentile([a, b], [90, 100], axis=1).T.tolist(),
        "old_peak_at": zone[a.argmax()].tolist(),
        "at_old_peak_deg": [float(x[a.argmax()]) for x in (a, b)],
        "new_peak_at": zone[b.argmax()].tolist(),
        "largest_increase_at": zone[increase].tolist(),
        "at_largest_increase_deg": [float(x[increase]) for x in (a, b)],
        "over_30_deg": [int((x > 30).sum()) for x in (a, b)],
    }


def compare(before, after, side):
    zones = join_stations(before, after, side)
    samples = []
    for t in np.linspace(0, 1, 17):
        old, new = [d.points + t * d.moves[0] for d in (before, after)]
        frame = {name: contrast(old, new, zone) for name, zone in zones.items()}
        for name in ("cheek", "incoming", "union", "adjacent"):
            row = frame[name]
            previous, peak = np.array(row["p90_peak_deg"])[:, 1]
            assert peak < min(31, previous)
            assert row["at_old_peak_deg"][1] < previous
        # The peak may migrate to the very next station. Also constrain
        # the total turning of that chain and the wider incoming patch.
        for name in ("adjacent", "incoming"):
            a, b = frame[name]["mean_deg"]
            assert b < a
        assert frame["oral"]["p90_peak_deg"][1][1] < 28
        samples.append({"open": float(t), **frame})
    return {
        "side": side,
        "stations": {name: len(zone) for name, zone in zones.items()},
        "chain": zones["adjacent"].tolist(),
        "samples": samples,
    }


def plate(before, after, result, dst):
    panels = []
    paths = np.array(result["chain"])
    target = result["samples"][0]["cheek"]["old_peak_at"]
    anchor = camera(before.points, (24, 0, 1, 0, 0), 1)[target[1], :2] - 0.5
    spec = (24, 0, 0.116, anchor[0], -anchor[1])
    for t, pose in ((0, "闭口"), (0.5, "半开"), (1, "张嘴")):
        for d, label in ((before, "调整前"), (after, "调整后")):
            p = d.points + d.moves[0] * t
            central = score(p, np.array([target]))[0]
            total = score(p, paths).sum()
            view = draw_surface(
                p, d.faces, d.cells, spec, 570, rails=paths, marked=[target[1]]
            )
            panels.append(
                (f"{pose}　{label}　原急转 {central:.1f}°　三站合计 {total:.1f}°", view)
            )
    sheet(
        panels,
        2,
        "颧下接到唇外  /  同一段面带的连续转向",
        "黄点是原本转弯最急的位置。红线沿真实连续边各多追一站，三站合计为转角绝对值之和。",
    ).save(dst)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("old_report", "new_report", "old_dir", "new_dir", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--plate", type=Path)
    args = parser.parse_args()
    before = load_export(args.old_report, args.old_dir)
    after = load_export(args.new_report, args.new_dir)
    np.testing.assert_array_equal(before.cells, after.cells)
    np.testing.assert_array_equal(before.paths, after.paths)
    result = {
        "sha256": [before.sha256, after.sha256],
        "sides": [compare(before, after, side) for side in (-1, 1)],
    }
    if args.plate:
        plate(before, after, result["sides"][0], args.plate)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    print("CHEEK_JOIN", result["sha256"], result["sides"][0]["stations"])


if __name__ == "__main__":
    main()
