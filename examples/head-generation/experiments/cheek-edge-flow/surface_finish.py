"""Balance speech charts in the final cage, before UV2, normals and shape keys."""


def finish_stencil(
    points, motion, skin, cells, paths, free, links, profile, weights=(0, 0.5, 1)
):
    """Assemble all terms affected by the solve, including folds just outside it."""
    import numpy as np

    def touched(rows):
        return rows[np.isin(rows, free).reshape(len(rows), -1).any(1)]

    faces = touched(skin)
    near = skin[np.isin(skin, np.unique(faces)).any(1)]
    pairs = touched(near[links(near, set()).T])
    groups = touched(paths), touched(cells), faces, pairs
    live = np.unique(np.concatenate([g.ravel() for g in groups]))
    domains = tuple(np.searchsorted(live, g) for g in (*groups, free))
    local = domains[-1]
    sample = profile(
        points[live],
        motion[live],
        local,
        *domains[:4],
        domains[2],
        weights,
        extended=True,
    )
    return groups, domains, sample


def finish_surface(
    bm, bands, points, motion, skin, paths, region, delta, layers, blink, tools, stages
):
    """Mirror corrections, not positions. Carry the authored UVs on the old surface."""
    import numpy as np

    (
        routes,
        stencil,
        links,
        descent,
        profile,
        solver,
        directions,
        guard,
        maps,
        project,
        position,
        write,
    ) = tools
    cells, paths = np.asarray(bands["cells"]), np.asarray(paths)
    follow = routes(paths)
    vertices = list(bm.verts)
    protected = set(bands["hard"])
    for row in bands["jaw_spacing"]:
        protected.update(row["active"])

    def peak(a):
        return float(np.linalg.norm(a, axis=-1).max())

    for name, chart, fit, weights in stages:
        reports = []
        for side in (-1, 1):

            def panel(key, side=side):
                (record,) = [r for r in bands[key] if r["side"] == side]
                return record

            free, inside, grid, context = chart(panel, cells, follow)
            if (
                len(set(free)) != len(free)
                or protected.intersection(free)
                or not set(inside) <= set(free)
                or (side * points[free, 0] <= 0).any()
                or any(
                    vertices[i].is_boundary
                    or not vertices[i].is_manifold
                    or any(f[region] != 1 for f in vertices[i].link_faces)
                    for i in free
                )
            ):
                raise ValueError(f"Invalid or protected {name} support")
            if side < 0:
                left, left_key = points[free].copy(), motion[free].copy()
                groups, domains, sample = stencil(
                    points, motion, skin, cells, paths, free, links, profile, weights
                )
                field = points, motion, domains[-1]
                residual, steps, extra = fit(
                    free, inside, grid, context, groups, sample, field
                )
                move, key = solver(
                    residual, domains[-1], domains + extra, descent, directions, steps
                )
            mirror = np.array([-side, 1, 1])
            if (
                peak(points[free] - left * mirror) > 0.025
                or peak(motion[free] - left_key * mirror) > 0.005
            ):
                raise ValueError(f"Unmatched {name} ports")
            fitted, offsets, coords, speech = position(
                points, motion, free, mirror, move, key
            )
            sizes = [peak(x) for x in (move, key, move + key)]
            if (
                max(sizes) > 2
                or sizes[1] > 0.85
                or any(
                    abs(blink(x)) > 1e-7
                    for x in np.vstack((points[free], fitted[free]))
                )
            ):
                raise ValueError(f"Unstable {name} envelope")
            peaks = guard(
                (points, motion, cells, paths),
                (fitted, offsets, cells, paths),
                inside,
                free,
            )
            uv = maps(vertices, layers, points, skin, free, fitted[free], side, project)
            write(vertices, free, delta, layers, uv, points, motion, coords, speech)
            reports.append(
                {
                    "side": side,
                    "active": free.tolist(),
                    "inside": inside.tolist(),
                    "grid": grid.tolist(),
                    "rest_key_open_mm": sizes,
                    "core_and_support_peaks": peaks,
                }
            )
        bands[name] = reports
        for row in reports:
            protected.update(row["active"])
