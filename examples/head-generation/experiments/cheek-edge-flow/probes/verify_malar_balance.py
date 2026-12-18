"""Verify the same exported key against both the first buffer and its fitted halo."""

import argparse
import json
from pathlib import Path

import numpy as np
from malar_audit import blink_plate, blink_side
from ribbon_glb import primitive
from verify_profile import load_export


def unchanged_basis(before, after):
    """Only blink displacements can change in the final dense pass."""
    assert before.hard == after.hard
    for name in ("rows", "cells", "paths", "faces", "points"):
        np.testing.assert_array_equal(getattr(before, name), getattr(after, name))
    np.testing.assert_array_equal(before.moves[0], after.moves[0])
    a, b = [primitive(d.folder / "semantic_face_export.glb") for d in (before, after)]
    for i in (0, 1, 2, 4):
        np.testing.assert_array_equal(a[i], b[i])
    assert len(a[4]) == 3


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("support", "halo", "fitted"):
        parser.add_argument(key + "_report", type=Path)
        parser.add_argument(key + "_dir", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--plate", type=Path)
    args = parser.parse_args()
    support = load_export(args.support_report, args.support_dir)
    before = load_export(args.halo_report, args.halo_dir)
    after = load_export(args.fitted_report, args.fitted_dir)
    unchanged_basis(before, after)
    result = {
        "sha256": [d.sha256 for d in (support, before, after)],
        "vs_support": [blink_side(support, after, s) for s in (-1, 1)],
        "vs_halo": [blink_side(before, after, s, balanced=True) for s in (-1, 1)],
    }
    for side in result["vs_halo"]:
        assert side["changed"] == 35 and side["peak_mm"] < 0.025
        last = side["samples"][-1]
        print(
            side["side"],
            "peak stretch",
            last["peak_stretch"],
            "mm",
            side["peak_mm"],
            "closed peaks",
            [
                np.max(last[axis], axis=1).tolist()
                for axis in ("horizontal", "vertical")
            ],
        )
    if args.plate:
        blink_plate(support, after, result["vs_support"][0], args.plate)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    print("MALAR_BALANCE", result["sha256"])


if __name__ == "__main__":
    main()
