"""Recover the new cheek disks from the exported unpaired triangles and lid posts."""

from collections import Counter

import numpy as np
from course_audit import normal_decay, oriented
from orbital_audit import orbital_banks
from surface_bands import surface_network
from surface_overlay import directed_rim
from surface_quality import corner_check


def recover(a, b, side, index, lost):
    """Start with the four disappeared tips, independent of the generator's walk."""
    tips = [t for t in lost if (a.points[list(t), 0] * side > 0).all()]
    counts = Counter(i for t in tips for i in t)
    assert len(tips) == 4 and len(counts) == 8
    (fork,) = [i for i, n in counts.items() if n == 3]
    (stop,) = a.hard.intersection(counts)
    (removed,) = np.flatnonzero(np.isin(a.cells, list(counts)).all(1))
    center = set(a.cells[removed])
    posts = np.array(orbital_banks(a, index, side)["posts"])[:9]
    left, middle, foot, lower = posts[3:7, -1]
    assert fork == middle and left in counts and stop not in center
    (root,) = set(counts) - center - {fork, stop, left}
    (d,) = [i for i in center if frozenset([left, fork, i]) in tips]
    (u,) = [i for i in center if frozenset([root, fork, i]) in tips]
    assert frozenset([u, fork, d]) in tips
    (tri,) = [f for f in a.faces if d in f and u in f and set(f) <= center]
    (v,) = set(tri) - {u, d}
    (w,) = center - {u, v, d}
    assert frozenset([v, w, stop]) in tips
    rim = [left, fork, root, u, v, stop, w, d]
    grid = np.array([[left, fork, root, u], [d, left, u, v], [v, stop, w, d]])[
        :, ::side
    ]
    # Exactly one external quad connects the fixed crease to this disk.
    (neighbor,) = [q for q in a.cells if {stop, w} <= set(q)]
    (anchor,) = set(neighbor) & (a.hard - {stop})
    (back,) = set(neighbor) - {anchor, w, stop}
    quad = [anchor, back, w, stop]
    for data, edge in ((a, {back, stop}), (b, {anchor, w})):
        both = data.faces[np.isin(data.faces, quad).all(1)]
        assert len(both) == 2 and set.intersection(*map(set, both)) == edge
    # Reconstruct the moving set from the unchanged halo and the two outer
    # columns. No dependence on a fitted position, or on output vertex order.
    around = a.cells[np.isin(a.cells, list(center)).any(1)]
    outer = set(around.flat) - a.hard
    (q,) = [q for q in a.cells if {foot, root, fork} <= set(q)]
    field = outer.union(q, posts[1:7, 3:5].flat, [lower])
    assert len(field) == 28 and not field.intersection(a.hard)
    active = sorted(field)
    region = set(rim).union(quad)
    masks = [np.isin(data.faces, list(region)).all(1) for data in (a, b)]
    assert masks[0].sum() == 8 and np.array_equal(*masks)
    old, new = (data.faces[mask] for data, mask in zip((a, b), masks, strict=True))
    assert directed_rim(old) == directed_rim(new)
    changed = (oriented(old)[0] != oriented(new)[0]).any(1)
    slots = np.flatnonzero(masks[0])[changed]
    assert len(slots) == 5
    return {
        "side": side,
        "removed": int(removed),
        "cells": grid.tolist(),
        "rim": list(map(int, rim)),
        "neighbor": list(map(int, quad)),
        "slots": slots.tolist(),
        "active": list(map(int, active)),
    }


def verify_weave_record(crown, receipt, faces, cells, moves):
    assert ("malar_weave" in crown) == ("malar_weave" in receipt)
    if "malar_weave" not in crown:
        return
    assert "upper_relay" in receipt
    record = receipt["malar_weave"]
    assert record["parent_sha256"] != receipt["sha256"][1]
    verify_panels(crown, record, faces, cells, moves)


def verify_panels(crown, record, faces, cells, moves):
    paths, coupled = surface_network(cells, set(crown["hard"]))
    assert record["through"] == [len(paths) - 20, len(paths)]
    assert crown["paths"] == len(paths) and crown["coupled"] == len(coupled)
    assert len(record["panels"]) == 2
    for key, (plan, row) in enumerate(
        zip(crown["malar_weave"]["panels"], record["panels"], strict=True), 1
    ):
        assert row["side"] == 2 * key - 3
        for field in ("side", "rim", "neighbor", "removed", "cells", "active"):
            assert plan[field] == row[field]
        assert sorted(plan["slots"]) == row["slots"] and len(set(row["slots"])) == 5
        stations = sorted(p for p in paths if p[1] in row["rim"])
        assert len(stations) == 10 and np.array(stations).tolist() == row["stations"]
        ids = np.asarray(plan["active"])
        assert len(set(ids)) == len(ids) == 28 and not moves[3 - key, ids].any()
        assert ids[-4:].tolist() == [row["rim"][i] for i in (3, 4, 6, 7)]
        assert not set(ids).intersection(crown["hard"])
        assert np.flatnonzero(moves[key, ids].any(1)).tolist() == row["live"]
        assert len(row["live"]) == 17 and (moves[key, ids[row["live"]], 2] > 0).all()
        delta = np.asarray(plan["key_delta_mm"])
        assert (
            delta.shape == (28, 3)
            and np.flatnonzero(delta.any(1)).tolist() == row["live"]
        )
        np.testing.assert_allclose(
            np.linalg.norm(delta, axis=1).max(), row["max_key_mm"], rtol=0, atol=1e-8
        )
        np.testing.assert_allclose(
            plan["max_rest_mm"], row["max_rest_mm"], rtol=0, atol=1e-8
        )
        region = np.union1d(row["rim"], row["neighbor"])
        assert np.isin(faces[row["slots"]], region).all()
        np.testing.assert_array_equal(
            cells[np.isin(cells, row["rim"]).all(1)], row["cells"]
        )


