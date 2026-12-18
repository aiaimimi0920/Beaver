"""Install the two static, independently fitted side panels after the moving skin."""


def weave_temples(
    bm, bands, insets, region, delta, layers, blink, network, links, descent, steps
):
    import numpy as np

    domain, layout, project, pressure, harmonic, fit, split, install = steps
    bm.verts.index_update()
    bm.faces.index_update()
    vertices = list(bm.verts)
    hard = set(bands["hard"])
    cells = bands["cells"]
    skin = [f for f in bm.faces if f[region] in (1, 2)]
    front = np.array([[v.index for v in f.verts] for f in skin if f[region] == 1])
    points = np.array([v.co[:] for v in vertices]) * 1000
    sides = [domain(front, hard, p) for p in insets if "orbit" in p]
    sides.sort(key=lambda pair: points[pair[0][0], 0])
    plans = []

    def static(pos, move):
        # The jaw field has an exponentially small tail even at the hairline.
        # Compare the actual float32 Basis and MouthOpen values, not the
        # analytic displacement against an arbitrary length threshold.
        p = np.asarray(pos, dtype=np.float32)
        return np.array_equal(p + np.asarray(move, dtype=np.float32), p)

    def fit_side(side, rim, spine):
        ids = np.r_[rim, spine]
        source = front[np.isin(front, ids).all(1)]
        if (
            len(source) != 52
            or np.any(points[ids, 0] * side <= 0)
            or np.isin(cells, spine).any()
        ):
            raise ValueError("Temporal fan overlaps another chart")
        if any(
            abs(blink(points[i])) > 1e-7
            or not static(vertices[i].co, vertices[i][delta])
            for i in ids
        ):
            raise ValueError("Temporal fan overlaps an expression")
        added = np.arange(len(vertices), len(vertices) + 54)
        inside = np.r_[spine, added]
        grid = layout(rim, spine, added)
        border, weights = harmonic(grid, inside, dimensions=(60, 42))
        # Start on the old surface, not on the chord of the rounded cranium.
        sample, w = project(points, source, weights @ points[border])
        x = np.vstack(
            (np.array([v.co[:] for v in vertices]) * 1000, np.zeros((len(added), 3)))
        )
        x[inside] = np.einsum("ij,ijk->ik", w, points[sample])

        def triangles():
            alt = split([x], grid)
            oriented = grid.copy()
            oriented[alt] = np.roll(oriented[alt], -1, axis=1)
            tri = oriented[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
            return tri if side > 0 else tri[:, ::-1]

        surrounding = np.array(
            [[v.index for v in f.verts] for f in bm.faces if f[region] in (1, 2)]
        )
        near = surrounding[
            np.isin(surrounding, rim).any(1) & ~np.isin(surrounding, ids).all(1)
        ]
        paths, _ = network(cells + grid.tolist(), hard)
        shift, cost, count = fit(
            x,
            np.zeros_like(x),
            np.vstack((near, triangles())),
            grid,
            np.array(paths),
            inside,
            hard,
            links,
            descent,
            None,
            None,
            pressure,
        )
        x[inside] += shift
        if any(abs(blink(p)) > 1e-7 for p in x[inside]):
            raise ValueError("Temporal fit entered blink envelope")

        def transfer(uv, old):
            # Reproject *after* fitting; none of the six recycled vertex
            # slots is a UV anchor. Preserve all corners on the fixed rim.
            sample, w = project(points, old, x[inside])
            maps = np.array([[uv[i] for i in tri] for tri in sample])
            moves = np.array([[vertices[i][delta][:] for i in tri] for tri in sample])
            motion = np.einsum("nk,nkj->nj", w, moves)
            motion[: len(spine)] = [vertices[i][delta][:] for i in spine]
            if not static(x[inside] / 1000, motion):
                raise ValueError("Temporal fit entered mouth envelope")
            return (
                x[inside] / 1000,
                motion,
                np.einsum("nk,nklj->nlj", w, maps),
            )

        original = install(
            bm,
            vertices,
            region,
            delta,
            layers,
            source,
            triangles(),
            inside,
            rim,
            transfer,
        )
        cells.extend(grid.tolist())
        plans.append(
            {
                "side": side,
                "inside": inside.tolist(),
                "rim": rim.tolist(),
                "cells": grid.tolist(),
                "source": original,
                "cost": cost,
                "steps": count,
            }
        )

    for side, (rim, spine) in zip((-1, 1), sides, strict=True):
        fit_side(side, rim, spine)
    if any(v.index != i for i, v in enumerate(vertices)):
        raise ValueError("Temple changed vertex order")
    bands["temples"] = plans
