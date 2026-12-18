"""Independent whole-quad orientation checks across the full speech interval."""

from itertools import pairwise
from math import comb

import numpy as np


def positive(coefficients, depth=0):
    """Certify quartic Bernstein curves by convex hull, subdividing only uncertain ones."""
    passed = coefficients.min(axis=1) > 0
    if depth >= 12:
        return passed
    active = ~passed & (coefficients[:, 0] > 0) & (coefficients[:, -1] > 0)
    if active.any():
        row = coefficients[active]
        first, last = [row[:, 0]], [row[:, -1]]
        while row.shape[1] > 1:
            row = (row[:, 1:] + row[:, :-1]) / 2
            first.append(row[:, 0])
            last.append(row[:, -1])
        passed[active] = positive(np.stack(first, axis=1), depth + 1) & positive(
            np.stack(last[::-1], axis=1), depth + 1
        )
    return passed


def corner_check(points, motion, cells):
    # Each edge is linear in MouthOpen. Corner normals and their mean are
    # quadratic. A positive dot product throughout excludes reentrant corners
    # that could be hidden by choosing the other diagonal for export.
    grid = np.asarray(cells)
    xy = np.stack((points[grid], (points + motion)[grid]))
    out = np.roll(xy, -1, axis=2) - xy
    into = np.roll(out, 1, axis=2)
    normals = np.stack(
        (
            np.cross(into[0], out[0]),
            (np.cross(into[0], out[1]) + np.cross(into[1], out[0])) / 2,
            np.cross(into[1], out[1]),
        )
    )
    mean = normals.mean(axis=2, keepdims=True)
    coef = np.zeros((*grid.shape, 5))
    for i in range(3):
        for j in range(3):
            weight = comb(2, i) * comb(2, j) / comb(4, i + j)
            coef[:, :, i + j] += weight * (normals[i] * mean[j]).sum(-1)
    valid = positive(coef.reshape(-1, 5)).reshape(grid.shape)
    return {
        "count": int(valid.size),
        "uncertified": int((~valid).sum()),
        "neutral_nonpositive": int((coef[:, :, 0] <= 0).sum()),
        "open_nonpositive": int((coef[:, :, -1] <= 0).sum()),
        "affected_cells": grid[~valid.all(axis=1)].tolist(),
    }


def check_flanks(info, faces, regions, topology, cells):
    """Prove the oriented disk replacements, then restore the legacy cage."""
    from collections import Counter

    def boundary(rows):
        used = Counter(
            (a, b) for _, *face in rows for a, b in zip(face, face[1:] + face[:1])
        )
        assert all(n == 1 for n in used.values())
        return {edge for edge in used if edge[::-1] not in used}

    plans = info["surface_bands"].get("flanks", [])
    insets = info["surface_bands"].get("insets", [])
    lips = info["surface_bands"].get("commissures", [])
    assert not insets or len(insets) == 4 and len(plans) == 2
    assert not lips or len(lips) == 2 and len(insets) == 4
    if not plans:
        return topology, cells
    assert len(plans) == 2
    retired = set(info["surface_retired"])
    size = int(faces.max()) + 1
    ids = [i for i in range(size + len(retired)) if i not in retired]
    restored = topology.copy()
    extra = []
    appended = []
    removed = []
    lip_removed = []
    # Boundary, inserted points, prior triangles, resulting tracked cells.
    specs = [(21, 3, 19, 14)] * 2
    if insets:
        specs += [(24, 3, 22, 13)] * 2 + [(6, 1, 4, 3)] * 2
    if lips:
        specs += [(6, 3, 4, 5)] * 2
    for plan, spec in zip(plans + insets + lips, specs, strict=True):
        length, count, source_count, cell_count = spec
        nodes = plan["nodes"]
        rim, inner = set(nodes[:length]), set(nodes[length:])
        assert len(rim) == length and len(inner) == count and not rim & inner
        appended.extend(nodes[length:])
        old = plan["source"]
        mask = np.isin(faces, nodes).all(1)
        outside = {edge[::-1] for edge in boundary(old)}
        for i in np.flatnonzero(mask):
            row = faces[i].tolist()
            if outside.intersection(zip(row, row[1:] + row[:1])):
                mask[i] = False
        assert np.all(mask[np.isin(faces, list(inner)).any(1)])
        new = [
            [int(tag), *map(int, f)]
            for tag, f in zip(regions[mask], faces[mask], strict=True)
        ]
        assert len(old) == source_count and len(new) == source_count + 2 * count
        assert {v for _, *row in old for v in row} == rim
        assert boundary(old) == boundary(new) and len(boundary(new)) == length
        assert all(row[0] in ((1, 2) if length == 21 else (1,)) for row in old + new)
        assert len(plan["cells"]) == cell_count
        if length == 6:
            kept = plan["removed"]
            assert len(kept) == 2 and {v for _, q in kept for v in q} == rim
            assert all(sum(set(t[1:]) <= set(q) for t in old) == 2 for _, q in kept)
            (removed if count == 1 else lip_removed).extend(kept)
        if length != 21:
            assert all(set(q) <= set(nodes) for q in plan["cells"])
        extra.extend(plan["cells"])
        for tag, *row in new:
            restored.remove((tag, *(ids[i] for i in row)))
        for tag, *row in old:
            restored.add((tag, *(ids[i] for i in row)))
    assert appended == list(range(size - len(appended), size))
    assert extra == cells[-len(extra) :]
    previous = cells[: -len(extra)]
    # Undo the two disk edits in reverse pass order: the indices in the
    # second replacement refer to the cage after the sublabial insets.
    for index, q in sorted(lip_removed):
        previous.insert(index, q)
    for index, q in sorted(removed):
        previous.insert(index, q)
    return restored, previous


