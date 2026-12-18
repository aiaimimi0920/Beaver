"""Trace independent lower-orbit banks and fit the linear blink and rest mesh together."""


def orbital_chart(buffer, follow, hard, locked, step, prior):
    """Recover the same crossing as the blink-only pass, plus two fixed arc exits."""
    import numpy as np

    if buffer.shape != (8, 3) or buffer.min() < 0:
        raise ValueError("Missing lower-orbit buffer")
    rows = buffer[:2].tolist()
    for _ in range(23):
        rows.append([follow(a, b) for a, b in zip(*rows[-2:], strict=True)])
    lines = np.array(rows)
    columns = []
    for a, b, c in rows[:23]:
        if follow(a, b) != c:
            raise ValueError("Broken orbital crossing")
        rim = follow(b, a)
        columns.append([follow(a, rim), rim, a, b, c, follow(b, c)])
    posts = np.array(columns)
    moving = np.r_[lines[:9], lines[11:23]]
    live = np.r_[lines[:23, 0], lines[:17, 1], lines[2:8, 2]]
    if (
        not np.array_equal(lines[:8], buffer)
        or np.unique(lines).size != lines.size
        or np.unique(posts).size != posts.size
        or not np.array_equal(np.sort(prior), np.sort(live))
        or hard.intersection(posts.flat) != set(posts[:, 0])
        or np.isin(moving, locked).any()
        or np.isin(moving, step).any()
    ):
        raise ValueError("Invalid orbital ports or overlap with protected skin")
    # Keep the middle pair fixed. The medial windows include two extra
    # stations beyond the last blink handle, so the end cannot fall off.
    return (
        (lines[:9], lines[2:6, :2], posts[:9], lines[:9].T),
        (lines[11:23], lines[16:22], posts[11:], lines[11:].T),
    )


def balance_eye_banks(points, motion, skin, cells, paths, banks, prior, tools):
    """Both eyes use one correction, never a reflected absolute position."""
    import numpy as np

    stencil, links, profile, terms, windows, solve, descent, directions = tools

    def fit(grid, core, posts, arcs, *, outer):
        ids = grid.ravel()
        # Include exchanges of the limiting column joint and of the worst
        # pitch near 68% closure. No intermediate key is exported.
        weights = (
            (0, 0.17, 0.25, 0.31, 0.4, 0.5, 0.6, 0.70, 0.8, 0.9, 1.0)
            if outer
            else (
                0,
                0.082,
                0.147,
                0.185,
                0.235,
                0.31,
                0.43,
                0.54,
                0.681,
                0.687,
                0.79,
                0.87,
                0.94,
                1.0,
            )
        )
        gauge = np.isin(ids, core) if outer else True
        groups, domains, sample = stencil(
            points,
            motion,
            skin,
            cells,
            paths,
            ids,
            links,
            lambda *a, **kw: profile(*a, gauge=gauge, **kw),
            weights,
        )
        t, measure, support, norm = sample
        old = measure(np.zeros((2, len(ids), 3)))
        bounds, zones, center, favor = terms(
            groups, core, prior, grid, posts, old, t, outer
        )
        moving = norm(motion[ids]) > 0.001
        limit = np.where(np.isin(ids, core), 1.12, 0.66)
        scale = np.where(np.isin(ids, grid[:, 0]), 0.43, 0.23)
        h = np.array([0.0, 0.5, 1.0])[:, None, None]
        seq, arc = windows(points, motion, h, ids, (arcs,))
        initial = arc(np.zeros((len(h), len(ids), 3)))
        lookup = np.full(len(points), -1)
        lookup[ids] = domains[-1]
        peak = old[6][:, center].max(1)[:, None, None]

        def residual(x, polish):
            x = x.copy()
            x[1, ~moving] = 0
            out = [[] for _ in range(5)]
            values = measure(x)
            for j, k in enumerate(zones):
                v = values[j]
                for rank, (bound, cost) in enumerate(bounds[j]):
                    gain = 1 if polish else (0.18 if rank == 5 else 0.84)
                    out[k].append(((v - bound) * cost * gain).ravel())
                if j == 0:
                    if not outer:
                        out[k].append(((v - old[0] - 3.45) * 690).ravel())
                    out[k].append(
                        ((v - old[0] - 2.3) * (170 if polish else 36)).ravel()
                    )

            blink = t[1:, 0]
            out[1].append(
                (
                    (values[12] - old[12] + favor * blink) * (3450 if outer else 3600)
                ).ravel()
            )
            out[1].append(((values[13] - old[13] + 0.018 * blink) * 1050).ravel())
            if outer:
                # A near tie on the two fixed lid-side corners switches at
                # closure. Keep all four derivatives, not only today's winner.
                loss = values[14] - peak + 0.000040 * t[1:]
                out[1].append((np.where(center, loss, -100) * 12700000).ravel())
                for j in (5, 6, 7, 11, 13):
                    cap = old[j][:, center].max(1, keepdims=True)
                    slack, cost = (0.013, 41800) if j == 13 else (0.008, 18500)
                    loss = values[j] - cap + slack * blink
                    out[1].append((np.where(center, loss, -100) * cost).ravel())

            delta = x[0] + t * x[1]
            weight = 1200 if outer else 215
            out[4] = [
                ((norm(delta) - limit * (0.73 if outer else 1)) * weight).ravel(),
                (norm(x[1]) - scale) * (1660 if outer else 1260),
                (
                    (abs((support * delta).sum(-1)) - 0.016) * (7570 if outer else 6500)
                ).ravel(),
                (norm(delta) * 12.0).ravel(),
                norm(x[1]) * 57.0,
                -(motion[ids, 2] + x[1, :, 2] - 0.007) * 820,
            ]
            turn = (arc(x[0] + h * x[1]) - initial + 5.2) * (59 if outer else 63)
            return [np.concatenate(r) for r in out] + [turn.ravel()]

        x = solve(
            residual,
            domains[-1],
            (*domains, lookup[seq]),
            descent,
            directions,
            17 if outer else 16,
            moving=moving,
        )
        x[1, ~moving] = 0
        if not np.isfinite(x).all() or any(
            (new.max(1) > was.max(1) + 1e-7).any()
            for new, was in zip(measure(x)[:5], old[:5], strict=True)
        ):
            raise ValueError("Unstable orbit redistribution")
        return x

    lateral, medial = banks
    return np.concatenate(
        (fit(*lateral, outer=True), fit(*medial, outer=False)), axis=1
    )
