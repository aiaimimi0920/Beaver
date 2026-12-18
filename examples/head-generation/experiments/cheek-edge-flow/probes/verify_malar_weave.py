"""Keep the measured lower-lid rails, and audit the newly connected cheek separately."""

import argparse
import json
from copy import copy
from pathlib import Path

import numpy as np
from compare_surface_finish import measures
from orbital_audit import orbital_banks
from orbital_motion import WINDOWS, blink_field
from physical_turn import arc_turns, follow
from plot_finished_face import detail
from quad_projection import draw_surface, sheet
from verify_cheek_course import COLUMNS, check_pairs, inspect
from verify_jaw_envelope import STEPS, paired
from verify_lid_sweep import SPANS, sweep_routes
from verify_lower_relief import load
from verify_malar_step import triangle_angles
from verify_orbital_finish import PANELS, measure_banks
from weave_surface import compare_surface


def retained(a, b, row, *, history=False):
    """Compare at identical weights, line by line, including the previous crossing."""
    stations, banks, _ = sweep_routes(a, row["side"])
    columns = np.array(row["posts"])[:9]
    triples = np.lib.stride_tricks.sliding_window_view(columns, 3, axis=1)
    lines = np.array(row["rows"][0])
    for group in (stations, columns, lines, banks[0]):
        follow(b.paths, group, 0, 0)

    def sample(p):
        return np.r_[
            measures(p, stations)[0],
            measures(p, triples.reshape(-1, 3))[0].reshape(9, 4).max(1),
            arc_turns(p, lines, WINDOWS, 513, knots=True).ravel(),
            arc_turns(p, banks[0], SPANS, 513, knots=True).ravel(),
        ]

    old, new = [
        np.stack([sample(d.points + t * d.moves[0]) for t in STEPS]) for d in (a, b)
    ]
    assert old.shape == (65, 43)
    assert (new - old).max() < 1e-8, (new - old).max(0)
    return {
        "groups": ["crossing_12", "post_peaks_9", "rows_3x4", "previous_2x5"],
        "max_change_deg": (new - old).max(0).tolist(),
        "peaks_deg": [v.max(0).tolist() for v in (old, new)],
        **({"samples_deg": [old.tolist(), new.tolist()]} if history else {}),
    }


def landing(a, b, panel, stations):
    """Observe the same 18 triangles' footprint even where no quad existed before."""
    rim, ids = panel["rim"], panel["active"]
    around = a.cells[np.isin(a.cells, ids[-4:]).any(1)]
    region = np.union1d(around, rim)
    assert len(region) == 16
    angles, patch = [], []
    for d, counts in ((a, (40, 64)), (b, (42, 74))):
        tri = d.faces[np.isin(d.faces, region).all(1)]
        assert len(tri) == 18
        samples = np.array(
            [triangle_angles(d.points + t * d.moves[0], tri) for t in STEPS]
        )
        angles.append(np.stack([samples.min((1, 2)), samples.max((1, 2))], axis=1))
        stats = inspect(d, ids)
        assert (stats["cells"], stats["stations"]) == counts
        assert (stats["triangles"], stats["hinges"]) == (78, 129)
        patch.append(stats)
    assert (angles[1][:, 0] > angles[0][:, 0] + 6).all()
    assert (angles[1][:, 1] < angles[0][:, 1]).all()
    # The new ten stations have no baseline triples. Report the expanded
    # sample as well as the common subset; do not mix their denominators.
    old, new = [np.asarray(s["samples"]) for s in patch]
    change = new - old
    change[:, [4, 7, 9, 11, 13]] *= -1
    # Adding stations changes the RMS denominator, and the recycled cell
    # trades a little corner clearance for the two new crossings.
    assert np.delete(change, [0, 4], axis=1).max() <= 1e-8, change.max(0)
    assert new[:, 4].min() > 0.845
    assert len(stations) == 10
    added = np.array([measures(b.points + t * b.moves[0], stations)[0] for t in STEPS])
    assert added.max() < 19 and np.sqrt(np.mean(added**2)) < 15
    return {
        "region": region.tolist(),
        "triangle_min_max_deg": np.array(angles).tolist(),
        "patch": patch,
        "added_stations": stations.tolist(),
        "added_deg": added.tolist(),
        "added_rms_deg": float(np.sqrt(np.mean(added**2))),
    }


