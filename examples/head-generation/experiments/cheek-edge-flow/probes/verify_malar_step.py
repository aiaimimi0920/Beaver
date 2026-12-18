"""Sample the changed malar disks at 65 blink weights, including their outside hinges."""

import argparse
import json
from pathlib import Path

import numpy as np
from compare_orbital_turn import hinges
from compare_surface_finish import clearance, measures
from compare_surface_insets import neighborhood
from mouth_audit import norm
from plot_return_flow import plot
from quad_projection import camera, sheet
from verify_lower_relief import load


def tangent_frames(points, grid):
    """Both tangents at each corner and at the bilinear center, not triangle diagonals."""
    v = points[grid]
    a, b, c, d = v.transpose(1, 0, 2)
    u = np.roll(v, -1, 1) - v
    w = np.roll(v, 1, 1) - v
    u = np.concatenate((u, (b - a + c - d)[:, None]), axis=1)
    w = np.concatenate((w, (d - a + c - b)[:, None]), axis=1)
    return np.stack((u, w), axis=-1)


def triangle_angles(p, faces):
    edges = np.roll(p[faces], -1, 1) - p[faces]
    v = edges / norm(edges)[..., None]
    return np.degrees(np.arccos((-v * np.roll(v, 1, 1)).sum(-1).clip(-1, 1)))


def scan(d, inside, lanes, key):
    def touched(group):
        return group[np.isin(group, inside).any(1)]

    cells = touched(d.cells)
    tri = touched(d.faces)
    pairs = neighborhood(d.faces, np.unique(tri), set())
    pairs = pairs[np.isin(pairs, inside).any((1, 2))]
    assert len(pairs) == (3 * len(tri) + 11) // 2
    assert not d.moves[[0, 3 - key]][:, cells].any()
    _, r = np.linalg.qr(tangent_frames(d.points, cells))
    undo = np.linalg.inv(r)

    def edges(p):
        return norm(np.roll(p[cells], -1, 1) - p[cells])

    rest = edges(d.points)
    rows, turns, folds = [], [], []
    for t in np.linspace(0, 1, 65):
        p = d.points + d.moves[key] * t
        angles = triangle_angles(p, tri)
        widths = edges(p)
        turn, pitch = measures(p, lanes)
        stretch = np.linalg.svd(tangent_frames(p, cells) @ undo, compute_uv=False)
        fold = hinges(p, pairs)
        turns.append(turn)
        folds.append(fold)
        rows.append(
            [
                t,
                angles.min(),
                angles.max(),
                (widths.max(1) / widths.min(1)).max(),
                clearance(p, cells).min(),
                pitch.max(),
                (widths / rest).min(),
                stretch.min(),
                stretch.max(),
            ]
        )
    t, lo, hi, ratio, sine, pitch, short, squeeze, peak = np.array(rows).T
    bend = np.array(turns)
    hinge = np.array(folds)
    limits = {
        "triangles": len(tri),
        "cells": len(cells),
        "stations": len(lanes),
        "hinges": len(pairs),
        "samples": len(t),
        "triangle_deg": [float(lo.min()), float(hi.max())],
        "max_cell_edge_ratio": float(ratio.max()),
        "min_corner_sine": float(sine.min()),
        "max_spacing_ratio": float(pitch.max()),
        "min_relative_edge": float(short.min()),
        "stretch": [float(squeeze.min()), float(peak.max())],
        "fold_rms_peak_deg": [float(np.sqrt((hinge**2).mean())), float(hinge.max())],
        "turn_rms_peak_deg": [float(np.sqrt((bend**2).mean())), float(bend.max())],
    }
    return limits, bend, np.array(rows)