def check_weave(a, b, index, trace_quads):
    assert a.hard == b.hard and a.flags == b.flags and a.oral == b.oral
    assert (
        a.sha256 != b.sha256 and a.source["surface_bands"] == b.source["surface_bands"]
    )
    assert len(a.points) == len(b.points) and len(a.faces) == len(b.faces)
    np.testing.assert_array_equal(a.moves[0], b.moves[0])
    np.testing.assert_array_equal(a.tags, b.tags)
    before, after = [data.source["surface_crown"] for data in (a, b)]
    stage = "malar_weave"
    assert "upper_relay" in before and stage not in before
    assert set(after) == set(before) | {stage}
    for k in before.keys() - {"cells", "paths", "coupled"}:
        assert before[k] == after[k]
    old, new = trace_quads(a), trace_quads(b)
    assert new < old and len(old) - len(new) == 8
    paths = [set(map(tuple, data.paths)) for data in (a, b)]
    assert paths[0] < paths[1] and len(paths[1] - paths[0]) == 20
    assert after["coupled"] == before["coupled"] + 22
    panels = []
    for key, plan in enumerate(after[stage]["panels"], 1):
        side = 2 * key - 3
        row = recover(a, b, side, index, old - new)
        ids = np.array(plan["active"])
        assert sorted(ids) == row["active"]
        mask = np.isin(a.faces, ids).any(1)
        np.testing.assert_array_equal(mask, np.isin(b.faces, ids).any(1))
        assert mask.sum() == 78 and (b.tags[mask] == 1).all()
        assert (side * b.points[b.faces[mask], 0] > 0).all()
        live = np.flatnonzero(a.moves[key, ids].any(1))
        assert len(live) == 17
        diff = b.moves[key] - a.moves[key]
        np.testing.assert_array_equal(np.flatnonzero(diff.any(1)), np.sort(ids[live]))
        np.testing.assert_allclose(diff[ids], plan["key_delta_mm"], rtol=0, atol=1e-8)
        change = np.linalg.norm(diff, axis=1).max()
        travel = np.linalg.norm(b.points[ids] - a.points[ids], axis=1).max()
        np.testing.assert_allclose(travel, plan["max_rest_mm"], rtol=0, atol=1e-8)
        assert change < 0.07 and travel < 3.2
        local = b.cells[np.isin(b.cells, ids).any(1)]
        corners = corner_check(b.points, b.moves[key], local)
        assert corners["count"] == 168 and not corners["uncertified"]
        stations = sorted(p for p in paths[1] - paths[0] if p[1] in row["rim"])
        assert len(stations) == 10
        panels.append(
            dict(
                row,
                active=ids.tolist(),
                live=live.tolist(),
                stations=np.array(stations).tolist(),
                corners=corners["count"],
                max_rest_mm=float(travel),
                max_key_mm=float(change),
            )
        )
    assert len(panels) == 2
    expected = a.cells.tolist()
    for row in sorted(panels, key=lambda r: r["removed"], reverse=True):
        j = row["removed"]
        expected[j : j + 1] = row["cells"]
    np.testing.assert_array_equal(expected, b.cells)
    slots = np.concatenate([p["slots"] for p in panels])
    np.testing.assert_array_equal(
        np.flatnonzero((a.faces != b.faces).any(1)), np.sort(slots)
    )
    free = np.concatenate([p["active"] for p in panels])
    np.testing.assert_array_equal(
        np.flatnonzero((a.points != b.points).any(1)), np.sort(free)
    )
    # Reindex changed corners before comparing the fixed fans. UVs and all
    # three movements must remain byte-identical on otherwise stationary points.
    source = np.arange(a.faces.size).reshape(a.faces.shape)
    for row in panels:
        region = np.union1d(row["rim"], row["neighbor"])
        lookup = {}
        for i in np.flatnonzero(np.isin(a.faces, region).all(1)):
            for j, v in enumerate(a.faces[i]):
                lookup[v] = 3 * i + j
        for i in row["slots"]:
            source[i] = [lookup[v] for v in b.faces[i]]
    np.testing.assert_array_equal(a.faces.ravel()[source], b.faces)
    fixed = ~np.isin(b.faces, free)
    np.testing.assert_array_equal(
        a.keys.reshape(-1, a.keys.shape[-1])[source[fixed]], b.keys[fixed]
    )
    delta = a.light.reshape(-1, a.light.shape[-1])[source] - b.light
    degrees, depth, peaks = normal_decay(
        b, free, b.faces, delta, {0: 12, 1: 5, 2: 1e-9}
    )
    assert not delta[(depth >= 2) | (b.tags != 1)[:, None]].any()
    base = np.linalg.norm(delta[..., :3], axis=-1)
    assert base[fixed].max() < 0.00027 and base.max() < 0.17
    assert after[stage]["rim"]["fans"] == 48 and after[stage]["shading"]["fans"] == 56
    report = {
        "parent_sha256": a.sha256,
        "panels": panels,
        "unpaired": [len(old), len(new)],
        "through": list(map(len, paths)),
        "slot_normal_degrees_by_min_ring": peaks,
        "fixed_normal_chord": float(base[fixed].max()),
        "anchor_degrees": float(degrees[np.isin(b.faces, list(b.hard))].max()),
    }
    verify_panels(after, report, b.faces, b.cells, b.moves)
    return report
