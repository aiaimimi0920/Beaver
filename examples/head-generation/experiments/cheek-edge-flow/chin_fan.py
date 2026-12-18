"""Bridge the central lip fan into both chin corners without touching the jaw rails."""


def chin_fan_chart(sleeve, skin, cells, hard):
    """Walk from a sleeve back to the center seam and up to the mouth buffer."""
    import numpy as np

    side = sleeve["side"]
    bottom = sleeve["rails"][0][2:]
    lower_band = sleeve["cells"][:7]
    row = [q[0] for q in lower_band] + [lower_band[-1][1]]
    outer, bend, joint, turn, step, cheek, wing, root = row
    rear, across, split = sleeve["cells"][-8:-5]
    flank, bridge = rear[1], across[1]
    if lower_band != [
        [i, j, l, k]
        for i, j, k, l in zip(row[:-1], row[1:], bottom[:7], bottom[1:8], strict=True)
    ] or [rear, across, split] != [
        [outer, flank, joint, bend],
        [flank, bridge, cheek, joint],
        [cheek, step, turn, joint],
    ]:
        raise ValueError("Missing chin fan anchors")

    def next_pair(i, j, prior):
        candidates = cells[(cells == i).any(1) & (cells == j).any(1)]
        if len(candidates) != 2 or (candidates == prior).sum() != 1:
            raise ValueError("Ambiguous chin fan edge")
        (q,) = candidates[~(candidates == prior).any(1)]
        k = q.tolist().index(i)
        stride = 1 if q[(k + 1) % 4] == j else -1
        if q[(k + stride) % 4] != j:
            raise ValueError("Unexpected chin fan diagonal")
        return q[(k - stride) % 4], q[(k + 2) % 4]

    def fourth(*three):
        (q,) = cells[np.isin(cells, three).sum(1) == 3]
        (k,) = set(q) - set(three)
        return k

    base = fourth(root, *bottom[-2:])
    meet, pivot = next_pair(root, base, bottom[-1])
    link, mid = next_pair(root, wing, bottom[-2])
    tip = fourth(root, link, meet)
    spare = fourth(pivot, meet, tip)
    second, first = next_pair(tip, spare, meet)
    center = fourth(pivot, spare, first)
    inner, lip = next_pair(link, mid, root)
    near, bank = next_pair(mid, lip, link)
    lower = fourth(mid, near, wing)
    upper, second_top = next_pair(first, second, spare)
    inner_top = fourth(second_top, second, inner)
    lip_top = fourth(inner_top, inner, lip)
    bank_top = fourth(lip_top, lip, bank)
    corner, last = next_pair(bank, near, mid)
    end = fourth(corner, bank, bank_top)
    arch = fourth(near, lower, last)
    valley = fourth(lower, arch, bridge)
    outer_lip = fourth(flank, valley, bridge)
    body = [
        root,
        link,
        tip,
        meet,
        first,
        second,
        inner,
        mid,
        lip,
        near,
        lower,
        upper,
        second_top,
        inner_top,
        wing,
        cheek,
        step,
        turn,
        joint,
        bend,
        outer,
        flank,
        bridge,
        spare,
    ]
    body += [bank, lip_top, bank_top, corner, last, end, arch, valley, outer_lip]
    inside = np.array(body)
    source = skin[np.isin(skin, inside).any(1)]
    edges = {(a, b) for q in source[:, ::side] for a, b in zip(q, np.roll(q, -1))}
    border = edges - {(b, a) for a, b in edges}
    around = dict(border)
    if (
        len(edges) != 3 * len(source)
        or len(source) != 92
        or len(around) != len(border)
        or len(around) != 28
        or set(around) != set(around.values())
        or base not in around
    ):
        raise ValueError("Open chin fan")
    rim = [base]
    for _ in range(len(around) - 1):
        rim.append(around[rim[-1]])
    if (
        len(set(rim)) != len(around)
        or around[rim[-1]] != base
        or rim[1:10] != bottom[::-1]
        or rim[-2:] != [center, pivot]
        or len(set(body)) != len(body)
        or set(rim).intersection(body)
        or set(source.flat) != set(rim).union(body)
        or hard.intersection(source.flat) != set(rim[-3:] + rim[:2])
    ):
        raise ValueError("Changed chin rim or center crease")

    old = np.array(
        [
            [base, root, meet, pivot],
            [root, link, tip, meet],
            [tip, spare, pivot, meet],
            [second, first, spare, tip],
            [center, pivot, spare, first],
            rear,
            across,
            split,
        ]
    )
    new = np.array(
        [
            [base, root, meet, pivot],
            [pivot, meet, first, center],
            [meet, tip, second, first],
            [root, link, tip, meet],
            [bend, outer, flank, spare],
            [joint, bend, spare, turn],
            [turn, spare, cheek, step],
            [cheek, spare, flank, bridge],
        ]
    )
    return inside, np.array(rim), source, old, new


def join_chin_fan(points, skin, bands, cells, offsets, network, paint, trace, controls):
    """Reuse the spare of each five-cell center fan in the three-cell outer fan."""
    import numpy as np

    hard = set(bands["hard"])
    paths, coupled = network(cells, hard)
    panels = []
    prepared = []
    for side in (-1, 1):
        (sleeve,) = [row for row in bands["sleeves"] if row["side"] == side]
        inside, rim, source, old, new = trace(sleeve, skin, cells, hard)
        keys = set(map(frozenset, old))
        cut = np.array([frozenset(q) in keys for q in cells])
        discard = np.zeros(len(source), bool)
        for q in old:
            mask = np.isin(source, q).all(1)
            if mask.sum() != 2 or discard[mask].any():
                raise ValueError("Chin fan lost a source half-cell")
            discard |= mask
        if (
            cut.sum() != 8
            or set(map(frozenset, cells[cut])) != keys
            or set(offsets).intersection(source.flat)
            or not (points[inside, 0] * side > 0).all()
        ):
            raise ValueError("Chin fan reached a foreign feature")
        cells = np.vstack((cells[~cut], new))
        # The first two cells meet the split on the centerline. Keep both
        # halves on the same anatomical diagonal, not the same index order.
        corners = new.copy()
        corners[:2] = np.roll(corners[:2], -1, 1)
        target = np.vstack(
            (source[~discard], corners[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)[:, ::side])
        )
        samples = controls(points, source, inside, rim, side)
        prepared.append((source, target, inside, rim, *samples))
        panels.append({"side": side, "inside": inside, "rim": rim, "cells": new})

    final, pairs = network(cells, hard)
    seam = panels[0]["rim"][-1]
    if (
        len(final) != len(paths) + 12
        or len(pairs) != len(coupled) + 8
        or seam != panels[1]["rim"][-1]
        or np.sum(cells == seam) != 4
        or len(set(prepared[0][0].flat) & set(prepared[1][0].flat)) != 5
    ):
        raise ValueError("Broken chin fan crossings")
    for args in prepared:
        paint(*args)
    return cells, panels
