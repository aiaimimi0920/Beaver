"""Transfer both preauricular disks after the temple and the speech chart are fixed."""


def preauricular_slots(kept, added, points, seed):
    """Assign old animation samples to nearby unique harmonic sites, not vertex IDs."""
    import numpy as np

    dist = np.linalg.norm(points[kept, None] - seed, axis=-1)
    slots = np.full(len(seed), -1)
    for _ in kept:
        i, j = np.unravel_index(dist.argmin(), dist.shape)
        if not dist[i, j] < 4.5:
            raise ValueError("No nearby ear-front sample")
        slots[j] = kept[i]
        dist[i, :] = dist[:, j] = np.inf
    slots[slots < 0] = added
    return slots


def weave_preauricular(
    bm, bands, panels, region, delta, layers, blink, network, links, descent, steps
):
    import numpy as np

    (
        patches,
        domain,
        layout,
        assign,
        pressure,
        harmonic,
        project,
        fit,
        split,
        install,
    ) = steps
    bm.verts.index_update()
    bm.faces.index_update()
    vertices = list(bm.verts)
    hard = set(bands["hard"])
    cells = bands["cells"]
    skin = [f for f in bm.faces if f[region] in (1, 2)]
    tris = [[v.index for v in f.verts] for f in skin]
    pieces, _ = patches(tris, cells)
    triangles = np.array(tris)
    points = np.array([v.co[:] for v in vertices]) * 1000
    motion = np.array([v[delta][:] for v in vertices]) * 1000
    seam = {v.index for f in bm.faces if f[region] in (47, 48) for v in f.verts}
    held = hard | seam | {i for r in bands["profile"] for i in r["arc"] + r["bridge"]}
    local, ends = layout()
    ordered, weights = harmonic(
        local, np.arange(35, 65), dimensions=(30, 35), tips=ends
    )
    old_paths = set(network(cells, hard)[0])
    removed = set()
    plans = []

    def fit_side(temple):
        side = temple["side"]
        (ear,) = [p["rim"] for p in panels if side * points[p["rim"][0], 0] > 0]
        indices, retired, rim, kept = domain(
            tris, cells, pieces, ear, temple["rim"], seam
        )
        if held.intersection(kept) or any(k in removed for k, _ in retired):
            raise ValueError("Protected ear-front sample")
        removed.update(k for k, _ in retired)
        body = [q for k, q in enumerate(cells) if k not in removed]
        if np.isin(body, kept).any() or set(network(body, hard)[0]) != old_paths:
            raise ValueError("Ear-front replacement interrupted an existing path")
        source = triangles[indices]
        active = np.ones(len(triangles), dtype=bool)
        active[indices] = False
        near = triangles[active & np.isin(triangles, rim).any(1)]
        samples, w = project(points, source, weights @ points[rim[ordered]])
        seed = np.einsum("ij,ijk->ik", w, points[samples])
        added = np.arange(len(vertices), len(vertices) + 16)
        inside = np.r_[kept, added]
        ids = np.r_[rim, assign(kept, added, points, seed)]
        grid, tips = ids[local], ids[ends]
        paths = np.array(network(body + grid.tolist(), hard)[0])
        start = np.zeros((added[-1] + 1, 3))
        move = np.zeros_like(start)
        start[: len(points)] = points
        move[: len(points)] = motion
        start[ids[35:]] = seed
        extra = np.isin(ids[35:], added)
        move[added] = np.einsum("ij,ijk->ik", w[extra], motion[samples[extra]])

        def triangles_at(x):
            alt = split([x, x + move], grid)
            oriented = grid.copy()
            oriented[alt] = np.roll(oriented[alt], -1, 1)
            tri = oriented[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
            return np.vstack((tri, tips))[:, ::side]

        x = start.copy()
        # Reselect diagonals after the first pass. Keep the same seed and
        # displacement budget; a second fit must not accumulate drift.
        passes = []
        for _ in range(2):
            shift, cost, count = fit(
                start,
                move,
                np.vstack((near, triangles_at(x))),
                grid,
                paths,
                inside,
                hard,
                links,
                descent,
                None,
                None,
                pressure,
            )
            x[inside] = start[inside] + shift
            passes.append({"cost": cost, "steps": count})
        if any(abs(blink(pt)) > 1e-7 for pt in np.vstack((points[kept], x[inside]))):
            raise ValueError("Ear-front fit entered blink envelope")

        def transfer(uv, old):
            samples, w = project(points, old, x[inside])
            maps = np.array([[uv[i] for i in tri] for tri in samples])
            keys = np.einsum("ij,ijk->ik", w, motion[samples])
            keys[: len(kept)] = motion[kept]
            return x[inside] / 1000, keys / 1000, np.einsum("nk,nklj->nlj", w, maps)

        original = install(
            bm,
            vertices,
            region,
            delta,
            layers,
            source,
            triangles_at(x),
            inside,
            rim,
            transfer,
        )
        plans.append(
            {
                "side": side,
                "rim": rim.tolist(),
                "inside": inside.tolist(),
                "removed": retired,
                "source": original,
                "cells": grid.tolist(),
                "tips": tips[:, ::side].tolist(),
                "passes": passes,
            }
        )

    for temple in bands["temples"]:
        fit_side(temple)
    if any(v.index != i for i, v in enumerate(vertices)):
        raise ValueError("Ear-front fit changed vertex order")
    cells[:] = [q for k, q in enumerate(cells) if k not in removed]
    cells.extend(q for plan in plans for q in plan["cells"])
    bands["preauricular"] = plans
