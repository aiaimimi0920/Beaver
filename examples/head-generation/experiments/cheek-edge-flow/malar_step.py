"""Join the two three-edge malar steps to their temple rows before key creation."""


def malar_step_chart(plan, index, skin, hard, side):
    """Trace the disk around four inset controls and the next lower blink station."""
    from itertools import pairwise

    import numpy as np

    node = index[plan["nodes"]]
    blink = plan["orbit"]["blink"]
    halo = index[blink["halo"]["nodes"]]
    rail = index[blink["buffer"]["nodes"]]
    if (
        side not in (-1, 1)
        or node.shape != (27,)
        or len(halo) != 12
        or rail.shape != (8, 3)
        or halo[3] != node[3]
        or min(node.min(), halo.min(), rail.min()) < 0
    ):
        raise ValueError("Missing malar step controls")
    inside = np.r_[node[1:5], halo[4]]
    source = skin[np.isin(skin, inside).any(1)]
    lines = [(a, b) for row in source[:, ::-side] for a, b in pairwise([*row, row[0]])]
    boundary = set(lines) - {(b, a) for a, b in lines}
    follow = dict(boundary)
    if (
        len(lines) != 57
        or len(set(lines)) != len(lines)
        or len(follow) != len(boundary)
        or len(follow) != 11
        or set(follow) != set(follow.values())
        or node[0] not in follow
    ):
        raise ValueError("Broken malar step rim")
    rim = [node[0]]
    for _ in range(10):
        rim.append(follow[rim[-1]])
    rim = np.array(rim)
    if (
        len(np.unique(np.r_[rim, inside])) != 16
        or set(source.flat) != set(np.r_[rim, inside])
        or hard.intersection(source.flat) != set(rim[[0, 9, 10]])
        or not np.array_equal(rim[8:], node[[5, 22, 23]])
        or not np.array_equal(rim[4:7], [halo[5], rail[1, 2], rail[0, 2]])
    ):
        raise ValueError("Unexpected fold or blink rail at the malar step")

    # The donor triangles also fix the diagonal of each retained half-cell.
    # An equal boundary does not make an arbitrary diagonal safe to resample.
    a, b, c, d, e = inside
    root, foot, end, lower, down, low, eye, high, top, upper, crease = rim
    kept = [
        [foot, a, root],
        [high, top, d],
        [low, e, down],
        [eye, c, e],
        [eye, e, low],
        [eye, high, d],
        [eye, d, c],
        [c, b, end],
        [c, end, e],
        [b, a, foot],
        [b, foot, end],
        [e, end, lower],
        [e, lower, down],
    ]
    old = [
        [upper, crease, d],
        [d, top, upper],
        [d, crease, root],
        [root, a, d],
        [b, c, d],
        [a, b, d],
    ]
    if set(map(frozenset, source)) != set(map(frozenset, kept + old)):
        raise ValueError("Changed malar step diagonal")
    removed = [[root, a, d, crease], [crease, d, top, upper]]
    if not np.array_equal(index[plan["cells"][:2]], removed):
        raise ValueError("Missing malar step cells")
    return rim, inside, source, np.array(kept), np.array(removed)


def malar_step_layout(rim, inside, first):
    """Two supports in the old broad triangle carry the lower columns upward."""
    import numpy as np

    a, b, c, d, e = inside
    root, foot, low, eye, top, upper, crease = rim[[0, 1, 5, 6, 8, 9, 10]]
    m, n = first, first + 1
    grid = np.array(
        [
            [b, c, d, m],
            [m, d, top, upper],
            [a, b, m, n],
            [n, m, upper, crease],
            [n, crease, root, a],
        ]
    )
    # Shared-edge samples keep b exactly in place and the lower exit on
    # its original blink segment. Use the same weights for skin, maps and keys.
    hits = np.array(
        [
            [foot, a, root],
            [b, c, d],
            [eye, d, c],
            [d, crease, root],
            [eye, e, low],
            [d, crease, root],
            [d, crease, root],
        ]
    )
    weights = np.array(
        [
            [0, 0.758, 0.242],
            [1, 0, 0],
            [0.155, 0.036, 0.809],
            [0.925, 0.010, 0.065],
            [0, 0.939, 0.061],
            [0.570, 0.354, 0.076],
            [0.293, 0.477, 0.230],
        ]
    )
    return grid, np.r_[inside, m, n], hits, weights


