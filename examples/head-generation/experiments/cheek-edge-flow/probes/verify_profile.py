"""Audit two staged GLBs and their independent verify_surface_bands reports."""

import argparse
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from check_malar_buffer import check_buffers, check_mixed_keys
from compare_orbital_turn import read_motion
from compare_surface_finish import clearance, measures
from compare_surface_insets import surface_network
from profile_projection import projections, ribbon_balance
from quad_projection import camera
from ribbon_glb import primitive
from sleeve_audit import new_station_check


def load_export(path, folder):
    source = json.loads((folder / "generation_report.json").read_bytes())
    bands = source["surface_bands"]
    report = json.loads(path.read_bytes())
    keys = report["candidate"]
    with np.load(path.with_suffix(".npz")) as data:
        points, cells = data["new"], data["new_cells"]
        np.testing.assert_array_equal(cells, bands["cells"])
        moves = read_motion(data, folder)
        paths, _ = surface_network(cells.tolist(), set(bands["hard"]))
        rows = np.array([[r["ids"] for r in keys[str(k)]] for k in (-1, 1)])
        length = 11 if bands.get("sleeves") else 7
        assert len(paths) == bands["paths"] and rows.shape == (2, 3, length)
        np.testing.assert_array_equal(data["new_open"], points + moves[0])
        return SimpleNamespace(
            points=points,
            faces=data["new_faces"],
            cells=cells,
            bands=bands,
            hard=set(bands["hard"]),
            paths=np.array(paths),
            moves=moves,
            rows=rows,
            source=source,
            folder=folder,
            sha256=hashlib.sha256(
                (folder / "semantic_face_export.glb").read_bytes()
            ).hexdigest(),
        )


def rail_stats(points, rows, side):
    # Mirror the camera and screen, not the input mesh. Always follow the
    # same three topological rows toward the fork, including the last edge.
    screen = camera(points, (-side * 30, -40, 1, 0, 0), 1)[rows, :2] * [-side, 1]
    dx, dy = np.moveaxis(np.diff(screen, axis=1), -1, 0)
    assert (dx > 0).all()
    slope = np.degrees(np.arctan2(dy, dx))
    uphill = np.maximum(0, np.diff(slope, axis=1)).sum(1)
    width = np.linalg.norm(np.diff(points[rows], axis=0), axis=-1)
    triples = np.lib.stride_tricks.sliding_window_view(rows, 3, axis=1)
    turn, ratio = measures(points, triples.reshape(-1, 3))
    quads = np.stack(
        (rows[:-1, :-1], rows[1:, :-1], rows[1:, 1:], rows[:-1, 1:]), axis=-1
    )
    sine = clearance(points, quads.reshape(-1, 4)).reshape(2, -1, 4)
    return {
        "slope_deg": slope.tolist(),
        "reverse_deg": uphill.tolist(),
        "peak_deg": turn.reshape(3, -1).max(1).tolist(),
        "width_mm": width.tolist(),
        "cross_turn_deg": measures(points, rows.T)[0].tolist(),
        "max_step_mm": float(abs(np.diff(width, axis=1)).max()),
        "max_ratio": float(ratio.max()),
        "min_crossing_sine": sine.min(axis=(1, 2)).tolist(),
    }


def compare_rails(before, after):
    joined = bool(after.bands.get("sleeves"))
    end = 3 if joined else None
    np.testing.assert_array_equal(before.rows[:, :, :end], after.rows[:, :, :end])
    samples = []
    for k, side in enumerate((-1, 1)):
        for t in np.linspace(0, 1, 17):
            old, new = [
                rail_stats(d.points + t * d.moves[0], d.rows[k], side)
                for d in (before, after)
            ]
            assert sum(new["reverse_deg"]) < sum(old["reverse_deg"])
            assert new["max_step_mm"] < min(0.8, old["max_step_mm"])
            upper, lower = new["min_crossing_sine"]
            assert upper > max(0.56, old["min_crossing_sine"][0]) and lower > 0.68
            if joined:
                assert max(new["cross_turn_deg"]) < min(12, max(old["cross_turn_deg"]))
                assert min(upper, lower) > 0.74 and new["max_step_mm"] < 0.45
                assert max(new["reverse_deg"]) < 0.1 and new["max_ratio"] < 1.8
            if t == 0:
                assert max(new["reverse_deg"]) < 1
                assert lower > old["min_crossing_sine"][1]
                if joined:
                    assert min(upper, lower) > np.sin(np.deg2rad(60))
            samples.append(
                {"side": side, "open": float(t), "before": old, "after": new}
            )
    return samples


