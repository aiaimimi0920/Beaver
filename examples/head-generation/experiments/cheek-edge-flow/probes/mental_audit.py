"""Reconstruct the two disks, split polylines and continuing rails from actual exports."""

from itertools import pairwise

import numpy as np
from disk_audit import boundary, oriented_disk_mask
from surface_quality import corner_check
from verify_crown_export import trace_quads

from ribbon_profile import ribbon_sample
from surface_bands import surface_network


def retained_lines(a, b, lines):
    def protected(d):
        return {e: v for e, v in d.flags.items() if v[0] or v[2] or v[3]}

    flags = protected(a)
    edges = boundary(a.skin)
    added = set()
    crease = set()
    for line in lines:
        start, end = line[0], line[-1]
        new = line[1:-1]
        assert new and len(set(new)) == len(new) and added.isdisjoint(new)
        assert min(new) >= len(a.points) and max(start, end) < len(a.points)
        added.update(new)
        pair = tuple(sorted((start, end)))
        if pair in flags:
            value = flags.pop(pair)
            assert value[3] == 5
            crease.update(new)
            for i, j in pairwise(line):
                flags[tuple(sorted((i, j)))] = value
        else:
            path = line if (start, end) in edges else line[::-1]
            edges.remove((path[0], path[-1]))
            edges.update(pairwise(path))
        for t in (0, 1):
            old = a.points + t * a.moves[0]
            current = b.points + t * b.moves[0]
            expected = np.linspace(old[start], old[end], len(line))
            np.testing.assert_array_equal(current[[start, end]], old[[start, end]])
            np.testing.assert_allclose(current[line], expected, atol=0.00013, rtol=0)
    assert len(added) == 10 and len(crease) == 4
    assert b.hard == a.hard | crease and flags == protected(b)
    assert edges == boundary(b.skin)
    return added


def verify_rails(b, panels):
    paths = surface_network(b.cells.tolist())[0]
    through = {p for path in paths for p in (path, path[::-1])}
    for panel in panels:
        front, sole = panel["rows"], panel["sole"]
        assert len(front[0]) == 15 and np.shape(front[1:]) == (12, 17)
        assert np.shape(sole) == (9, 13) and front[-1][:13] == sole[0]
        # Count each column right through the shared landing. Neither the
        # material fold nor a convenient triangle diagonal can end a rail.
        grid = np.array([row[:12] for row in front + sole[1:]])
        for column in grid.T:
            assert len(set(column)) == len(column)
            assert all(p in through for p in zip(column, column[1:], column[2:]))
        for row in front[2:] + sole[1:-1]:
            assert all(p in through for p in zip(row, row[1:], row[2:]))
        for i, j in pairwise(panel["fold"]):
            touch = (b.faces == i).any(1) & (b.faces == j).any(1)
            assert sorted(b.tags[touch]) == [1, 2]
    left, right = panels

    def axis(p):
        return [row[0] for row in p["rows"] + p["sole"][1:]]

    assert axis(left) == axis(right)


def verify_lower(a, b, plan):
    assert a.oral == b.oral and b.oral["seam_edges"] == b.oral["lip_vertices"] == 60
    assert not b.oral["unpaired_or_reversed"] and not b.oral["collapsed_uv"]
    assert plan["source_vertices"] == len(a.points)
    panels = plan["panels"]
    assert [p["side"] for p in panels] == [-1, 1]
    old, new = trace_quads(a), trace_quads(b)
    assert len(old - new) == 2 and new < old
    lines = plan["subdivisions"]
    extra = retained_lines(a, b, lines)
    active = np.unique([*plan["free"], *extra])
    assert len(active) == len(plan["free"]) + len(extra)
    assert not a.hard.intersection(active)
    assert (
        np.isin(active, b.skin).all()
        and not np.isin(active, b.faces[~np.isin(b.tags, [1, 2])]).any()
    )
    assert not b.moves[1:, active].any()
    redirects = {(seq[0], seq[-1]): seq[:-1] for l in lines for seq in (l, l[::-1])}
    retired, removed, added = set(), set(), set()
    for panel in panels:
        rim = panel["rim"]
        expanded = [
            j for i, k in pairwise(rim + rim[:1]) for j in redirects.get((i, k), [i])
        ]
        for d, key, taken, ring in [
            (a, "old_slots", removed, rim),
            (b, "slots", added, expanded),
        ]:
            indices = panel[key]
            assert len(indices) == len(set(indices)) and taken.isdisjoint(indices)
            taken.update(indices)
            assert np.isin(d.tags[indices], [1, 2]).all()
            body = np.setdiff1d(d.faces[indices], ring)
            assert len(indices) == 2 * len(body) + len(ring) - 2
            mask = oriented_disk_mask(d.faces, ring, body, -panel["side"])
            np.testing.assert_array_equal(np.flatnonzero(mask), sorted(indices))
            if d is a:
                retired.update(body)
            else:
                assert set(d.faces[indices].flat) == {
                    i for row in panel["rows"] + panel["sole"] for i in row
                }
                assert not new.intersection(map(frozenset, d.faces[indices]))
                assert np.isin(body, active).all()
    assert retired <= set(active)
    outside = np.setdiff1d(np.arange(len(a.faces)), list(removed))
    np.testing.assert_array_equal(
        outside, np.setdiff1d(np.arange(len(b.faces)), list(added))
    )
    np.testing.assert_array_equal(a.faces[outside], b.faces[outside])
    np.testing.assert_array_equal(a.tags[outside], b.tags[outside])
    verify_rails(b, panels)
    return outside, sorted(retired), active, [len(old), len(new)]


