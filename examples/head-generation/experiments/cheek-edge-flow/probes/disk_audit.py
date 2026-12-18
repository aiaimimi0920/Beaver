"""Undo two-sided disk changes on exported skin, without generator layout code."""

import sys
from collections import Counter
from itertools import pairwise
from pathlib import Path
from typing import NamedTuple

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from surface_bands import surface_network


class Disk(NamedTuple):
    name: str
    new: int
    old: int
    reused: int
    rim: int
    added: int = 7


CHIN = Disk("sleeves", 36, 29, 18, 24)
MOUTH = Disk("mouth_ribbons", 76, 69, 53, 34)
TRANSITION = Disk("lip_transitions", 26, 14, 6, 18, 12)
# This chart replaces previously *unpaired triangles*, not old quads.
TEMPLE = Disk("temples", 80, 52, 6, 42, 54)
EAR_FRONT = Disk("preauricular", 44, 3, 14, 35, 16)


def prior_grid(cells, plans, spec=CHIN):
    if not plans:
        return cells
    added = [q for p in plans for q in p["cells"]]
    assert [p["side"] for p in plans] == [-1, 1]
    assert len(added) == 2 * spec.new and cells[-len(added) :] == added
    out = cells[: -len(added)]
    if spec == TEMPLE:
        assert all(len(p["cells"]) == spec.new and not p.get("removed") for p in plans)
        return out
    removed = sorted(row for p in plans for row in p["removed"])
    assert len(removed) == len({k for k, _ in removed}) == 2 * spec.old
    for k, q in removed:
        assert 0 <= k <= len(out)
        out.insert(k, q)
    return out


def chin_grid(cells, bands):
    """Unwind in reverse construction order; the oral disks now overlap."""
    grid = prior_grid(cells, bands.get(EAR_FRONT.name), EAR_FRONT)
    grid = prior_grid(grid, bands.get(TEMPLE.name), TEMPLE)
    grid = prior_grid(grid, bands.get(TRANSITION.name), TRANSITION)
    return prior_grid(grid, bands.get(MOUTH.name), MOUTH)


def boundary(tris):
    edges = Counter((a, b) for tri in tris for a, b in pairwise([*tri, tri[0]]))
    assert max(edges.values()) == 1
    return {e for e in edges if e[::-1] not in edges}


def ear_front_mask(faces, plan):
    return oriented_disk_mask(faces, plan["rim"], plan["inside"], plan["side"])


def oriented_disk_mask(faces, rim, inside, side):
    """Flood from the oriented rim. Exterior half-cells can use only rim IDs."""
    assert side in (-1, 1)
    ring = list(rim)[::side]
    edges = set(pairwise([*ring, ring[0]]))
    assert len(edges) == len(set(ring)) == len(ring)
    candidates = np.flatnonzero(np.isin(faces, ring + list(inside)).all(1))
    targets = {}
    for i in candidates:
        tri = faces[i]
        for edge in pairwise([*tri, tri[0]]):
            assert edge not in targets
            targets[edge] = i
    todo = [targets[e] for e in edges]
    mask = np.zeros(len(faces), dtype=bool)
    while todo:
        i = todo.pop()
        if not mask[i]:
            mask[i] = True
            tri = faces[i]
            for edge in pairwise([*tri, tri[0]]):
                if edge not in edges:
                    todo.append(targets[edge[::-1]])
    assert boundary(faces[mask]) == edges
    assert set(faces[mask].flat) == set(ring).union(inside)
    return mask


