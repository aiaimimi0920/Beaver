"""Independent geometric measurements on the two actual oral skin charts."""

import numpy as np
from compare_orbital_turn import hinges
from compare_surface_finish import clearance, measures
from compare_surface_insets import neighborhood
from ribbon_glb import primitive


def norm(v):
    return np.linalg.norm(v, axis=-1)


def dot(a, b):
    return np.einsum("...i,...i->...", a, b)


def patch_distance(vertices, triangles):
    """Max sampled point-to-surface distance, not matching by recycled point ID."""
    p = np.unique(
        np.vstack(
            (
                vertices.reshape(-1, 3),
                vertices.mean(1),
                ((vertices + np.roll(vertices, 1, axis=1)) / 2).reshape(-1, 3),
            )
        ),
        axis=0,
    )
    a, b, c = np.moveaxis(triangles, 1, 0)
    normal = np.cross(b - a, c - a)
    normal /= norm(normal)[:, None]
    distance = np.full((len(p), len(a)), np.inf)
    inside = np.ones_like(distance, dtype=bool)
    # Interior projects onto the plane, exterior onto one of the three segments.
    for x, y in ((a, b), (b, c), (c, a)):
        edge = y - x
        delta = p[:, None] - x
        inside &= dot(delta, np.cross(normal, edge)) >= 0
        t = np.clip(dot(delta, edge) / dot(edge, edge), 0, 1)
        distance = np.minimum(distance, norm(delta - t[..., None] * edge))
    plane = np.abs(dot(p[:, None] - a, normal))
    result = np.where(inside, plane, distance).min(1)
    return np.percentile(result, [90, 100]).tolist()


def frames(p, cells):
    # Bilinear center and four independent corners; no chosen export diagonal.
    q = p[cells]
    a, b, c, d = np.moveaxis(q, 1, 0)
    center = np.stack((b - a + c - d, d - a + c - b), axis=-1)
    corners = np.stack((np.roll(q, -1, 1) - q, np.roll(q, 1, 1) - q), axis=-1)
    return np.concatenate((center[:, None], corners), axis=1)


def sector(data, plan, new):
    ids = plan["inside"] if new else plan["inside"][:53]
    grid = data.cells[np.isin(data.cells, ids + plan["rim"]).all(1)]
    paths = data.paths[np.isin(data.paths, ids).any(1)]
    faces = data.faces[np.isin(data.faces, grid).all(1)]
    assert len(grid) == (76 if new else 69) and len(faces) == len(grid) * 2
    assert len(paths) == (128 if new else 116)
    assert not data.moves[1:, ids].any()
    assert not np.isin(data.faces[~np.isin(data.faces, grid).all(1)], ids).any()
    pairs = neighborhood(data.faces, np.unique(grid), data.hard)
    base = np.linalg.inv(np.linalg.qr(frames(data.points, grid))[1])

    def sample(t):
        p = data.points + t * data.moves[0]
        margin = np.rad2deg(np.arcsin(np.clip(clearance(p, grid).min(1), -1, 1)))
        turn, spread = measures(p, paths)
        length = norm(p[grid] - p[np.roll(grid, 1, axis=1)])
        fold = hinges(p, pairs)
        sigma = np.linalg.svd(frames(p, grid) @ base, compute_uv=False)
        return p[faces], {
            "min_p10_median_margin_deg": np.percentile(margin, [0, 10, 50]).tolist(),
            "min_edge_mm": float(length.min()),
            "p90_peak_turn_deg": np.percentile(turn, [90, 100]).tolist(),
            "peak_at": paths[turn.argmax()].tolist(),
            "p90_peak_ratio": np.percentile(spread, [90, 100]).tolist(),
            "p90_peak_fold_deg": np.percentile(fold, [90, 100]).tolist(),
            "center_stretch": np.percentile(sigma[:, 0], [0, 100]).tolist(),
            "corner_stretch": np.percentile(sigma[:, 1:], [0, 100]).tolist(),
        }

    return sample


def chart_uv(d, plan, mask=None):
    """Extract the actual skin-side corner charts, excluding the oral cavity."""
    _, tri, _, _, layers = primitive(d.folder / "semantic_face_export.glb")
    if mask is None:
        mask = np.isin(d.faces, plan["inside"] + plan["rim"]).all(1)
    faces = d.faces[mask]
    values = np.stack([uv[tri[mask]] for uv in layers], axis=2).astype(float)
    uv = np.zeros((len(d.points), 3, 2))
    uv[faces] = values
    np.testing.assert_array_equal(uv[faces], values)
    areas = np.linalg.det((values[:, 1:] - values[:, :1]).swapaxes(1, 2))
    return faces, uv, areas


def check_uv(before, after, plan, *, lateral=False, ear_masks=None, jaw=False):
    """Reconstruct barycentrics via homogeneous coordinates from the old GLB."""
    old_mask, new_mask = (None, None) if ear_masks is None else ear_masks
    src, uv, old_det = chart_uv(before, plan, old_mask)
    _, new, new_det = chart_uv(after, plan, new_mask)
    rim, inside = plan["rim"], plan["inside"]
    np.testing.assert_array_equal(uv[rim], new[rim])
    for i, (a, b) in enumerate(zip(old_det.T, new_det.T, strict=True)):
        if i == 1 and ear_masks is not None and (lateral or jaw):
            # The frontal SDF projection already turns back near the lobe.
            # Check every UV2 sample, rather than requiring a monotone X.
            assert a.min() < 0 < a.max()
            for d, values, mask in ((before, uv, old_mask), (after, new, new_mask)):
                ids = np.unique(d.faces[mask])
                x, _, z = d.points[ids].T
                expected = np.column_stack((0.5 + x / 235, 1 - (z + 21 - 1500) / 310))
                np.testing.assert_allclose(values[ids, 1], expected, rtol=0, atol=1e-7)
        elif not a.any():
            assert not b.any()
        else:
            assert (a * np.sign(a[0]) > 1e-10).all() and (
                b * np.sign(a[0]) > 1e-10
            ).all()

    def screen(p):
        if jaw:
            return np.column_stack(
                (p[:, 1], p[:, 2] + plan["side"] * p[:, 0], np.ones(len(p)))
            )
        if lateral:
            return np.column_stack((p[:, 1:], np.ones(len(p))))
        return np.column_stack(
            (plan["side"] * 0.959 * p[:, 0] + 0.284 * p[:, 1], p[:, 2], np.ones(len(p)))
        )

    xy = screen(after.points[inside])
    weights = xy @ np.linalg.inv(screen(before.points)[src])
    best = weights.min(2).argmax(0)
    w = weights[best, np.arange(len(inside))]
    assert w.min() > -0.001
    expected = np.einsum("ij,ijkl->ikl", w, uv[src[best]])
    # The SDF channel is regenerated by faceuv on the final positions,
    # whereas the texture and detail charts stay on the material surface.
    x, _, z = after.points[inside].T
    expected[:, 1] = np.column_stack((0.5 + x / 235, 1 - (z + 21 - 1500) / 310))
    residual = float(np.abs(expected - new[inside]).max())
    assert residual < 2.0e-6
    return {
        "max_uv_error": residual,
        "min_abs_det": np.min(np.abs(new_det), axis=0).tolist(),
    }
