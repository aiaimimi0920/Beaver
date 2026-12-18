"""Audit the upper blink on its own and through the complete temporal arch."""

import argparse
import json
from pathlib import Path

import numpy as np
from compare_surface_finish import measures
from orbital_motion import blink_field, mixed_drift, rates
from plot_return_flow import plot
from quad_projection import camera, sheet
from swept_clearance import skin_clearance
from verify_cheek_course import COLUMNS, check_pairs
from verify_jaw_envelope import STEPS, paired
from verify_lid_sweep import skin_pairs
from verify_lower_relief import load
from verify_temple_arch import compare as arch_compare


def compare(base, a, b, panel, arch):
    side = panel["side"]
    key = 1 if side < 0 else 2
    assert side == arch["side"]
    # Recover all 55 stations and recheck the *original* arch, rather than
    # allowing small regressions at each endpoint of an incremental series.
    whole = arch_compare(base, b, arch)
    x, y = blink_field(a, key), blink_field(b, key)
    ids = np.asarray(panel["active"])
    assert len(set(ids)) == 21
    groups = {}
    for name, group, counts, adjacent in (
        ("live", ids[:11], (21, 40, 42, 74), 64),
        ("support", ids, (34, 65, 68, 115), 108),
    ):
        groups[name] = paired(x, y, group, counts)
        groups[name]["rates"] = rates(x, y, group, (counts[1], adjacent))

    rows = np.array(whole["lines"]["upper"]["lines"])
    knots = np.array([rows[0, 4:7], rows[0, 5:8], rows[1, 6:9]])
    turns = np.array(
        [[measures(d.points + t * d.moves[0], knots)[0] for t in STEPS] for d in (x, y)]
    )
    # The front of the wedge has two neighbouring turns and one in the
    # following rail. A lower peak cannot simply move to the third station.
    assert (turns[1, -1] < turns[0, -1] - 1.5).all(), turns[:, -1]
    tri = b.faces[np.isin(b.faces, ids).any(1)]
    assert len(tri) == 64
    surface = mixed_drift(a, b, tri, side)
    assert surface["mixed_upper_mm"] < 0.06
    return {
        "side": side,
        "regions": groups,
        "stations": knots.tolist(),
        "turns_deg": turns.tolist(),
        "surface": surface,
        "clearance": skin_clearance(b, tri, side, 0.02),
        "nonadjacent": skin_pairs(b, tri, side, 0.4),
        "original_arch": whole,
    }


def plate(a, b, result, path):
    lines = result["original_arch"]["lines"]
    rows = np.array(lines["upper"]["lines"])
    posts = np.array(lines["posts"]["lines"])
    marked = np.array(result["stations"])[:, 1]
    screen = camera(a.points + 0.5 * a.moves[1], (38, 0, 1, 0, 0), 1)
    x, y = screen[posts[:, 1:6], :2].mean((0, 1)) - 0.5
    view = (38, 0, 0.097, x, -y)
    images = []
    for k, pose in ((0, "睁眼"), (32, "半闭"), (64, "全闭")):
        for i, d in enumerate((a, b)):
            pic = plot(d, view, 540, rows[:3], posts, marked, key=1, weight=k / 64)
            turns = result["turns_deg"][i][k]
            label = " / ".join(f"{v:.2f}°" for v in turns)
            images.append((f"{pose}　{('原版', '精修')[i]}　{label}", pic))
    sheet(
        images,
        2,
        "上睑外侧　/　支撑排与纵向转折",
        "标记为两排上的三处实边转角。只调整眼缝外侧的支撑网格，保留睫毛旁的一整排。",
    ).save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("before", "after", "--arch-base"):
        parser.add_argument(
            key,
            nargs=2,
            type=Path,
            metavar=("REPORT", "DIR"),
            **({"required": True} if key.startswith("--") else {}),
        )
    parser.add_argument("crossings", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or args.output.with_suffix(".png").exists():
        raise FileExistsError(args.output)
    base, a, b = [load(*p) for p in (args.arch_base, args.before, args.after)]
    receipt = json.loads(args.after[0].read_bytes())
    assert receipt["temple_arch"]["parent_sha256"] == base.sha256
    assert receipt["upper_glide"]["parent_sha256"] == a.sha256
    check_pairs(a, b, json.loads(args.crossings.read_bytes()))
    crown = b.source["surface_crown"]
    sides = [
        compare(base, a, b, row, arch)
        for row, arch in zip(crown["upper_glide"], crown["temple_arch"], strict=True)
    ]
    plate(a, b, sides[0], args.output.with_suffix(".png"))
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
            "UPPER_GLIDE",
            s["side"],
            s["surface"]["mixed_upper_mm"],
            np.asarray(s["turns_deg"])[:, -1].round(4),
        )


if __name__ == "__main__":
    main()
