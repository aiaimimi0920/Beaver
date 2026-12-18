"""Audit the entire inner lid and the additional cheek rail on the exported face."""

import argparse
import json
from pathlib import Path

import numpy as np
from compare_surface_finish import measures
from mouth_audit import check_uv
from orbital_audit import medial_bank, orbital_banks
from orbital_motion import WINDOWS, blink_field, mixed_drift, rates
from physical_turn import arc_turns, follow
from plot_return_flow import plot
from quad_projection import camera, sheet
from swept_clearance import skin_clearance
from verify_cheek_course import COLUMNS, check_pairs
from verify_jaw_envelope import STEPS, paired
from verify_lid_sweep import SPANS, skin_pairs, sweep_routes
from verify_lower_relief import load
from verify_orbital_finish import PANELS, measure_banks


def turns(x, y, posts, row, banks, nose, *, fixed_return=False):
    """No migration of the peak to another column, line or physical window."""
    samples = [[d.points + t * d.moves[0] for t in STEPS] for d in (x, y)]
    triples = np.lib.stride_tricks.sliding_window_view(posts[:, :6], 3, axis=1)
    vertical = np.array(
        [
            [measures(p, triples.reshape(-1, 3))[0].reshape(12, 4).max(1) for p in seq]
            for seq in samples
        ]
    )
    crossing = np.array([[measures(p, nose)[0] for p in seq] for seq in samples])
    for values in (vertical, crossing):
        assert (values[1] < values[0]).all(), (values[1] - values[0]).max(0)
    lines = {}
    extension = follow(x.paths, posts[4:, 5][None], 3, 1)
    for name, rails, spans in (
        ("medial", np.array(row["rows"][1]), WINDOWS),
        ("sweep", banks[1], SPANS),
        ("extension", extension, WINDOWS),
    ):
        follow(y.paths, rails, 0, 0)
        data = np.array(
            [
                [arc_turns(p, rails, spans, 513, knots=True) for p in seq]
                for seq in samples
            ]
        )
        delta = (data[1] - data[0]).max(0)
        if fixed_return and name == "extension":
            np.testing.assert_array_equal(x.points[rails], y.points[rails])
            np.testing.assert_array_equal(x.moves[:, rails], y.moves[:, rails])
            np.testing.assert_array_equal(data[0], data[1])
        else:
            assert delta.max() < 0, (name, delta)
            if name == "extension":
                assert (delta < -3).all()
        lines[name] = {
            "lines": rails.tolist(),
            "spans_mm": spans,
            "peaks_deg": data.max(1).tolist(),
            "max_change_deg": delta.tolist(),
        }
        if fixed_return and name == "medial":
            lines[name]["rows_8mm_deg"] = data[..., -1].tolist()
    return {
        "crossings_deg": crossing.tolist(),
        "columns_deg": vertical.tolist(),
        "lines": lines,
    }


def compare(base, a, b, side):
    row = orbital_banks(a, a.index, side)
    bank = medial_bank(a, a.index, side)
    assert (
        row == orbital_banks(base, base.index, side) == orbital_banks(b, b.index, side)
    )
    assert bank == medial_bank(b, b.index, side)
    key = 1 if side < 0 else 2
    x, y = blink_field(a, key), blink_field(b, key)
    posts = np.array(bank["posts"])
    ids = np.array(bank["active"])
    regions = {
        name: paired(x, y, row[name], (n, tracks, 2 * n, hinges))
        for name, (n, tracks, hinges) in PANELS.items()
    }
    for name, group, counts in (
        ("combined", ids, (61, 119, 122, 201)),
        ("extension", ids[36:], (18, 33, 36, 65)),
        ("contact_support", posts[4:11, 2], (16, 30, 32, 58)),
    ):
        regions[name] = paired(x, y, group, counts)
    for name, expected, group in (
        ("medial", (102, 169), row["medial"]),
        ("combined", (119, 197), ids),
    ):
        regions[name]["rates"] = rates(x, y, group, expected)
    support = regions["contact_support"]["stats"]
    old, new = [r["samples"][-1] for r in support]
    assert new[3] < old[3] and new[7] > old[7] and new[12] < old[12]
    # The outer bank can set the fastest rate in the union. Its old
    # improvements must persist, not be charged to a new inner-only edit.
    original = measure_banks(base, b, row, junction=True)
    mask = np.isin(a.faces, ids).any(1)
    tri = a.faces[mask]
    assert len(tri) == 120
    chart = {
        "side": side,
        "inside": ids.tolist(),
        "rim": np.setdiff1d(tri, ids).tolist(),
    }
    surface = mixed_drift(a, b, tri, side)
    assert surface["mixed_upper_mm"] < 0.065
    # Overlay the expanded disk: the original 102-triangle patch no
    # longer has a fixed boundary. Do not truncate at its moving edge.
    total = mixed_drift(base, b, tri, side)
    assert total["mixed_upper_mm"] < 0.065
    _, banks, nose = sweep_routes(a, side)
    return {
        "side": side,
        "regions": regions,
        "tracks": turns(x, y, posts, row, banks, nose),
        "surface": surface,
        "cumulative_surface": total,
        "material": check_uv(a, b, chart, ear_masks=(mask, mask)),
        "clearance": skin_clearance(b, tri, side, 0.02),
        "nonadjacent": skin_pairs(b, tri, side, 0.4, patch_slack=0.0005),
        "original_junction": original,
    }


