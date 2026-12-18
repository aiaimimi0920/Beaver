"""Replace only the two skin sectors between the oral seal and the lower cheek."""


def fit_mouth_sector(
    poses,
    skin,
    cells,
    hard,
    inside,
    grid,
    network,
    links,
    descent,
    fit,
    diagonals,
    pressure,
):
    """Refine the diagonal choice once, then solve from the same material samples."""
    import numpy as np

    paths, _ = network(cells + grid.tolist(), hard)
    quads = np.vstack((cells, grid))
    final = poses
    passes = []
    for steps in (510, None):
        flip = diagonals(final, grid)
        layout = grid.copy()
        layout[flip] = np.roll(layout[flip], -1, axis=1)
        tris = layout[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        faces = np.vstack((skin, tris))

        def solve(fn, shape, count, steps=steps):
            return descent(fn, shape, count if steps is None else steps)

        offset, cost, count = fit(
            poses[0],
            poses[1] - poses[0],
            faces,
            quads,
            np.asarray(paths),
            inside,
            hard,
            links,
            solve,
            None,
            None,
            pressure,
            paired=True,
        )
        final = poses.copy()
        final[:, inside] += offset
        passes.append({"steps": count, "cost": cost})
    return final[:, inside], flip, passes


def oral_samples(original, uv, source, dst, side, project, errors):
    """Verify both poses, transferring all UV channels in the rest pose only."""
    import numpy as np

    for frame, (face, points) in enumerate(zip(original, dst, strict=True)):
        tri, weight, dist = project(face, source, points, side)
        nearest = np.einsum("nk,nkj->nj", weight, face[tri])
        residual = np.linalg.norm(nearest - points, axis=1)
        if dist.max() > 0.001 or residual.max() > 0.25:
            raise ValueError("Oral sample left the guide surface")
        errors.append(float(residual.max()))
        if frame == 0:
            corners = np.array([[uv[i] for i in t] for t in tri])
            maps = np.einsum("ij,ijkl->ikl", weight, corners)
    return dst[0] / 1000, (dst[1] - dst[0]) / 1000, maps


def weave_mouth(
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
    rows,
    layout,
    seed,
    project,
    diagonals,
    pressure,
):
    import numpy as np

    bm.faces.index_update()
    hard = set(bands["hard"])
    cells = bands["cells"]
    guides = bands["commissures"]
    if [g["side"] for g in guides] != [-1, 1]:
        raise ValueError("Unexpected commissure order")
    base = np.array([v.co[:] for v in vertices]) * 1000
    key = np.array([v[delta][:] for v in vertices]) * 1000
    original = np.stack((base, base + key))
    if (
        np.max(
            np.linalg.norm(
                original[:, rows[0]] * [-1, 1, 1] - original[:, rows[1]], axis=-1
            )
        )
        >= 0.05
    ):
        raise ValueError("Asymmetric oral guides")
    skin = np.array(
        [[v.index for v in f.verts] for f in bm.faces if f[region] in (1, 2)]
    )
    records = []
    retired = set()
    for guide, chart in zip(guides, rows, strict=True):
        side = guide["side"]
        added = np.arange(len(vertices), len(vertices) + 7)
        rings, grid, inside, rim = layout(chart, guide["nodes"][6:], added)
        footprint = set(chart.flat) | set(guide["nodes"][6:])
        removed = [(i, q) for i, q in enumerate(cells) if footprint.issuperset(q)]
        if (
            len(removed) != 69
            or any(i in retired for i, q in removed)
            or not set(inside[:50]) <= set(bands["free"])
            or not hard.isdisjoint(inside)
        ):
            raise ValueError("Unexpected mouth ribbon footprint")
        retired.update(i for i, _ in removed)
        before = np.array([q for _, q in removed])
        if side < 0:
            local = np.isin(skin, before).all(1)
            if local.sum() != 138:
                raise ValueError("Incomplete lip guide surface")
            poses = np.pad(original, ((0, 0), (0, 7), (0, 0)))
            for p, src in zip(poses, original, strict=True):
                p[inside] = seed(src, skin[local], chart, rings, side)
            other = [q for i, q in enumerate(cells) if i not in retired]
            solved, flip, passes = fit_mouth_sector(
                poses,
                skin[~local],
                other,
                hard,
                inside,
                grid,
                network,
                links,
                descent,
                fit,
                diagonals,
                pressure,
            )
        # New samples have no old identities. Match the opposite chart in
        # ring order; retain its own UVs and its exact lip and cheek perimeter.
        dst = solved * [-side, 1, 1]
        if any(abs(blink(p)) > 1.0e-7 for p in dst[0]):
            raise ValueError("Mouth ribbon entered the socket")
        actual = grid.copy()
        actual[flip] = np.roll(actual[flip], -1, axis=1)
        target = actual[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        errors = []

        def transfer(uv, source, dst=dst, side=side, errors=errors):
            return oral_samples(original, uv, source, dst, side, project, errors)

        source = install(
            bm, vertices, region, delta, layers, before, target, inside, rim, transfer
        )
        records.append(
            {
                "side": side,
                "inside": inside.tolist(),
                "rim": rim.tolist(),
                "removed": removed,
                "cells": grid.tolist(),
                "source": source,
                "surface_error_mm": errors,
                "passes": passes,
            }
        )
    cells[:] = [q for i, q in enumerate(cells) if i not in retired]
    cells.extend(q for row in records for q in row["cells"])
    bands["mouth_ribbons"] = records