def compare_exits(before, after):
    """Include the outgoing edge past the highlighted three rows, and both belly fans."""
    results = []
    for k, side in enumerate((-1, 1)):
        a, b = before.rows[k, 0, -2:]
        # A regular four-way station can continue, a pole cannot. No
        # straightest-edge fallback at either end of the marked patch.
        (exit_path,) = [t for t in before.paths if t[1] == b and a in (t[0], t[2])]
        # The old exit fell into the underside; the new rows continue to
        # the protected seam. Check the entire continuation, not one bend.
        joined = bool(after.bands.get("sleeves"))
        outgoing = exit_path[None]
        if joined:
            window = np.lib.stride_tricks.sliding_window_view(
                after.rows[k, :, 2:], 3, axis=1
            )
            outgoing = window.reshape(-1, 3).copy()
            outgoing[:, ::2] = np.sort(outgoing[:, ::2], axis=1)
            assert set(after.rows[k, :, -1]) <= after.hard
        assert set(map(tuple, outgoing)) <= set(map(tuple, after.paths))
        (flank,) = [
            f
            for f in after.bands["flanks"]
            if side * after.points[f["nodes"][1], 0] > 0
        ]
        extra = np.array(flank["nodes"])[[17, 19]]
        patch = np.unique(after.cells[np.isin(after.cells, extra).any(1)])
        cells = after.cells[np.isin(after.cells, patch).any(1)]
        stations = after.paths[np.isin(after.paths, patch).any(1)]
        assert len(cells) == len(stations) == 23
        assert set(map(tuple, cells)) <= set(map(tuple, before.cells))
        assert set(map(tuple, stations)) <= set(map(tuple, before.paths))
        samples = []
        for t in np.linspace(0, 1, 17):
            values = []
            for d, exits in ((before, exit_path[None]), (after, outgoing)):
                p = d.points + t * d.moves[0]
                turn, ratio = measures(p, stations)
                values.append(
                    [
                        measures(p, exits)[0].max(),
                        turn.max(),
                        clearance(p, cells).min(),
                        ratio.max(),
                    ]
                )
            old, new = np.asarray(values)
            assert new[0] < min(old[0], 11 if joined else 83) and new[1] < min(
                old[1], 60
            )
            assert new[2] > max(old[2], 0.45) and new[3] < 2.5
            samples.append(
                {
                    "open": float(t),
                    "exit_peak_margin_ratio": np.asarray(values).tolist(),
                }
            )
        results.append(
            {
                "side": side,
                "exit": exit_path.tolist(),
                "continuation": outgoing.tolist(),
                "patch": patch.tolist(),
                "samples": samples,
            }
        )
    return results


def compare_corners(before, after):
    # Compare regions, not fictitious station correspondences inside a new fan.
    active = after.bands["commissures"]
    assert sorted(row["side"] for row in active) == [-1, 1]
    old = np.array([q for row in active for _, q in row["removed"]])
    new = np.array([q for row in active for q in row["cells"]])
    assert len(old) == 4 and len(new) == 10
    ribbons = after.bands.get("mouth_ribbons")
    if ribbons:
        # Compare the same outer boundary, not the obsolete guide fan or
        # numerically matching slots inside a new parameterization.
        guide = set(map(tuple, new))
        prior = [
            q for row in ribbons for _, q in row["removed"] if tuple(q) not in guide
        ]
        old = np.vstack((old, prior))
        new = np.array([q for row in ribbons for q in row["cells"]])
        assert len(old) == 132 and len(new) == 152
        transitions = after.bands.get("lip_transitions")
        if transitions:
            # Four of the fourteen old cells on each side belonged to the
            # ribbon. Compare the union, with no doubled or virtual faces.
            removed = {tuple(q) for row in transitions for _, q in row["removed"]}
            oral = set(map(tuple, new))
            fresh = {tuple(q) for row in transitions for q in row["cells"]}
            assert len(removed & oral) == 8 and len(fresh) == 52
            old = np.vstack((old, sorted(removed - oral)))
            new = np.array(sorted((oral - removed) | fresh))
            assert len(old) == 152 and len(new) == 196
    for d, grid in ((before, old), (after, new)):
        assert set(map(tuple, grid)) <= set(map(tuple, d.cells))
    fixed = np.array([row["nodes"][i] for row in active for i in (0, 1, 5)])
    np.testing.assert_array_equal(before.points[fixed], after.points[fixed])
    np.testing.assert_array_equal(before.moves[:, fixed], after.moves[:, fixed])
    hub_and_spokes = [row["nodes"][i] for row in active for i in (3, 6, 7, 8)]
    if ribbons:
        hub_and_spokes = [i for row in ribbons for i in row["inside"]]
    stations = after.paths[np.isin(after.paths, hub_and_spokes).any(1)]
    local = after.cells[np.isin(after.cells, hub_and_spokes).any(1)]
    edges = np.stack((local, np.roll(local, 1, axis=1)), axis=-1).reshape(-1, 2)
    a, b = edges[np.isin(edges, hub_and_spokes).any(1)].T
    samples = []
    for t in np.linspace(0, 1, 17):
        bounds = []
        for d, grid in ((before, old), (after, new)):
            p = d.points + t * d.moves[0]
            margin = clearance(p, grid)
            bounds.append([float(margin.min()), float(clearance(p, d.cells).min())])
        assert bounds[1][0] > 0.32 and bounds[1][1] >= bounds[0][1] - 1e-6
        shortest = np.linalg.norm(p[a] - p[b], axis=1).min()
        turn, spread = measures(p, stations)
        ratio = spread.max()
        assert shortest > 0.31 and ratio < 4
        if ribbons:
            assert len(stations) == 256 and bounds[1][0] > 0.54
            assert shortest > 0.60 and ratio < 2.95 and turn.max() < 28
        samples.append(
            {
                "open": float(t),
                "fan_and_all": bounds,
                "min_edge_mm": float(shortest),
                "peak_turn_deg": float(turn.max()),
                "max_ratio": float(ratio),
            }
        )
    return samples


