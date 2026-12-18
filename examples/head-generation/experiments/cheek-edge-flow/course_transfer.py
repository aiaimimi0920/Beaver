"""Install the paired cheek crossing before split normals and expression keys."""


def course_guard(before, after, inside, free):
    """Check both sides on rounded mesh positions, including between the fitted keys."""
    import numpy as np

    def scan(data, ids):
        points, motion, cells, paths = data
        keep = paths[np.isin(paths, ids).any(1)]
        grid = cells[np.isin(cells, ids).any(1)]
        t = np.linspace(0, 1, 17)[:, None, None, None]
        u, v = np.moveaxis(np.diff(points[keep] + t * motion[keep], axis=2), 2, 0)

        def norm(x):
            return np.linalg.norm(x, axis=-1)

        turn = np.degrees(np.arctan2(norm(np.cross(u, v)), (u * v).sum(-1)))
        pitch = abs(np.log(norm(u) / norm(v)))
        q = points[grid] + t * motion[grid]
        e = np.roll(q, -1, 2) - q
        length = norm(e)
        normal = np.cross(np.roll(e, 1, 2), e)
        axis = normal.sum(2, keepdims=True)
        sine = (normal * axis).sum(-1) / (norm(axis) * length * np.roll(length, 1, 2))
        return np.stack(
            [
                turn.max(1),
                np.exp(pitch.max(1)),
                (length.max(2) / length.min(2)).max(1),
                -sine.min((1, 2)),
            ],
            1,
        )

    report = []
    for ids in (inside, free):
        old, new = (scan(mesh, ids) for mesh in (before, after))
        if (
            not np.isfinite(new).all()
            or (new[:, 0] >= old[:, 0]).any()
            or (new.max(0) >= old.max(0)).any()
            or new[:, 3].max() >= 0
        ):
            raise ValueError("Unstable cheek crossing")
        report.append([v.max(0).tolist() for v in (old, new)])
    return report


def course_uv(vertices, layers, points, skin, active, coords, side, project):
    """Sample each cheek on its old material surface rather than stretching its UVs."""
    import numpy as np

    source = skin[np.isin(skin, active).any(1)]
    tri, weights, distance = project(points, source, coords, side)
    if distance.max() > 0.0001:
        raise ValueError("Cheek transfer outside mouth chart")
    uv = {}
    for i in np.unique(source):
        for loop in vertices[i].link_loops:
            if not any(v.index in active for v in loop.face.verts):
                continue
            values = np.asarray([loop[layer].uv[:] for layer in layers])
            if not np.array_equal(uv.setdefault(i, values), values):
                raise ValueError("Cheek support crosses a UV split")
    samples = np.array([[uv[i] for i in row] for row in tri])
    return np.einsum("ni,nijk->njk", weights, samples)


def course_coordinates(points, motion, free, mirror, move, key):
    """Measure the actual float32 rest position and the rounded absolute shape key."""
    import numpy as np

    coords = ((points[free] + move * mirror) / 1000).astype(np.float32)
    speech = ((motion[free] + key * mirror) / 1000).astype(np.float32)
    fitted, offsets = points.copy(), motion.copy()
    fitted[free] = coords.astype(float) * 1000
    offsets[free] = ((coords + speech) - coords).astype(float) * 1000
    return fitted, offsets, coords, speech


def course_write(vertices, free, delta, layers, uv, points, motion, coords, speech):
    """Update the BMesh and the millimetre arrays seen by the next chart."""
    for i, p, k, row in zip(free, coords, speech, uv, strict=True):
        v = vertices[i]
        v.co = p
        v[delta] = k
        for loop in v.link_loops:
            for layer, value in zip(layers, row, strict=True):
                loop[layer].uv = value
    points[free] = coords.astype(float) * 1000
    motion[free] = speech.astype(float) * 1000


def weave_course(
    bm,
    bands,
    points,
    motion,
    skin,
    paths,
    region,
    delta,
    layers,
    blink,
    network,
    links,
    descent,
    tools,
):
    """Keep authored asymmetry. Share relative handles only, matched by topology."""
    import numpy as np

    (
        routes,
        chart,
        topology,
        stencil,
        fit,
        guard,
        mappings,
        project,
        install,
        position,
        write,
    ) = tools
    hard = set(bands["hard"])
    cells = np.asarray(bands["cells"])
    follow = routes(paths)
    paths = np.asarray(paths)
    vertices = list(bm.verts)
    reports = []
    for side in (-1, 1):
        (lip,) = [row for row in bands["mouth_ribbons"] if row["side"] == side]
        (wing,) = [row for row in bands["lip_transitions"] if row["side"] == side]
        old, new, inside, rim, active = chart(lip, wing, follow, hard)
        if side < 0:
            order = np.argsort(active)
        free = active[order]
        if any(
            vertices[i].is_boundary
            or not vertices[i].is_manifold
            or any(f[region] != 1 for f in vertices[i].link_faces)
            for i in free
        ):
            raise ValueError("Cheek crosses the skin boundary")
        grid, through, source, target, result = topology(
            cells, skin, old, new, inside, paths, hard, network
        )
        if side < 0:
            left = points[free].copy()
            left_key = motion[free].copy()
            args = stencil(
                (points, motion),
                free,
                inside,
                rim,
                (skin, cells, paths),
                (result, grid, through),
                links,
            )
            move, key = fit(*args, descent)
        reflection = np.array([-side, 1, 1])

        def peak(value):
            return float(np.linalg.norm(value, axis=-1).max())

        if (
            peak(points[free] - left * reflection) > 0.025
            or peak(motion[free] - left_key * reflection) > 0.005
        ):
            raise ValueError("Unmatched cheek handle")
        fitted, offsets, coords, speech = position(
            points, motion, free, reflection, move, key
        )
        if (
            max(peak(move), peak(move + key)) > 2.5
            or peak(key) > 2
            or any(
                abs(blink(p)) > 1e-7 for p in np.vstack((points[free], fitted[free]))
            )
        ):
            raise ValueError("Cheek fit left its speech envelope")
        peaks = guard(
            (points, motion, cells, paths),
            (fitted, offsets, grid, through),
            inside,
            free,
        )
        maps = mappings(
            vertices, layers, points, skin, free, fitted[free], side, project
        )
        bm.faces.index_update()
        install(
            bm,
            vertices,
            region,
            delta,
            layers,
            source,
            target,
            np.empty(0, int),
            np.unique(old),
            lambda *_: ([], [], []),
        )
        write(vertices, free, delta, layers, maps, points, motion, coords, speech)
        cells, skin, paths = grid, result, through
        reports.append(
            {
                "side": side,
                "active": free.tolist(),
                "inside": inside.tolist(),
                "rim": rim.tolist(),
                "removed": old.tolist(),
                "cells": new.tolist(),
                "source": source.tolist(),
                "split": target.tolist(),
                "core_and_support_peaks": peaks,
                "rest_key_open_mm": [peak(x) for x in (move, key, move + key)],
            }
        )
    bands["cheek_course"] = reports
    bands["cells"][:] = cells.tolist()
    return skin
