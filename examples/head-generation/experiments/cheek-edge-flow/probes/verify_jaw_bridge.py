"""Audit 33 speech weights at the ear-front contraction and cheek diagonal."""

import argparse
import json
from pathlib import Path

import numpy as np
from compare_orbital_turn import hinges
from compare_surface_finish import clearance, measures
from compare_surface_insets import neighborhood
from plot_return_flow import plot
from quad_hypotheses import incidence
from quad_projection import camera, draw_surface, sheet
from verify_lower_relief import load
from verify_malar_step import tangent_frames, triangle_angles


def review(d, core, cut, existing, rim):
    live = np.isin(d.faces, core).any(1)
    cells = d.cells[np.isin(d.cells, core).any(1)]
    patch = d.faces[live]
    adjacent = neighborhood(d.faces, np.unique(patch), set())
    pairs = adjacent[np.isin(adjacent, core).any((1, 2))]
    uses = incidence(d.faces)
    open_edges = {e for e in incidence(patch) if len(uses[e]) == 1}
    assert open_edges == {tuple(sorted(rim[4:6]))}
    assert len(pairs) == (3 * len(patch) + 12) // 2 - len(open_edges)
    halves = d.faces[np.isin(d.faces, cut).all(1)]
    joint = neighborhood(d.faces, cut, set())
    assert len(joint) == 5 and len(halves) == 2
    assert not d.moves[1:, np.r_[core, cut]].any()
    paths = d.paths[np.isin(d.paths, core).any(1)]
    assert set(map(tuple, existing)) <= set(map(tuple, paths))
    _, r = np.linalg.qr(tangent_frames(d.points, cells))
    inverse = np.linalg.inv(r)
    samples, angles = [], []
    for weight in np.linspace(0, 1, 33):
        p = d.points + d.moves[0] * weight
        first, _ = measures(p, existing)
        turn, pitch = measures(p, paths)
        fold = hinges(p, pairs)
        cut_fold = hinges(p, joint)
        angle = triangle_angles(p, patch)
        stretch = np.linalg.svd(tangent_frames(p, cells) @ inverse, compute_uv=False)
        angles.append(turn)
        samples.append(
            [
                np.sqrt(np.mean(first**2)),
                first.max(),
                turn.max(),
                pitch.max(),
                angle.min(),
                angle.max(),
                clearance(p, cells).min(),
                np.sqrt(np.mean(fold**2)),
                fold.max(),
                stretch.min(),
                stretch.max(),
                triangle_angles(p, halves).min(),
                np.sqrt(np.mean(cut_fold**2)),
                cut_fold.max(),
            ]
        )
    sweep = np.array(samples)
    low = np.array([4, 6, 9, 11])
    worst = sweep.max(0)
    worst[low] = sweep[:, low].min(0)
    return (
        {
            "stations": len(paths),
            "samples": len(sweep),
            "cells": len(cells),
            "triangles": len(patch),
            "existing_rms_peak_deg": worst[:2].tolist(),
            "peak_turn_deg": float(worst[2]),
            "max_spacing_ratio": float(worst[3]),
            "triangle_deg": worst[4:6].tolist(),
            "min_corner_sine": float(worst[6]),
            "hinge_rms_peak_deg": worst[7:9].tolist(),
            "stretch": worst[9:11].tolist(),
            "cut_min_angle_deg": float(worst[11]),
            "cut_rms_peak_deg": worst[12:].tolist(),
            "swing_deg": float(np.ptp(angles, axis=0).max()),
        },
        sweep,
    )


def compare(a, b, row, inv):
    core, cut = np.array(row["inside"]), np.array(row["split"])
    parent = a.index[row["source_inside"]]
    existing = a.paths[np.isin(a.paths, parent).any(1)]
    remap = np.full(len(a.points), -1)
    remap[inv] = np.arange(len(inv))
    before, x = review(a, parent, inv[cut], existing, inv[row["rim"]])
    after, y = review(b, core, cut, remap[existing], row["rim"])
    assert before["stations"] == 4 and after["stations"] == 10
    assert (y[:, :2] < x[:, :2]).all()
    assert y[:, 2].max() < 20.1 and y[:, 3].max() < 2.45
    assert (y[:, 4] > x[:, 4] + 1.8).all() and (y[:, 5] < x[:, 5]).all()
    assert y[:, 6].min() > 0.81
    assert (y[:, 7:9] < x[:, 7:9]).all()
    assert (y[:, 9] >= x[:, 9] - 1e-5).all() and (y[:, 10] <= x[:, 10] + 1e-8).all()
    assert (y[:, 11] > x[:, 11] + 1.6).all()
    assert (y[:, 12:] < x[:, 12:]).all()
    return {"side": row["side"], "before": before, "after": after}


def plate(a, b, row, inv, stats, path):
    panels = []
    core, rim, cut = (row[k] for k in ("inside", "rim", "split"))
    old = a.index[row["source_inside"]].tolist()
    rails = [[rim[10], *core, rim[4]]]
    posts = [
        [rim[8], core[0], rim[0]],
        [rim[7], core[1], rim[1]],
        [rim[6], core[2], rim[2]],
    ]

    def view(ids, yaw, pitch, scale):
        screen = camera(b.points, (yaw, pitch, 1, 0, 0), 1)[ids, :2]
        x, y = screen.mean(0) - 0.5
        return yaw, pitch, scale, x, -y

    camera_a = view(core, 90, -25, 0.246)
    camera_b = view(cut, 47, -38, 0.094)
    panels.append(
        ("耳前　/　原菱形收口", plot(a, camera_a, 558, [old + old[:1]], (), old))
    )
    panels.append(
        ("耳前　/　一排横线、三列纵线", plot(b, camera_a, 558, rails, posts, core))
    )
    for d, key, diagonal, title in (
        (a, "before", inv[cut[::2]], "原切分"),
        (b, "after", cut[1::2], "新切分"),
    ):
        skin = d.faces[np.isin(d.tags, [1, 2])]
        picture = draw_surface(
            d.points + d.moves[0], skin, d.cells, camera_b, 558, [diagonal], raw=True
        )
        value = stats[key]["cut_min_angle_deg"]
        panels.append((f"张嘴　/　{title}　最小三角内角 {value:.2f}°", picture))
    sheet(
        panels,
        2,
        "耳前接到下颌　/　张嘴时的侧颊支撑",
        "上：仅显示有证据的格边和收口。下：显示真实三角网格，只换红色对角线，四角位置不动。",
    ).save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("before", "after"):
        parser.add_argument(key, nargs=2, type=Path, metavar=("REPORT", "DIR"))
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    a, b = load(*args.before), load(*args.after)
    receipt = json.loads(args.after[0].read_bytes())["jaw_bridge"]
    assert a.sha256 == receipt["parent_sha256"]
    inv = np.delete(np.arange(len(a.points)), receipt["retired_parent"])
    panels = b.source["surface_crown"]["jaw_bridge"]
    stats = [compare(a, b, r, inv) for r in panels]
    plate(a, b, panels[0], inv, stats[0], args.out.with_suffix(".png"))
    with args.out.open("x", encoding="utf-8") as file:
        json.dump(
            {"sha256": [a.sha256, b.sha256], "panels": stats},
            file,
            indent=2,
            allow_nan=False,
        )
    print("JAW_BRIDGE", [r["after"] for r in stats])


if __name__ == "__main__":
    main()