def compare(base, a, b, panel, fresh):
    side = panel["side"]
    key = 1 if side < 0 else 2
    row = orbital_banks(a, a.index, side)
    assert (
        row == orbital_banks(base, base.index, side) == orbital_banks(b, b.index, side)
    )
    ids = panel["active"]
    np.testing.assert_allclose(
        (b.moves[key] - a.moves[key])[ids], panel["key_delta_mm"], rtol=0, atol=1e-8
    )
    view = copy(b)
    view.paths = a.paths
    prior = measure_banks(base, view, row, junction=True)
    x, y = blink_field(a, key), blink_field(view, key)
    groups = {}
    for name in ("lanes", "lateral", "sweep", "active"):
        cells, count, folds = PANELS[name]
        groups[name] = paired(x, y, row[name], (cells, count, 2 * cells, folds))
    common = inspect(y, ids)
    added = np.array(sorted(p for p in fresh if p[1] in panel["rim"]))
    disk = landing(x, blink_field(b, key), panel, added)
    assert common["stations"] == 64
    assert (np.subtract(common["samples"], disk["patch"][0]["samples"])[:, 0] < 0).all()
    return {
        "side": side,
        "rates_from_arch": prior["rates"],
        "retained": retained(x, y, row),
        "banks": groups,
        "common_patch": common,
        "landing": disk,
        "surface": compare_surface(a, b, panel),
    }


def plate(a, b, panel, stats, out):
    row = orbital_banks(a, a.index, 1)
    rim = panel["rim"]
    across = follow(b.paths, [rim[2:6]], 2, 0)[0]
    down = follow(b.paths, [row["posts"][4]], 0, 3)[0]
    outer = follow(b.paths, [[rim[7], rim[4]]], 2, 2)[0]
    # Include the bottom of the landing and the actual eyelid contact. A
    # broken old path receives no highlight beyond its last through station.
    center = np.r_[rim, np.asarray(row["posts"])[:6, :3].ravel(), down[-2:]]
    view = detail(a.points + a.moves[2], center, -52, -5, 0.19)
    before = set(map(tuple, a.paths))

    def trace(line, extended):
        if not extended:
            for k, (u, v, w) in enumerate(zip(line, line[1:], line[2:])):
                if (min(u, w), v, max(u, w)) not in before:
                    return line[: k + 2]
            raise AssertionError("Expected an interrupted landing")
        return line

    photos = []
    for j, pose in ((0, "睁眼"), (32, "半闭"), (64, "全闭")):
        for i, d in enumerate((a, b)):
            rails = [row["rows"][0][-1], trace(across, i)]
            posts = [trace(down, i), trace(outer, i)]
            screen = draw_surface(
                d.points + STEPS[j] * d.moves[2],
                d.faces[np.isin(d.tags, (1, 2))],
                d.cells,
                view,
                574,
                rails,
                posts,
                unpaired=True,
            )
            angle = stats["landing"]["triangle_min_max_deg"][i][j][0]
            label = ("调整前", "接通后")[i]
            photos.append((f"{pose}　/　{label}　最小三角形内角 {angle:.2f}°", screen))
    sheet(
        photos,
        2,
        "下眼睑到颧骨　/　同机位看横排与纵列",
        "红线标横排，金线标纵列。旧版在不能直接贯通的地方停笔，未配对三角面保留全部边。",
    ).save(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("arch", "before", "after"):
        parser.add_argument(key, nargs=2, type=Path, metavar=("REPORT", "DIR"))
    parser.add_argument("crossings", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    image = args.output.with_suffix(".png")
    if image.exists() or args.output.exists():
        raise FileExistsError(args.output)
    base, a, b = [load(*group) for group in (args.arch, args.before, args.after)]
    receipt = json.loads(args.after[0].read_bytes())
    assert receipt["lid_junction"]["parent_sha256"] == base.sha256
    assert receipt["malar_weave"]["parent_sha256"] == a.sha256
    np.testing.assert_array_equal(a.index, b.index)
    np.testing.assert_array_equal(a.moves[0], b.moves[0])
    check_pairs(a, b, json.loads(args.crossings.read_bytes()))
    old, new = [set(map(tuple, d.paths)) for d in (a, b)]
    assert old < new and len(new - old) == 20
    panels = b.source["surface_crown"]["malar_weave"]["panels"]
    assert [r["side"] for r in panels] == [-1, 1]
    sides = [compare(base, a, b, panel, new - old) for panel in panels]
    result = {
        "sha256": [base.sha256, a.sha256, b.sha256],
        "columns": COLUMNS,
        "rows_mm": WINDOWS,
        "previous_mm": SPANS,
        "sides": sides,
    }
    plate(a, b, panels[1], sides[1], image)
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(result, f, allow_nan=False, indent=2)
    for s in sides:
        print(
            "MALAR_WEAVE",
            s["side"],
            s["surface"]["drift"]["mixed_upper_mm"],
            s["landing"]["added_rms_deg"],
            s["banks"]["lanes"]["worst_change"],
        )


if __name__ == "__main__":
    main()
