"""Fit the short return under the lip without changing the existing speech key."""


def fit_transition(
    points,
    motion,
    skin,
    cells,
    hard,
    frame,
    grid,
    core,
    network,
    links,
    descent,
    fit,
    diagonals,
    seed,
    coupled,
    pressure,
    quality,
):
    from functools import partial

    import numpy as np

    base, key = seed(points, motion, frame)
    poses = np.stack((base, base + key))
    flip = diagonals(poses, grid)
    layout = grid.copy()
    layout[flip] = np.roll(layout[flip], -1, axis=1)
    target = layout[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
    # Match the source winding before evaluating normal jumps at the rim.
    local = np.isin(skin, frame).all(1)
    source = skin[local]
    if len(source) != 28:
        raise ValueError("Incomplete lip transition surface")
    (edge,) = [t for t in source if set(frame[0, :2]) <= set(t)]
    if np.roll(edge, -1)[edge == frame[0, 0]].item() != frame[0, 1]:
        target = target[:, ::-1]
    added = core[1::2].ravel()
    active = np.r_[added, core[2]]
    paths, _ = network(cells + grid.tolist(), hard)
    shift, cost, count = fit(
        base,
        key,
        np.vstack((skin[~local], target)),
        np.vstack((cells, grid)),
        np.array(paths),
        active,
        hard,
        links,
        partial(coupled, descent, len(added)),
        None,
        None,
        pressure,
        core,
        quality,
        paired=True,
    )
    poses[:, active] += shift
    return poses[:, added], poses[0, core[2]] - points[core[2]], flip, cost, count


def weave_transition(
    bm,
    vertices,
    bands,
    region,
    delta,
    layers,
    blink,
    network,
    links,
    descent,
    install,
    fit,
    snapshot,
    steps,
):
    import numpy as np

    trace, layout_for, transfer_uv, project, *fit_steps = steps
    points, motion, skin, _, _ = snapshot()
    original = np.stack((points, points + motion))
    cells, hard = bands["cells"], set(bands["hard"])
    mouths = bands["mouth_ribbons"]
    frames = [
        trace(cells, hard, mouth, chin)
        for mouth, chin in zip(mouths, bands["sleeves"], strict=True)
    ]
    mirror = [-1, 1, 1]
    if (
        [m["side"] for m in mouths] != [-1, 1]
        or len(set(np.ravel(frames))) != 48
        or np.linalg.norm(
            original[:, frames[0]] * mirror - original[:, frames[1]], axis=-1
        ).max()
        >= 0.05
    ):
        raise ValueError("Asymmetric lip transitions")
    retired, records = set(), []
    for mouth, frame in zip(mouths, frames, strict=True):
        side = mouth["side"]
        added = np.arange(len(vertices), len(vertices) + 12)
        core, grid, inside, rim = layout_for(frame, added)
        domain = set(frame.flat)
        removed = [(i, q) for i, q in enumerate(cells) if domain.issuperset(q)]
        if len(removed) != 14 or not domain <= set(bands["free"]) | set(
            mouth["inside"]
        ):
            raise ValueError("Unexpected lip transition footprint")
        retired.update(i for i, _ in removed)
        if side < 0:
            other = [q for i, q in enumerate(cells) if i not in retired]
            solved, shift, flip, cost, count = fit_transition(
                points,
                motion,
                skin,
                other,
                hard,
                frame,
                grid,
                core,
                network,
                links,
                descent,
                fit,
                *fit_steps,
            )
        # Mirror only the correction. Preserve each wing's own rest samples,
        # old speech vectors and texels rather than copying the opposite face.
        scale = [-side, 1, 1]
        old = core[2]
        dst = np.concatenate((original[:, old] + shift * scale, solved * scale), axis=1)
        if any(abs(blink(p)) > 1e-7 for p in dst[0]):
            raise ValueError("Lip transition entered the socket")
        layout = grid.copy()
        layout[flip] = np.roll(layout[flip], -1, axis=1)
        target = layout[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        errors = []

        def transfer(uv, source, dst=dst, side=side, old=old, errors=errors):
            pos, vectors, maps = transfer_uv(
                original, uv, source, dst, side, project, errors
            )
            vectors[: len(old)] = motion[old] / 1000
            return pos, vectors, maps

        before = np.array([q for _, q in removed])
        source = install(
            bm, vertices, region, delta, layers, before, target, inside, rim, transfer
        )
        records.append(
            {
                "side": side,
                "inside": inside.tolist(),
                "rim": rim.tolist(),
                "frame": frame.tolist(),
                "core": core.tolist(),
                "removed": removed,
                "cells": grid.tolist(),
                "source": source,
                "surface_error_mm": errors,
                "steps": count,
                "cost": cost,
            }
        )
    if any(v.index != i for i, v in enumerate(vertices)):
        raise ValueError("Lip transition changed vertex order")
    cells[:] = [q for i, q in enumerate(cells) if i not in retired]
    cells.extend(q for row in records for q in row["cells"])
    bands["lip_transitions"] = records
