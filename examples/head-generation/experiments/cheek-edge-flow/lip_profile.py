"""Neutral lip volume supported by the same surface in speech poses."""


def fit_lip_profile(mesh, field_system, area_ratios):
    from collections import defaultdict

    import numpy as np

    p = np.array([tuple(v.co) for v in mesh.vertices]) * 1000
    motion = (
        np.array([tuple(d.vector) for d in mesh.attributes["MouthOpenDelta"].data])
        * 1000
    )
    q = p + motion
    f = np.array([tuple(t.vertices) for t in mesh.polygons])
    r = np.array([a.value for a in mesh.attributes["NormalRegion"].data])
    skin = f[r == 1]
    lip = set(skin.flat) & set(f[r == 10].flat)
    touched = lip.copy()
    inner = lip
    for _ in range(4):
        inner = set(skin[np.isin(skin, list(inner)).any(axis=1)].flat) - touched
        touched.update(inner)
    # Keep the aperture and the lower midline, including the chin fold.
    # Only depth is free: no change in projected width, height or travel.
    rim = p[sorted(lip)]
    low, high = rim[:, 2].min(), rim[:, 2].max()
    active = {
        i
        for i in touched - lip
        if (p[i, 2] > high or (abs(p[i, 0]) > 1e-4 and p[i, 2] < low))
        and p[i, 1] < rim[:, 1].max()
    }
    free = sorted(active)
    if len(lip) != 60 or not active or np.isin(f[r != 1], free).any():
        raise ValueError("Invalid lip support")
    adj = defaultdict(list)
    for i, j, k in skin:
        for a, b, c in ((i, j, k), (j, k, i), (k, i, j)):
            adj[tuple(sorted((a, b)))].append(c)
    rows = [
        [a, b, *v]
        for (a, b), v in adj.items()
        if len(v) == 2
        and not (max(abs(p[a, 0]), abs(p[b, 0])) < 1e-4)
        and active.intersection((a, b, *v))
    ]
    ids = free + sorted(set(np.ravel(rows)) - set(free))
    index = {v: i for i, v in enumerate(ids)}
    hinges = np.array([[index[i] for i in row] for row in rows])
    n = len(free)
    depth = np.broadcast_to([0, 1, 0], (len(ids), 3))
    affected = skin[np.isin(skin, free).any(axis=1)]
    tri = np.array([[index[i] for i in row] for row in affected])

    # For a common displacement along depth, both oriented area vectors
    # are affine in t. Differentiate their projected ratio, including
    # the changing neutral normal, to protect the lower lip in compression.
    def area(pos):
        a, b, c = np.moveaxis(pos[tri], 1, 0)
        return np.cross(b - a, c - a)

    N = area(p[ids])
    O = area(q[ids])

    def derivative(pos):
        a, b, c = np.moveaxis(pos[tri], 1, 0)
        return np.cross([0, 1, 0], np.stack((b - c, c - a, a - b), axis=1))

    D, E = derivative(p[ids]), derivative(q[ids])

    def solve(t):
        res = [0.18 * t]
        A = [0.18 * np.eye(n)]
        for xyz in (p, q):
            u = xyz[ids].copy()
            u[:n, 1] += t
            angles, g = field_system(u, hinges, depth)
            res.append(angles)
            A.append(g[:, :n])
        tn = np.r_[t, np.zeros(len(ids) - n)][tri]
        u = N + (D * tn[:, :, None]).sum(axis=1)
        v = O + (E * tn[:, :, None]).sum(axis=1)
        scale = (u * u).sum(axis=1)
        ratio = (u * v).sum(axis=1) / scale
        mask = ratio < 0.49
        if mask.any():
            g = (D * (v - 2 * ratio[:, None] * u)[:, None] + E * u[:, None]).sum(
                axis=-1
            ) / scale[:, None]
            mat = np.zeros((len(g), len(ids)))
            mat[np.arange(len(g))[:, None], tri] = g
            res.append(28 * (ratio[mask] - 0.49))
            A.append(28 * mat[mask, :n])
        return np.concatenate(res), np.vstack(A)

    t = np.zeros(n)
    for _ in range(16):
        res, A = solve(t)
        dt = np.linalg.solve(A.T @ A, -A.T @ res)
        if max(abs(dt)) < 1e-5:
            break
        for scale in [1, 0.5, 0.25, 0.125, 0.0625]:
            if np.linalg.norm(solve(t + dt * scale)[0]) < np.linalg.norm(res):
                t += dt * scale
                break
        else:
            break
    floor = float(min(area_ratios(affected, p, motion)))
    for i, shift in zip(free, t, strict=True):
        mesh.vertices[int(i)].co.y += float(shift) / 1000
        p[i, 1] = mesh.vertices[int(i)].co.y * 1000
    mesh.update()
    result = float(min(area_ratios(affected, p, motion)))
    if not result >= floor > 0 or max(abs(t)) > 3:
        raise ValueError("Lip profile outside active support margin")
    return {"free": len(free), "floor": [floor, result], "max_mm": float(max(abs(t)))}
