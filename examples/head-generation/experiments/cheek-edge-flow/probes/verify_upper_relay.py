"""Re-read the medial upper lid and measure the original crossing at all blink weights."""

import json

import numpy as np
from compare_surface_finish import measures
from mouth_audit import check_uv
from orbital_audit import relay_bank
from orbital_motion import WINDOWS, blink_field, mixed_drift, rates
from plot_return_flow import plot
from quad_projection import camera, sheet
from swept_clearance import skin_clearance
from verify_cheek_course import COLUMNS
from verify_jaw_envelope import STEPS, inputs, paired
from verify_lid_sweep import skin_pairs
from verify_temple_arch import compare_lines


def compare(a, b, side):
    bank = relay_bank(a, a.index, side)
    assert bank == relay_bank(b, b.index, side)
    grid = np.array(bank["active"]).reshape(11, 3)
    key = 1 if side < 0 else 2
    x, y = blink_field(a, key), blink_field(b, key)
    rows, posts = np.array(bank["rows"]), np.array(bank["posts"])
    regions = {}
    for name, ids, counts, hinges in (
        ("support", grid, (48, 94, 96, 160), 158),
        ("crossing", grid[3:7], (20, 38, 40, 69), 65),
        ("old_wedge", bank["prior"], (22, 42, 44, 77), 73),
        ("brow", grid[:, 2], (24, 46, 48, 86), None),
        ("inner", grid[1:7, 0], (14, 26, 28, 51), None),
    ):
        result = paired(x, y, ids, counts)
        if hinges:
            result["rates"] = rates(x, y, ids, (counts[1], hinges))
        regions[name] = result
    # Compare identical triples on the three rails, not a relabelled maximum.
    knots = rows[:, 6:9]
    np.testing.assert_array_equal(knots, grid[3:6].T)
    turns = np.array(
        [[measures(d.points + t * d.moves[0], knots)[0] for t in STEPS] for d in (x, y)]
    )
    assert (turns[1] < turns[0] - 5).all()
    old, new = [np.array(r["samples"]) for r in regions["support"]["stats"]]
    assert new[-1, 1] < old[-1, 1] - 8
    assert new[-1, 3] < old[-1, 3] - 0.1 and new[-1, 4] > old[-1, 4]
    horizontal = compare_lines(x, y, rows, WINDOWS)
    assert np.max(horizontal["max_change_deg"]) < 0
    mask = np.isin(b.faces, grid).any(1)
    tri = b.faces[mask]
    assert len(tri) == 95
    chart = {
        "side": side,
        "inside": grid.ravel().tolist(),
        "rim": np.setdiff1d(tri, grid).tolist(),
    }
    surface = mixed_drift(a, b, tri, side)
    assert surface["mixed_upper_mm"] < 0.06
    return {
        "side": side,
        "regions": regions,
        "turns_deg": turns.tolist(),
        "rows": horizontal,
        "posts": compare_lines(x, y, posts, (1, 2, 4)),
        "surface": surface,
        "material": check_uv(a, b, chart, ear_masks=(mask, mask)),
        "clearance": skin_clearance(b, tri, side, 0.02),
        "nonadjacent": skin_pairs(b, tri, side, 0.4),
    }


def plate(a, b, record, path):
    rows = np.array(record["rows"]["lines"])
    posts = np.array(record["posts"]["lines"])
    x, y = (
        camera(a.points + 0.5 * a.moves[1], (8, 0, 1, 0, 0), 1)[posts, :2].mean((0, 1))
        - 0.5
    )
    view = (8, 0, 0.132, x, -y)
    pics = []
    for step, pose in ((0, "睁眼"), (32, "半闭"), (64, "全闭")):
        for i, d in enumerate((a, b)):
            pic = plot(d, view, 560, rows, posts, rows[:, 7], key=1, weight=step / 64)
            station = record["turns_deg"][i][step]
            angles = " / ".join(f"{angle:.2f}°" for angle in station)
            phase = ("调整前", "调整后")[i]
            pics.append((f"{pose}　{phase}　{angles}", pic))
    sheet(
        pics,
        2,
        "上眼睑鼻侧　/　三排转向与眉弓衔接",
        "三点按眼缝到眉弓的顺序标出，角度来自实际三维边。金色纵列跨过三排，眼缝接触点保持不动。",
    ).save(path)


def main():
    a, b, output = inputs("upper_relay")
    sides = [compare(a, b, side) for side in (-1, 1)]
    plate(a, b, sides[0], output.with_suffix(".png"))
    record = {"sha256": [a.sha256, b.sha256], "columns": COLUMNS, "sides": sides}
    with output.open("x", encoding="utf-8") as f:
        json.dump(record, f, indent=2, allow_nan=False)
    for s in sides:
        print(
            "UPPER_RELAY",
            s["side"],
            s["surface"]["mixed_upper_mm"],
            np.array(s["turns_deg"])[:, -1],
        )


if __name__ == "__main__":
    main()