def malar_step_motion(vertices, offsets, hits, weights, inside, calibration):
    """Sample actual float32 key displacements, not just the additive offsets."""
    import numpy as np
    from semantic_eye_runtime import closure_delta

    def lift(xyz):
        return closure_delta(float(xyz[0]), float(xyz[2]) + 0.021, "skin", calibration)

    def displacement(i):
        base = np.array(vertices[i].co[:])
        delta = np.array(offsets.get(i, (0.0, 0.0, 0.0)), dtype=float)
        delta[2] += lift(base)
        return (base + delta).astype(np.float32) - base

    xyz = np.array([[vertices[i].co[:] for i in row] for row in hits])
    pos = np.einsum("ij,ijk->ik", weights, xyz).astype(np.float32)
    motion = np.array([[displacement(i) for i in row] for row in hits])
    sampled = np.einsum("ij,ijk->ik", weights, motion)
    if set(offsets).intersection(inside) != set(inside[[2, 4]]):
        raise ValueError("Malar step left the blink halo")
    for j, i in enumerate(inside):
        value = sampled[j].copy()
        value[2] -= lift(pos[j])
        if i in offsets:
            if np.linalg.norm(sampled[j] - displacement(i)) > 0.000015:
                raise ValueError("Excessive malar key transfer")
            offsets[i] = value
        elif value.any():
            raise ValueError("Static malar step entered the blink envelope")
    return pos


def weave_malar_step(
    data, bands, crown, corners, offsets, calibration, faceuv, network, steps
):
    """Replace two caps and two cells per side, leaving the other disks in place."""
    import numpy as np

    transfer, *tools = steps
    index = np.full(crown["source_vertices"], -1)
    live = np.delete(np.arange(len(index)), crown["retired"])
    index[live] = np.arange(len(live))
    cells, hard = crown["cells"], set(crown["hard"])
    old, _ = network(cells, hard)

    def panels(skin, vertices, delta, write):
        reports = []
        plans = [row for row in bands["insets"] if "orbit" in row]
        for side in (-1, 1):
            (plan,) = [
                p for p in plans if vertices[index[p["nodes"][0]]].co.x * side > 0
            ]
            rim, source_ids, source, kept, removed = malar_step_chart(
                plan, index, skin, hard, side
            )
            grid, inside, hits, weights = malar_step_layout(
                rim, source_ids, len(vertices)
            )
            pos = malar_step_motion(
                vertices, offsets, hits, weights, inside, calibration
            )
            triangles = grid[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
            target = np.vstack((kept, triangles))[:, ::-side]
            xyz = np.array([vertices[i].co[:] for i in source_ids])
            if (
                not (pos[:, 0] * side > 0).all()
                or np.linalg.norm(xyz - pos[:5], axis=1).max() > 0.00125
            ):
                raise ValueError("Unstable malar step fit")
            write(source, target, inside, rim, hits, weights, pos)
            slot = cells.index(removed[0].tolist())
            if cells[slot : slot + 2] != removed.tolist():
                raise ValueError("Noncontiguous malar inset")
            cells[slot : slot + 2] = grid.tolist()
            reports.append(
                {
                    "side": side,
                    "rim": rim.tolist(),
                    "inside": inside.tolist(),
                    "cells": grid.tolist(),
                    "removed": removed.tolist(),
                    "source": source.tolist(),
                }
            )
        return reports

    result, shading, reports = transfer(data, corners, faceuv, tools, panels)
    paths, coupled = network(cells, hard)
    if (
        len(paths) != len(old) + 20
        or not set(old).issubset(paths)
        or len(coupled) != crown["coupled"] + 22
    ):
        raise ValueError("Incomplete through-rails at the malar step")
    crown.update(
        paths=len(paths),
        coupled=len(coupled),
        malar_step={"panels": reports, "shading": shading},
    )
    return result
