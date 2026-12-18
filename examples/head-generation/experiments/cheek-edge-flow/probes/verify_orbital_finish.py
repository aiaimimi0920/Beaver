"""Read back both orbital banks, including the untouched blink and malar exits."""

import argparse
import json
from pathlib import Path

import numpy as np
from mouth_audit import check_uv
from orbital_audit import orbital_banks
from orbital_motion import (
    WINDOWS,
    blink_field,
    malar_exit,
    mixed_drift,
    orbital_motion,
    rates,
)
from plot_return_flow import plot
from quad_projection import camera, sheet
from swept_clearance import skin_clearance
from verify_cheek_course import COLUMNS, check_pairs
from verify_jaw_envelope import paired
from verify_lid_sweep import COLUMNS as SWEEP_COLUMNS
from verify_lid_sweep import SPANS, skin_pairs
from verify_lower_relief import load
from verify_upper_wing import finish_groups

PANELS = {
    "lanes": (15, 28, 53),
    "lateral": (40, 76, 134),
    "inner": (28, 54, 95),
    "medial": (52, 102, 173),
    "active": (92, 178, 307),
    "sweep": (73, 142, 247),
}


def guard(key, change, diff):
    # The medial apron reaches an immovable crease, not an extra handle.
    assert (diff[:, :6] < 0).all(), (key, diff[:, :6].max(0))
    assert (diff[:, 6] <= 1e-9).all(), (key, diff[:, 6].max())
    if key != "medial":
        assert (diff[:, 6] < 0).all(), (key, change)


def measure_banks(a, b, row, *, junction=False):
    """Keep the original blink gauges available after the disk grows a rail."""
    side = row["side"]
    key = 1 if side < 0 else 2
    x, y = blink_field(a, key), blink_field(b, key)
    groups = [(k, row[k], counts) for k, counts in PANELS.items()]
    result = finish_groups(x, y, groups, guard)
    if junction:
        # Do not let a better extreme in one pose mask a worse one half-way
        # through closure. Check all 14 channels of every complete panel.
        for name, (old, new) in result.items():
            diff = np.subtract(new["samples"], old["samples"])
            diff[:, [4, 7, 9, 11, 13]] *= -1
            assert diff.max() < 1e-8, (name, diff.max(0))
        result["rates"] = {
            name: rates(x, y, row[name], counts)
            for name, counts in (
                ("lanes", (28, 49)),
                ("lateral", (76, 132)),
                ("medial", (102, 169)),
                ("active", (178, 301)),
            )
        }
        # A fixed five-cell exit also has neighbours beyond the measured
        # sweep. Include the corner of the first quad facing the temple.
        (step,) = [
            p
            for p in b.source["surface_crown"]["malar_step"]["panels"]
            if p["side"] == side
        ]
        result["step_ring"] = paired(x, y, step["cells"], (16, 20, 32, 57))
    result.update(
        side=side, step=malar_exit(x, y, row), history=orbital_motion(a, b, row)
    )
    return result


def compare(a, b, receipt, *, junction=False):
    side = receipt["side"]
    row = orbital_banks(a, a.index, side)
    for k, v in row.items():
        assert v == receipt[k], k
    result = measure_banks(a, b, row, junction=junction)
    for k, count, tol in (("lateral", 79, 0.14), ("medial", 102, 0.065)):
        ids = np.asarray(row[k]).ravel()
        mask = np.isin(a.faces, ids).any(1)
        tri = a.faces[mask]
        assert len(tri) == count
        plan = {
            "side": side,
            "inside": ids.tolist(),
            "rim": np.setdiff1d(tri, ids).tolist(),
        }
        surface = mixed_drift(a, b, tri, side)
        assert surface["mixed_upper_mm"] < tol, (k, surface)
        result[k + "_checks"] = {
            "surface": surface,
            "material": check_uv(a, b, plan, ear_masks=(mask, mask)),
            "clearance": skin_clearance(b, tri, side, 0.02),
            "nonadjacent": skin_pairs(b, tri, side, 0.4, patch_slack=0.00025),
        }
    return result


def plate(a, b, row, stats, output):
    images = []
    for j, (yaw, field, columns, name) in enumerate(
        (
            (27, "lanes", slice(0, 9), "外侧"),
            (8, "inner", slice(9, None), "鼻侧"),
        )
    ):
        aim = np.array(row[field])
        center = camera(a.points + a.moves[1], (yaw, 0, 1, 0, 0), 1)[aim, :2]
        x, y = center.mean((0, 1)) - 0.5
        view = (yaw, 0, 0.105, x, -y)
        for i, d in enumerate((a, b)):
            pic = plot(
                d,
                view,
                620,
                row["rows"][j],
                row["posts"][columns],
                aim.ravel(),
                key=1,
                weight=1,
            )
            values = stats[field][i]["samples"][-1]
            label = ("调整前", "调整后")[i]
            images.append(
                (
                    f"{name}　{label}　转角峰值 {values[1]:.2f}°　节距比 {values[2]:.2f}",
                    pic,
                )
            )
    sheet(
        images,
        2,
        "下眼睑到颧骨　/　全闭眼，等比例前后对照",
        "红色是横向眼眶带，黄色是通向脸颊的纵列。统计接触标记点的完整四边面区，角度由三维实边计算。",
    ).save(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("before", "after"):
        parser.add_argument(key, nargs=2, type=Path, metavar=("REPORT", "DIR"))
    parser.add_argument("crossings", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--junction", action="store_true", help="Audit the final post-arch blink"
    )
    args = parser.parse_args()
    image = args.output.with_suffix(".png")
    if image.exists() or args.output.exists():
        raise FileExistsError(args.output)
    a, b = load(*args.before), load(*args.after)
    for key in ("index", "cells", "paths", "faces", "tags"):
        np.testing.assert_array_equal(getattr(a, key), getattr(b, key))
    np.testing.assert_array_equal(a.moves[0], b.moves[0])
    stage = "lid_junction" if args.junction else "orbit_finish"
    receipt = json.loads(args.after[0].read_bytes())[stage]
    assert a.sha256 == receipt["parent_sha256"]
    assert [r["side"] for r in receipt["panels"]] == [-1, 1]
    check_pairs(a, b, json.loads(args.crossings.read_bytes()))
    sides = [compare(a, b, row, junction=args.junction) for row in receipt["panels"]]
    result = {
        "sha256": [a.sha256, b.sha256],
        "columns": COLUMNS,
        "sweep_columns": SWEEP_COLUMNS,
        "spans_mm": WINDOWS,
        "previous_mm": SPANS,
        "sides": sides,
    }
    plate(a, b, receipt["panels"][0], sides[0], image)
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(result, f, allow_nan=False, indent=2)
    for side in sides:
        print(
            "ORBIT",
            side["side"],
            side["history"][-1]["edge_center_sine"],
            side["active"][1]["peaks"],
        )


if __name__ == "__main__":
    main()