def restore(info, faces, regions, topology, cells, spec):
    """Replace both disks with their old oriented triangles for downstream checks."""
    bands = info["surface_bands"]
    plans = bands.get(spec.name, [])
    if not plans:
        return faces, regions, topology, cells, set()
    prior = prior_grid(cells, plans, spec)
    hard = set(bands["hard"])
    old = set(surface_network(prior, hard)[0])
    new = set(surface_network(cells, hard)[0])
    disk = {v for p in plans for v in p["inside"] + p["rim"]}
    assert new - old and all(j in disk for _, j, _ in old ^ new)
    valence = Counter(np.ravel(cells))
    if spec == TEMPLE:
        assert old < new and len(new - old) == 224
    elif spec == EAR_FRONT:
        assert old < new and len(new - old) == 160
    else:
        checked = disk if spec == CHIN else disk - hard
        assert old - new and all(3 <= valence[i] <= 5 for i in checked)
    size = int(faces.max()) + 1
    assert [i for p in plans for i in p["inside"][spec.reused :]] == list(
        range(size - 2 * spec.added, size)
    )
    retired = set(info["surface_retired"])
    ids = [i for i in range(size + len(retired)) if i not in retired]
    restored = topology.copy()
    for p in plans:
        src = p["source"]
        source = [f[1:] for f in src]
        inside, rim = p["inside"], p["rim"]
        domain = set(inside + rim)
        assert not hard.intersection(inside)
        assert len(inside) == len(set(inside)) == spec.reused + spec.added
        assert len(domain) == len(inside) + spec.rim
        assert domain == set(np.ravel(p["cells"]))
        assert set(np.ravel(source)) == set(inside[: spec.reused] + rim)
        marked = (
            ear_front_mask(faces, p)
            if spec == EAR_FRONT
            else np.isin(faces, list(domain)).all(1)
        )
        assert marked[np.isin(faces, inside).any(1)].all()
        actual = faces[marked].tolist()
        assert len(actual) == 2 * spec.new + (5 if spec == EAR_FRONT else 0)
        assert all(f[0] == 1 for f in src) and (regions[marked] == 1).all()
        edges = boundary(source)
        assert edges == boundary(actual) and len(edges) == spec.rim
        assert {a for a, _ in edges} == set(rim)
        checks = [(actual, p["cells"])]
        if spec == EAR_FRONT:
            assert len(source) == 61 and len(p["removed"]) == spec.old
            assert Counter(valence[i] for i in inside) == {3: 4, 4: 26}
            assert sum(j in domain for _, j, _ in new - old) == 80
            assert len(p["tips"]) == len(set(map(tuple, p["tips"]))) == 5
            assert all(t in actual for t in p["tips"])
            assert all(not set(t) <= set(q) for t in p["tips"] for q in p["cells"])
            checks = [([t for t in actual if t not in p["tips"]], p["cells"])]
            for k, q in p["removed"]:
                assert prior[k] == q and sum(set(t) <= set(q) for t in source) == 2
        elif spec == TEMPLE:
            assert len(source) == spec.old and len(set(rim) & hard) == 20
            assert not np.isin(prior, inside).any()
            assert Counter(valence[i] for i in inside) == {3: 3, 4: 55, 5: 2}
            assert sum(j in domain for _, j, _ in new - old) == 112
            assert {frozenset(e) for e in edges} == {
                frozenset(e) for e in pairwise([*rim, rim[0]])
            }
        else:
            assert len(source) == 2 * spec.old
            checks.append((source, [q for _, q in p["removed"]]))
        for tris, quads in checks:
            assert len(tris) == 2 * len(quads)
            assert all(sum(set(t) <= set(q) for t in tris) == 2 for q in quads)
        if spec == MOUTH:
            assert set(rim) & hard == set(rim[:12])
            assert Counter(valence[i] for i in inside) == {3: 4, 4: 54, 5: 2}
            for stations, count in ((old, 116), (new, 128)):
                assert sum(not set(t).isdisjoint(inside) for t in stations) == count
        if spec == TRANSITION:
            assert hard.isdisjoint(domain)
            assert Counter(valence[i] for i in inside) == {3: 2, 4: 16}
            for stations, count in ((old, 25), (new, 43)):
                assert sum(not set(t).isdisjoint(inside) for t in stations) == count
        for t in actual:
            restored.remove((1, *(ids[i] for i in t)))
        for t in source:
            restored.add((1, *(ids[i] for i in t)))
        faces = np.vstack((faces[~marked], source))
        regions = np.r_[regions[~marked], np.ones(len(source), dtype=regions.dtype)]
    assert len(restored) == len(faces) and faces.max() == size - 2 * spec.added - 1
    recycled = {i for p in plans for i in p["inside"][: spec.reused]}
    assert len(recycled) == 2 * spec.reused
    return faces, regions, restored, prior, recycled


def restore_disks(info, data, topology, cells):
    # No old path traversed the unpaired fans. Keep those six slots in
    # speech comparisons and do not subtract them from common stations.
    f, r, ts, grid, _ = restore(info, *data[2:4], topology, cells, EAR_FRONT)
    f, r, ts, grid, _ = restore(info, f, r, ts, grid, TEMPLE)
    # The six retained sites are still the same material samples. Unlike
    # storage repurposed by the two previous disks they must stay comparable.
    f, r, ts, grid, _ = restore(info, f, r, ts, grid, TRANSITION)
    f, r, ts, grid, mouth = restore(info, f, r, ts, grid, MOUTH)
    f, r, ts, grid, chin = restore(info, f, r, ts, grid, CHIN)
    assert chin.isdisjoint(mouth)
    return f, r, ts, grid, chin | mouth
