"""Fair the inward shoulder of the malar plane without moving the nasal bridge."""


def section_hits(points, faces, side):
    """Linear depth stencils on the frontmost skin, in millimetres."""
    import numpy as np

    levels = np.arange(1577, 1596, 0.25)
    x, _, z = points.T
    i, j, k = faces.T
    dx, dz = x[j] - x[i], z[j] - z[i]
    ex, ez = x[k] - x[i], z[k] - z[i]
    area = dx * ez - dz * ex
    valid = abs(area) > 1e-7
    area = np.where(valid, area, 1)
    h = levels[:, None] - z[i]
    hits, weights = [], []
    for column in side * np.arange(18, 33, 0.5):
        v = column - x[i]
        a = (v * ez - h * ex) / area
        b = (h * dx - v * dz) / area
        inside = valid & (a >= -1e-8) & (b >= -1e-8) & (a + b <= 1 + 1e-8)
        y = points[:, 1]
        depth = y[i] + a * (y[j] - y[i]) + b * (y[k] - y[i])
        if not inside.any(1).all():
            raise ValueError("Missing support under the inner socket")
        index = np.where(inside, depth, np.inf).argmin(1)
        row = np.arange(len(levels))
        hits.append(faces[index])
        weights.append(np.stack((1 - a - b, a, b), axis=2)[row, index])
    return np.array(hits), np.array(weights)


def fair_inner_cheek(points, motion, triangles, paths, cheek, side, descent):
    """Share one small depth adjustment over neutral and speech silhouettes."""
    import numpy as np

    x, _, z = points[cheek].T
    active = cheek[(abs(x) < 40) & (z > 1570) & (z < 1602)]
    sector = triangles[np.isin(triangles, active).any(1)]
    rails = paths[np.isin(paths, active).any(1)]

    def matrix(ids, values):
        result = np.zeros((len(ids), len(active)))
        mask = np.isin(ids, active)
        np.add.at(
            result,
            (np.where(mask)[0], np.searchsorted(active, ids[mask])),
            values[mask],
        )
        return result

    basis, offset, directions, bends = [], [], [], []
    for pose in (points, points + motion):
        ids, w = section_hits(pose, sector, side)
        y = (pose[ids, 1] * w).sum(-1)
        # Two 6 mm chords. X and Z are not variables, so each hit's
        # barycentric coordinates stay fixed during the solve.
        gap = y[:, :-48] + y[:, 48:] - 2 * y[:, 24:-24]
        near = gap < 0.55
        stencil = np.concatenate((ids[:, :-48], ids[:, 24:-24], ids[:, 48:]), axis=2)
        coeff = np.concatenate((w[:, :-48], -2 * w[:, 24:-24], w[:, 48:]), axis=2)
        basis.append(matrix(stencil[near], coeff[near]))
        offset.append(gap[near])
        vec = np.diff(pose[rails], axis=1)
        lengths = np.linalg.norm(vec, axis=2)
        chords = vec / lengths[..., None]
        bends.append(np.linalg.norm(chords[:, 1] - chords[:, 0], axis=1))
        left, right = (1 / lengths).T
        directions.append(matrix(rails, np.stack((left, -left - right, right), axis=1)))

    depth, rest = np.vstack(basis), np.concatenate(offset)
    if not np.any(rest < 0.142):
        return {"active": [], "max_mm": 0.0}
    curves = np.vstack(directions)
    bend = np.concatenate(bends)
    strength = np.where(bend < 0.06, 5, np.where(bend < 0.14, 2, 1))
    # Resist transferring the dent to the edge of the nose or lower lid.
    strength += 3 * np.tile(np.isin(rails, active).sum(1) == 1, 2)

    def loss(dy):
        gap = np.minimum(rest + depth @ dy - 0.142, 0)
        change = curves @ dy
        over = change - np.clip(change, -0.0028, 0.0028)
        penalty = 4000 * strength * over
        cost = (
            155 * (gap @ gap) + 0.5 * (dy @ dy) + 4 * (change @ change) + penalty @ over
        )
        gradient = 155 * (gap @ depth) + 0.5 * dy + (4 * change + penalty) @ curves
        return cost, 2 * gradient

    shift, cost, steps = descent(loss, (len(active),), 240)
    if not np.max(abs(shift)) < 0.2:
        raise ValueError("Excessive malar depth correction")
    points[active, 1] += shift
    return {
        "active": active.tolist(),
        "cost": cost,
        "steps": steps,
        "max_mm": float(np.max(abs(shift))),
    }