def mirrored_folds(points, charts):
    """Match both exported normals across the front fold, regardless of split order."""
    ids = np.asarray(list(charts))
    a, b = [ids[side * points[ids, 0] > 0.001] for side in (-1, 1)]
    assert len(a) == len(b) == 6
    mirror = [-1, 1, 1]
    distance = np.linalg.norm(points[a, None] * mirror - points[b], axis=-1)
    pairs = distance.argmin(1)
    assert len(set(pairs)) == len(b) and distance.min(1).max() < 0.25
    results = []
    for i, j in zip(a, b[pairs], strict=True):
        cos = (charts[i] * mirror) @ charts[j].T
        worst = min(cos.max(0).min(), cos.max(1).min())
        angle = np.degrees(np.arccos(np.clip(worst, -1, 1)))
        assert angle < 1, (i, j, angle)
        results.append([int(i), int(j), float(angle)])
    return results


def chart_angles(d):
    _, tri, normals, _, _ = primitive(d.folder / "semantic_face_export.glb")
    folds = d.source["profile_normals"]["folds"]
    swings = dict(d.source["profile_normals"]["axis_turns"])
    assert len(folds) == 16 and len(swings) == 12
    assert set(swings) == {i for i, _, _ in folds if abs(d.points[i, 0]) > 0.001}
    result, charts = [], {}
    for i, base, target in folds:
        # Blender encodes the same custom normal in each loop's own split
        # normal space. Distinct floats within one quantization step do not
        # imply a third chart (especially at the midline boundary vertex).
        field = normals[tri[d.faces == i]]
        lengths = np.linalg.norm(field, axis=1)
        assert np.allclose(lengths, 1, rtol=0, atol=1.0e-5) and 0 < target < base
        unit = field / lengths[:, None]
        cos = unit @ unit.T
        ends = np.unravel_index(cos.argmin(), cos.shape)
        assert (cos[:, list(ends)].max(axis=1) > np.cos(np.deg2rad(0.02))).all()
        a, b = unit[list(ends)]
        charts[i] = unit[list(ends)]
        angle = np.degrees(np.arctan2(np.linalg.norm(np.cross(a, b)), a @ b))
        assert abs(angle - target) < 0.02
        assert 0 <= swings.get(i, 0) <= 4.00001
        assert swings.get(i, 0) + (base - target) / 2 <= 6.00001
        result.append([i, base, float(angle)])
    assert {int(np.sign(d.points[i, 0])) for i, _, _ in result} == {-1, 0, 1}
    return result, mirrored_folds(d.points, charts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in (
        "old_report",
        "new_report",
        "old_dir",
        "new_dir",
        "reference",
        "output",
    ):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    before = load_export(args.old_report, args.old_dir)
    after = load_export(args.new_report, args.new_dir)
    folds, mirror = chart_angles(after)
    inputs = [(d.points, d.faces, d.moves[0]) for d in (before, after)]
    result = {
        "sha256": [d.sha256 for d in (before, after)],
        "blink": check_buffers(before, after),
        "mixed_keys": check_mixed_keys(after.points, after.moves, after.cells),
        "profiles": projections(*inputs, primitive(args.reference)[:2]),
        "balance": ribbon_balance(before, after),
        "rails": compare_rails(before, after),
        "new_stations": new_station_check(after, measures),
        "exits": compare_exits(before, after),
        "commissure": compare_corners(before, after),
        "folds": folds,
        "fold_mirror_deg": mirror,
    }
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    print("PROFILE", result["sha256"], len(result["folds"]), "fold stations")


if __name__ == "__main__":
    main()
