"""Audit both moving cheek columns through speech and two independent blinks."""

import argparse
import json
from itertools import pairwise
from pathlib import Path

import numpy as np
from compare_orbital_turn import hinges
from compare_surface_finish import clearance, measures
from compare_surface_insets import neighborhood
from field_intersections import SAMPLES
from mouth_audit import check_uv, frames, norm, patch_distance
from physical_turn import arc_turns, follow
from quad_hypotheses import incidence
from quad_projection import camera, draw_surface, sheet
from swept_clearance import certify
from verify_lower_relief import load
from verify_malar_step import triangle_angles

COLUMNS = (
    "rms_turn",
    "peak_turn",
    "peak_pitch",
    "peak_aspect",
    "min_sine",
    "rms_hinge",
    "peak_hinge",
    "min_angle",
    "max_angle",
    "min_center",
    "max_center",
    "min_corner",
    "max_corner",
    "min_edge_mm",
)
SPANS = (2, 4, 6, 8)


def speech_clearance(d, patch, gap):
    """Cover every other non-adjacent triangle. Box-test all three keys first."""
    lo = d.points + np.minimum(d.moves, 0).sum(0)
    hi = d.points + np.maximum(d.moves, 0).sum(0)
    near, far = lo[d.faces].min(1), hi[d.faces].max(1)
    pairs = []
    for group in np.array_split(patch, 8):
        lower = lo[group].min(1)[:, None] - far
        upper = near - hi[group].max(1)[:, None]
        i, j = np.where((np.maximum(lower, upper) < gap).all(-1))
        free = ~(group[i, :, None] == d.faces[j, None, :]).any((1, 2))
        pairs.append((group[i[free]], d.faces[j[free]]))
    x, y = [np.concatenate(g) for g in zip(*pairs, strict=True)]
    assert len(x) and not d.moves[1:, np.unique(np.r_[x, y])].any()
    posed = np.stack((d.points, d.points + d.moves[0]), axis=1)
    proof = certify(posed[x].swapaxes(1, 2), posed[y].swapaxes(1, 2), gap)
    return dict(pairs=len(x), lower_mm=gap, **proof)


def check_pairs(a, b, receipt):
    """Face order may change. Match actual triples, including the other component."""

    def contacts(d, row):
        assert row["field"] == 0 and row["total"] == len(row["pairs"])
        hit = set()
        for i, j in row["pairs"]:
            assert type(i) is type(j) is int and 0 <= i < j < len(d.faces)
            pair = frozenset((frozenset(d.faces[i]), frozenset(d.faces[j])))
            assert len(pair) == 2 and pair not in hit
            hit.add(pair)
        return hit

    assert receipt["sha256"] == [a.sha256, b.sha256]
    for weights, old, new in zip(
        SAMPLES, receipt["base"], receipt["trial"], strict=True
    ):
        assert old["weights"] == new["weights"] == list(weights)
        assert contacts(a, old) == contacts(b, new)


def inspect(d, ids):
    cells, paths, faces = [
        g[np.isin(g, ids).any(1)] for g in (d.cells, d.paths, d.faces)
    ]
    adjacent = neighborhood(d.faces, np.unique(faces), set())
    pairs = adjacent[np.isin(adjacent, ids).any((1, 2))]
    return speech_samples(d, cells, paths, faces, pairs)


def speech_samples(d, cells, paths, faces, pairs):
    """Measure exactly the given triangles, stations and folds at every weight."""
    inv = np.linalg.inv(np.linalg.qr(frames(d.points, cells))[1])
    history = []
    for t in np.linspace(0, 1, 65):
        p = d.points + t * d.moves[0]
        turn, pitch = measures(p, paths)
        fold = hinges(p, pairs)
        length = norm(p[cells] - p[np.roll(cells, 1, 1)])
        aspect = length.max(1) / length.min(1)
        sine = clearance(p, cells)
        tri = triangle_angles(p, faces)
        sv = np.linalg.svd(frames(p, cells) @ inv, compute_uv=False)
        history.append(
            [
                np.mean(turn**2) ** 0.5,
                turn.max(),
                pitch.max(),
                aspect.max(),
                sine.min(),
                np.mean(fold**2) ** 0.5,
                fold.max(),
                tri.min(),
                tri.max(),
                sv[:, 0].min(),
                sv[:, 0].max(),
                sv[:, 1:].min(),
                sv[:, 1:].max(),
                length.min(),
            ]
        )
    values = np.asarray(history)
    worst = values.max(0)
    low = [4, 7, 9, 11, 13]
    worst[low] = values[:, low].min(0)
    return {
        "cells": len(cells),
        "stations": len(paths),
        "triangles": len(faces),
        "hinges": len(pairs),
        "peaks": worst.tolist(),
        "samples": history,
    }