def check_stations(before, after, bands):
    """Account for each stopped or redirected rail at a replacement disk."""
    expected = set()
    for patch in bands.get("insets", []):
        if not patch["removed"]:
            continue
        pole, outer, _, spoke, _, _, support = patch["nodes"]
        rows = {t for t in before if t[1] == outer}
        assert len(rows) == 2 and not any(t[1] == outer for t in after)
        expected.update(rows)
        (old,) = [t for t in before if t[1] == spoke and pole in t]
        end = next(v for v in old if v not in (pole, spoke))
        assert (min(end, support), spoke, max(end, support)) in after
        expected.add(old)
    for patch in bands.get("commissures", []):
        tip, _, low, hub, high, _, x, y, center = patch["nodes"]
        rows = {t for t in before if t[1] in (low, high)}
        assert len(rows) == 4
        assert not any(t[1] in (low, high, x, y, center) for t in after)
        expected.update(rows)
        (old,) = [t for t in before if t[1] == hub and tip in t]
        end = next(v for v in old if v not in (tip, hub))
        assert (min(end, center), hub, max(end, center)) in after
        assert (min(low, high), hub, max(low, high)) in before & after
        expected.add(old)
    assert before - after == expected


def check_bridge(chain, edges, points, motion, root):
    """Verify the actual one-sided exit and its spacing throughout speech."""
    assert len(set(chain)) == len(chain) == 5
    assert all(tuple(sorted(t)) in edges for t in pairwise(chain))
    np.testing.assert_allclose(points[chain[-1]], root, atol=1e-4, rtol=0)
    span = points[chain] + np.linspace(0, 1, 17)[:, None, None] * motion[chain]
    segments = np.diff(span, axis=1)
    assert (segments * [np.sign(root[0]), 1, 1] > 0).all()
    lengths = np.linalg.norm(segments, axis=-1)
    ratios = lengths[:, :-1] / lengths[:, 1:]
    tangent = segments / lengths[..., None]
    dot = (tangent[:, 1:] * tangent[:, :-1]).sum(-1)
    peak = np.degrees(np.arccos(np.clip(dot.min(), -1, 1)))
    assert lengths.min() > 2 and ratios.min() > 0.6 and ratios.max() < 1.65
    assert peak < 9
    return {"min_mm": float(lengths.min()), "peak_deg": float(peak)}


def check_profile(info, windows, old, new, ids):
    """Allow only the underside return and two skin samples before each ear."""
    from collections import Counter

    def boundary(faces):
        counts = Counter(
            tuple(sorted((i, j)))
            for row in faces
            for i, j in zip(row, (*row[1:], row[0]))
        )
        return {edge for edge, n in counts.items() if n == 1}

    av, _, af = old
    bv, bd, bf = new
    edges = boundary(bf)
    assert {(ids[i], ids[j]) for i, j in edges} == boundary(af)
    changed = {
        i for edge in edges for i in edge if not np.array_equal(av[ids[i]], bv[i])
    }
    expected = set()
    profile = info["surface_bands"]["profile"]
    roots = np.array(
        [ear["lower_bridge_root_position"] for ear in info["ear_root_fit"]]
    )
    roots[:, 2] += info["head_assembly_y_offset_m"]
    roots *= 1000
    bridges = []
    sags = []
    assert sorted(p["side"] for p in profile) == [-1, 1]
    assert profile[0]["arc"][0] == profile[1]["arc"][0]
    length = len(profile[0]["arc"])
    assert length in (9, 10)
    for row in profile:
        arc = row["arc"]
        assert len(set(arc)) == len(arc) == length and abs(bv[arc[0], 0]) < 0.01
        assert (np.diff(bv[arc, 0]) * row["side"] > 0).all()
        assert all(tuple(sorted(t)) in edges for t in pairwise(arc))
        if length == 10:
            assert "bridge" in row and "settle" in row["transition"]
            span = bv[arc] + np.linspace(0, 1, 17)[:, None, None] * bd[arc]
            depth = span @ [0, -np.tan(np.deg2rad(40)), 1]
            sag = (depth[:, 1:] - depth[:, :1]).min()
            assert sag > -0.05, (row["side"], sag)
            sags.append(float(sag))
        expected.update(arc[1:-1])
        if "bridge" in row:
            chain = row["bridge"]
            (root,) = roots[roots[:, 0] * row["side"] > 0]
            assert not set(chain).intersection(arc)
            assert np.array_equal(av[ids[chain[-1]]], bv[chain[-1]])
            bridges.append(check_bridge(chain, edges, bv, bd, root))
            expected.update(chain[2:4])
    assert len(bridges) in (0, 2)
    assert changed == expected and len(changed) == 2 * (length - 2 + len(bridges))
    offset = np.linalg.norm(bv[list(changed)] - av[[ids[i] for i in changed]], axis=1)
    assert offset.max() < 1.8
    assert len(windows) == 34
    for row in windows:
        for key in ("4", "8"):
            before, after = row[key]["grid"]
            assert np.all(np.asarray(after) < before), row
            assert row[key]["max_window_delta"] <= 1e-4, row
    return {
        "moved": len(changed),
        "max_mm": float(offset.max()),
        "bridges": bridges,
        "minimum_rise_mm": sags,
    }
