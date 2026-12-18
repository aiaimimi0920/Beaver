"""Calibrate compact skin against Blender's actual split-normal encoding."""


def crown_decode(data, directions, *, sharp_edges=None):
    """Probe a disposable mesh: setting custom normals may mark sharp edges."""
    import bpy
    import numpy as np

    probe = data.copy()
    try:
        probe.normals_split_custom_set(directions)
        probe.update()
        if sharp_edges is not None:
            sharp_edges.update(
                tuple(sorted(e.vertices)) for e in probe.edges if e.use_edge_sharp
            )
        values = np.empty((len(probe.loops), 3), np.float32)
        probe.corner_normals.foreach_get("vector", values.ravel())
        return values.astype(float)
    finally:
        bpy.data.meshes.remove(probe)


def crown_quantize(corners, vertices, active, decode, *, fine=False):
    """Choose one direction per specified fan. Never adjust an outside loop."""
    import numpy as np

    ids = np.asarray(vertices).ravel()
    mask = np.flatnonzero(np.isin(ids, active))
    found, first, local = np.unique(ids[mask], return_index=True, return_inverse=True)
    if not np.array_equal(found, np.sort(active)):
        raise ValueError("Missing or repeated forehead normal fan")
    goal = np.asarray([corners[i] for i in mask], float)
    target = goal[first]
    if not np.array_equal(goal, target[local]):
        raise ValueError("Split inside a new forehead normal fan")

    def unit(v):
        length = np.linalg.norm(v, axis=1, keepdims=True)
        if not (np.isfinite(length) & (length > 1e-6)).all():
            raise ValueError("Invalid forehead shading normal")
        return v / length

    def encode(v):
        directions = corners.copy()
        for i, n in zip(mask, v[local], strict=True):
            directions[i] = tuple(n)
        actual = unit(decode(directions)[mask])
        score = np.zeros(len(found))
        np.maximum.at(score, local, np.linalg.norm(actual - goal, axis=1))
        return directions, score

    # A very small angle to the automatic normal is ill-conditioned in the
    # local fan frame. Compare the decoded result, not the input rounding.
    # A shared fan must use the same trial on all its incident triangles.
    picked = target.copy()
    _, best = encode(picked)
    initial = best.copy()
    # On a reprojected lid rim the target has already passed through the
    # codec once. Probe below a regular step before accepting that residual.
    radii = (0.00006, 0.00012, 0.00018, 0.00024)
    if fine:
        radii = (0.000025, 0.00005, 0.000085, 0.00013, *radii)
    for radius in radii:
        if best.max() < (0.000055 if fine else 0.00017):
            break
        for direction in np.vstack((np.eye(3), -np.eye(3))):
            trial = unit(target + direction * radius)
            _, score = encode(trial)
            better = score < best
            picked[better] = trial[better]
            best[better] = score[better]
    result, final = encode(picked)
    if final.max() >= 0.00027 or (final > initial + 1e-9).any():
        raise ValueError(f"Unstable encoded skin normals: peak chord {final.max():.8g}")
    return result, {
        "fans": len(found),
        "adjusted": int((picked != target).any(1).sum()),
        "peak_deg": [
            float(np.degrees(2 * np.arcsin(v.max() / 2))) for v in (initial, final)
        ],
    }