def check_partitions(a, b, panels):
    """Recover both banks from the face stream, not the new vertex IDs."""

    def banks(d, slots, start, end):
        triangles = d.faces[slots]
        regions = d.tags[slots]
        field = d.light[slots, :, :3]
        # Only the outward oriented half-edges between 1 and 2 can be
        # followed. No unrelated sharp edge on the rim belongs to this run.
        uses = {}
        for row, tag in zip(triangles.tolist(), regions, strict=True):
            for u, v in pairwise(row + row[:1]):
                uses[u, v] = tag
        links = {
            (i, j) for (i, j), tag in uses.items() if tag == 1 and uses.get((j, i)) == 2
        }
        line = [start]
        while links:
            (edge,) = [edge for edge in links if line[-1] in edge]
            links.remove(edge)
            (following,) = set(edge) - {line[-1]}
            line.append(following)
        assert line[-1] == end and len(line) == len(set(line))
        arc = np.r_[
            0, np.cumsum(np.linalg.norm(np.diff(d.points[line], axis=0), axis=1))
        ]
        directions = []
        for tag in (1, 2):
            side = []
            for i in line:
                fan = field[(regions[:, None] == tag) & (triangles == i)]
                assert np.max(np.linalg.norm(fan - fan[0], axis=1)) < 0.0003
                side.append(fan[0])
            directions.append(np.array(side))
        return line, arc / arc[-1], directions

    result = []
    for panel in panels:
        fold = panel["fold"]
        old, s, original = banks(a, panel["old_slots"], fold[0], fold[-1])
        new, t, actual = banks(b, panel["slots"], fold[0], fold[-1])
        assert new == fold
        (sole,) = [
            p
            for p in a.source["surface_crown"]["chin_sole"]
            if p["side"] == panel["side"]
        ]
        used = sole["inside"]
        run = [sole["rim"][0], used[0], used[1], used[4]]
        first, last = (np.argmin(abs(t - s[old.index(i)])) for i in (run[0], run[-1]))
        split = new[first : last + 1]
        assert first < last and split == panel["split_normal"]
        for d, chain in ((a, run), (b, split)):
            for u, v in pairwise(chain):
                assert d.flags[tuple(sorted((u, v)))] == (False, True, 0.0, 0)
        # A smooth outer post is shared with the side wall. It moves with
        # the wall, so check its reprojected direction and all incident
        # corners instead of comparing it with the old stationary endpoint.
        joint = new[-1]
        assert joint in b.source["surface_crown"]["mentum"]["free"]
        skin = np.flatnonzero(np.isin(a.tags, [1, 2]))
        hit, bary = ribbon_sample(a.points, a.faces[skin], b.points[[joint]])
        donor = bary[0] @ a.light[skin[hit[0]], :, :3]
        donor /= np.linalg.norm(donor)
        ring = b.light[b.faces == joint, :3]
        assert np.linalg.norm(ring - donor, axis=1).max() < 0.00027
        errors = []
        for prior, current in zip(original, actual, strict=True):
            expected = np.column_stack([np.interp(t, s, x) for x in prior.T])
            expected[-1] = donor
            expected /= np.linalg.norm(expected, axis=1, keepdims=True)
            errors.append(float(np.linalg.norm(current - expected, axis=1).max()))
        assert max(errors) < 0.00027, errors
        result.append(
            {"sharp_edges": [len(run) - 1, len(split) - 1], "max_chord": errors}
        )
    return result


def speech_quality(d, support):
    cells = d.cells[np.isin(d.cells, support).any(1)]
    check = corner_check(d.points, d.moves[0], cells)
    assert not check["uncertified"]
    sine, ratio = [], []
    for weight in np.linspace(0, 1, 65):
        points = d.points[cells] + weight * d.moves[0, cells]
        e = np.roll(points, -1, 1) - points
        size = np.linalg.norm(e, axis=2)
        areas = np.cross(np.roll(e, 1, 1), e)
        center = areas.mean(1)
        center /= np.linalg.norm(center, axis=1, keepdims=True)
        signed = np.einsum("nij,nj->ni", areas, center)
        sine.append((signed / (size * np.roll(size, 1, 1))).min())
        ratio.append((size.max(1) / size.min(1)).max())
    assert min(sine) > 0.5 and max(ratio) < 4.5
    return {
        "samples": len(sine),
        "cells": len(cells),
        "certified_corners": check["count"],
        "sine_min": float(min(sine)),
        "edge_ratio_max": float(max(ratio)),
    }