def compare(a, b, row):
    free = row["active"]
    stats = {"side": row["side"]}
    for key in ("inside", "active"):
        before, after = [inspect(d, row[key]) for d in (a, b)]
        x, y = [np.array(data["samples"]) for data in (before, after)]
        assert (y[:, :2] < x[:, :2]).all()
        delta = np.subtract(after["peaks"], before["peaks"])
        assert (delta[[0, 1, 2, 3, 5, 6, 8, 10, 12]] < 0).all(), delta
        assert (delta[[4, 7, 9, 11, 13]] >= -1e-8).all(), delta
        if key == "inside":
            assert before["stations"] == 16 and after["stations"] == 24
            assert after["cells"] == before["cells"] == 13
            assert y[:, 1].max() < 19.5 and y[:, 7].min() > 23
            assert (y[:, 3] < x[:, 3]).all() and (y[:, 4] > x[:, 4]).all()
        stats[key] = [before, after]
    masks = [np.isin(d.faces, free).any(1) for d in (a, b)]
    tri = [d.faces[k] for d, k in zip((a, b), masks, strict=True)]
    rim = [np.setdiff1d(f, free) for f in tri]
    np.testing.assert_array_equal(*rim)
    chart = {"side": row["side"], "rim": rim[0].tolist(), "inside": free}
    stats["material"] = check_uv(a, b, chart, ear_masks=masks)
    stats["clearance"] = speech_clearance(b, tri[1], 0.65)
    core = tri[1][np.isin(tri[1], row["inside"]).any(1)]
    stats["core_clearance"] = speech_clearance(b, core, 0.85)
    shared = np.asarray(sorted(set(map(tuple, a.paths)) & set(map(tuple, b.paths))))
    shared = shared[np.isin(shared, free).any(1)]
    turns = []
    for t in np.linspace(0, 1, 65):
        x, y = [measures(d.points + t * d.moves[0], shared)[0] for d in (a, b)]
        turns.append(y - x)
    rise = float(np.max(turns))
    assert rise < 3, rise
    stats["worst_shared_increase_deg"] = rise
    stats["distances_mm"] = []
    for t in np.linspace(0, 1, 9):
        old, new = [
            (d.points + t * d.moves[0])[g] for d, g in zip((a, b), tri, strict=True)
        ]
        stats["distances_mm"].append(
            [patch_distance(old, new), patch_distance(new, old)]
        )
    assert np.max(stats["distances_mm"]) < 0.11
    # Compare only the four paths whose every edge exists in both exports.
    # The old poles interrupt continuity, but not the physical polylines.
    rows = follow(b.paths, row["rows"], 2, 2)
    cols = follow(b.paths, row["columns"], 2, 2)
    edges = set(incidence(a.cells))
    lines = [rows[::3], cols]
    for group in lines:
        assert all(tuple(sorted(t)) in edges for line in group for t in pairwise(line))
    for label, d in (("old", a), ("new", b)):
        angles = []
        for t in np.linspace(0, 1, 65):
            p = d.points + t * d.moves[0]
            angles.append(
                np.vstack([arc_turns(p, g, SPANS, 513, knots=True) for g in lines])
            )
        stats[label + "_equal_mm"] = np.max(angles, axis=0).tolist()
    return stats


def plate(a, b, row, stats, output):
    rows = follow(b.paths, row["rows"], 2, 2)
    cols = follow(b.paths, row["columns"], 2, 2)
    old = incidence(a.cells)
    dots = [i for i in row["inside"] if np.sum(a.cells == i) != 4]
    center = camera(a.points, (12, 0, 1, 0, 0), 1)[row["inside"], :2].mean(0) - 0.5
    view = (12, 0, 0.139, center[0], -center[1] - 0.004)
    images = []
    for t, name in ((0, "中性"), (1, "张嘴")):
        for i, d in enumerate((a, b)):
            p = d.points + t * d.moves[0]
            bands = [
                (x, y)
                for line in rows[1:3]
                for x, y in pairwise(line)
                if i or tuple(sorted((x, y))) in old
            ]
            picture = draw_surface(
                p,
                d.faces[np.isin(d.tags, (1, 2))],
                d.cells,
                view,
                594,
                bands,
                cols,
                [] if i else dots,
                unpaired=True,
            )
            data = stats["inside"][i]["samples"][64 * t]
            label = ("原版", "接通后")[i]
            images.append(
                (f"{name}　/　{label}　最长边与最短边之比 {data[3]:.2f}", picture)
            )
    sheet(
        images,
        2,
        "口角外侧至下颊　/　等面数重接",
        "红色为中间两排，黄色为穿过该处的纵列，圆点为原来的三、五向汇流点。仅画实际格边。",
    ).save(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("before", "after"):
        parser.add_argument(key, nargs=2, type=Path, metavar=("REPORT", "DIR"))
    parser.add_argument("crossings", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    a, b = load(*args.before), load(*args.after)
    np.testing.assert_array_equal(a.index, b.index)
    np.testing.assert_array_equal(a.moves[1:], b.moves[1:])
    receipt = json.loads(args.after[0].read_bytes())["cheek_course"]
    assert a.sha256 == receipt["parent_sha256"]
    check_pairs(a, b, json.loads(args.crossings.read_bytes()))
    sides = [compare(a, b, row) for row in receipt["panels"]]
    result = {
        "sha256": [a.sha256, b.sha256],
        "columns": COLUMNS,
        "spans_mm": SPANS,
        "sides": sides,
    }
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, allow_nan=False, indent=2)
    plate(a, b, receipt["panels"][0], sides[0], args.output.with_suffix(".png"))
    print("CHEEK_COURSE", b.sha256, [s["inside"][1]["peaks"] for s in sides])


if __name__ == "__main__":
    main()