def plate(a, b, result, path):
    tracks = result["tracks"]
    bank = medial_bank(a, a.index, -1)
    posts = np.array(bank["posts"])
    rows = [*posts[:, 2:5].T, posts[4:, 5]]
    marks = posts[7:10, 5]
    view = camera(a.points + 0.5 * a.moves[1], (10, 0, 1, 0, 0), 1)
    x, y = view[posts[:, 1:6], :2].mean((0, 1)) - 0.5
    images = []
    for step, pose in ((0, "睁眼"), (32, "半闭"), (64, "全闭")):
        for i, d in enumerate((a, b)):
            pic = plot(
                d,
                (10, 0, 0.125, x, -y),
                560,
                rows,
                posts[:, 1:],
                marks,
                key=1,
                weight=step / 64,
            )
            cross = max(tracks["crossings_deg"][i][step])
            ratio = result["regions"]["contact_support"]["stats"][i]["samples"][step][3]
            label = ("调整前", "调整后")[i]
            images.append(
                (
                    f"{pose}　{label}　转角 {cross:.2f}°　长短比 {ratio:.2f}",
                    pic,
                )
            )
    before, after = [item[0][0] for item in tracks["lines"]["extension"]["peaks_deg"]]
    sheet(
        images,
        2,
        "下眼睑至鼻侧面颊　/　纵列与第四排承接",
        f"鼻侧缓冲排 2 mm 转角 {before:.2f}° → {after:.2f}°。长短比取眼缝外 16 个支撑格的峰值。",
    ).save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("before", "after"):
        parser.add_argument(name, nargs=2, type=Path, metavar=("REPORT", "DIR"))
    parser.add_argument(
        "--junction-base", nargs=2, type=Path, metavar=("REPORT", "DIR"), required=True
    )
    parser.add_argument("crossings", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    image = args.output.with_suffix(".png")
    if image.exists() or args.output.exists():
        raise FileExistsError(args.output)
    base, a, b = [load(*r) for r in (args.junction_base, args.before, args.after)]
    receipt = json.loads(args.after[0].read_bytes())
    assert receipt["lid_junction"]["parent_sha256"] == base.sha256
    assert receipt["medial_fan"]["parent_sha256"] == a.sha256
    check_pairs(a, b, json.loads(args.crossings.read_bytes()))
    sides = [compare(base, a, b, side) for side in (-1, 1)]
    plate(a, b, sides[0], image)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(
            {
                "sha256": [base.sha256, a.sha256, b.sha256],
                "columns": COLUMNS,
                "sides": sides,
            },
            file,
            indent=2,
            allow_nan=False,
        )
    for s in sides:
        print(
            "MEDIAL_FAN",
            s["side"],
            s["surface"]["mixed_upper_mm"],
            s["tracks"]["lines"]["extension"]["peaks_deg"],
        )


if __name__ == "__main__":
    main()