def review(a, b, row):
    side = row["side"]
    key = 1 if side < 0 else 2
    inside = np.array(row["inside"])
    existing = a.paths[np.isin(a.paths, inside[:5]).any(1)]
    new = b.paths[np.isin(b.paths[:, 1], inside[[0, 1, 2, 3, 5]])]
    assert len(existing) == len(new) == 10
    current = np.vstack((existing, new))
    assert set(map(tuple, current)) == set(
        map(tuple, b.paths[np.isin(b.paths, inside).any(1)])
    )
    old, before, x = scan(a, inside[:5], existing, key)
    now, all_turns, y = scan(b, inside, current, key)
    after = all_turns[:, : len(existing)]
    fresh = all_turns[:, len(existing) :]
    swing = float(np.ptp(fresh, 0).max())
    assert swing < 0.15 and fresh.max() < 23
    gain = (before**2 - after**2).mean(1)
    assert (gain > 0).all() and (after - before).max() < 4.6
    assert (all_turns.max(1) < before.max(1)).all()
    assert (y[:, 1] > 19).all() and (y[:, 2] < x[:, 2]).all()
    assert (y[:, 3] < 3.2).all() and (y[:, 4] > 0.57).all()
    assert (y[:, 5] < x[:, 5]).all()
    assert (y[:, 6] >= x[:, 6] - 1e-8).all()
    assert (y[1:, 7] >= x[1:, 7]).all() and (y[:, 8] <= x[:, 8] + 0.00004).all()
    assert np.all(np.array(now["fold_rms_peak_deg"]) < old["fold_rms_peak_deg"])
    return {
        "side": side,
        "before": old,
        "after": now,
        "existing_rms_deg_after": float(np.sqrt((after**2).mean())),
        "max_existing_increase_deg": float((after - before).max()),
        "new_turn_deg": float(fresh.max()),
        "new_stations": new.tolist(),
        "max_new_station_swing_deg": swing,
    }


def plate(a, b, row, output):
    panels = []
    i, r = row["inside"], row["rim"]
    across = [[r[0], i[0], i[1], i[2], r[6]], [i[6], i[5], i[3], r[7]]]
    down = [[r[1], i[0], i[6]], [r[2], i[1], i[5], r[9]], [i[4], i[2], i[3], r[8]]]
    before = [[i[k], i[3]] for k in range(3)]
    for yaw, t in ((68, 0), (42, 1)):
        x, y = camera(a.points, (yaw, 0, 1, 0, 0), 1)[r, :2].mean(0) - 0.5
        view = (yaw, 0, 0.125, x, -y)
        for d, name, rails, posts in (
            (a, "原收口", before, ()),
            (b, "重接后", across, down),
        ):
            pose = d.points + d.moves[1] * t
            ids = i[:5] if d is a else i
            angle = triangle_angles(pose, d.faces[np.isin(d.faces, ids).any(1)]).min()
            image = plot(d, view, 590, rails, posts, key=1, weight=t)
            state = "睁眼" if t == 0 else "闭眼"
            panels.append((f"{state}　/　{name}　最小三角内角 {angle:.2f}°", image))
    sheet(
        panels,
        2,
        "颧骨上缘接入太阳穴　/　同姿态、同机位",
        "左：旧收口的三条实边。右：红色为横排，黄色为纵列。角度按局部导出的全部三角面计算。",
    ).save(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("before", "after"):
        parser.add_argument(key, nargs=2, type=Path, metavar=("REPORT", "DIR"))
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    a, b = load(*args.before), load(*args.after)
    receipt = json.loads(args.after[0].read_bytes())["malar_step"]
    assert a.sha256 == receipt["parent_sha256"]
    panels = b.source["surface_crown"]["malar_step"]["panels"]
    details = [review(a, b, row) for row in panels]
    plate(a, b, panels[0], args.out.with_suffix(".png"))
    with args.out.open("x", encoding="utf-8") as file:
        json.dump(
            {"sha256": [a.sha256, b.sha256], "panels": details},
            file,
            indent=2,
            allow_nan=False,
        )
    print("MALAR_STEP", [r["after"]["triangle_deg"] for r in details])


if __name__ == "__main__":
    main()
