"""Independently recover both moving chin disks, including the shared center seam."""

import numpy as np
from disk_audit import oriented_disk_mask
from temple_audit import interpolate, norm

# Orthonormal oblique chart running up the front of the chin toward the lip.
FRAME = np.array([[1, 0, 0], [0, -0.6, 0.8], [0, -0.8, -0.6]])


def atlas_stretch(xyz, uv):
    # Columns must be the same two directed edges in both frames, even
    # when the exporter cyclically shifts a triangle's first corner.
    base = np.diff(xyz, axis=1).swapaxes(1, 2)
    atlas = np.diff(uv, axis=1).swapaxes(1, 2)
    return np.linalg.cond(atlas @ np.linalg.inv(np.linalg.qr(base)[1]))


def read_fan(d, mask, side):
    tri = d.faces[mask]
    assert (d.tags[mask] == 1).all() and not d.moves[1:, tri].any()
    assert len(tri) == 92 and len(np.unique(tri)) == 61
    field = np.zeros((len(d.points), 9))
    values = np.concatenate((d.keys[mask, :, 3:9], d.light[mask, :, :3]), axis=-1)
    field[tri] = values
    np.testing.assert_array_equal(field[tri, :6], values[..., :6])
    np.testing.assert_allclose(field[tri, 6:], values[..., 6:], rtol=0, atol=0.00015)
    uv = values[..., :6].reshape(len(tri), 3, 3, 2)
    jac = np.diff(uv, axis=1).swapaxes(1, 2)
    areas = np.linalg.det(jac)
    assert (areas[:, 0] * side > 1e-6).all() and (areas[:, 1] < -1e-7).all()
    assert not areas[:, 2].any() and not np.ptp(values[..., 4:6], axis=(0, 1)).any()
    ratio = atlas_stretch(d.points[tri], uv[:, :, 0])
    return field, float(ratio.max())


def light_gradient(triangles, directions):
    """Steepest local change of the vertex-normal interpolant, per physical mm."""
    dx = np.diff(triangles, axis=-2)
    dn = np.diff(directions, axis=-2)
    basis = np.linalg.qr(dx.swapaxes(-1, -2))[1]
    derivative = np.linalg.solve(basis.swapaxes(-1, -2), dn)
    return np.degrees(np.linalg.svd(derivative, compute_uv=False)[..., 0])


def speech_light(a, b, prior, final):
    # Compare in space, not by vertex number. The old spare and its replacement
    # lie in different parts of the chart. The reverse check also samples the
    # location of the removed highlight, missed by the new vertices alone.
    steps = np.linspace(0, 1, 65)
    fields = []
    peaks = []
    for d, mask in ((a, prior), (b, final)):
        ids, local = np.unique(d.faces[mask], return_inverse=True)
        tri = local.reshape(-1, 3)
        values = np.empty((len(ids), 6))
        values[tri] = d.light[mask, :, :6]
        np.testing.assert_array_equal(values[tri], d.light[mask, :, :6])
        points = d.points[ids] + steps[:, None, None] * d.moves[0, ids]
        raw = values[:, :3] + steps[:, None, None] * values[:, 3:]
        magnitude = norm(raw)
        assert magnitude.min() > 0.9
        rate = light_gradient(points[:, tri], (raw / magnitude[..., None])[:, tri])
        peaks.append(rate.max(1))
        fields.append((points @ FRAME.T, raw, tri))
    assert (peaks[1] < peaks[0] - 4.5).all() and peaks[1].max() < 10
    residuals = []
    for (xyz, data, tri), (target, observed, _) in (fields, fields[::-1]):
        errors = []
        for i in range(len(steps)):
            u = interpolate(xyz[i, tri, :2], target[i, :, :2], data[i, tri])
            v = observed[i]
            angle = np.degrees(np.arctan2(norm(np.cross(u, v)), (u * v).sum(1)))
            errors.append(float(angle.max()))
        residuals.append(errors)
    assert residuals[0][0] < 0.025 and max(residuals[0]) < 4.3
    assert max(residuals[1]) < 14.5
    return {
        "samples": len(steps),
        "gradient_deg_per_mm": [v.tolist() for v in peaks],
        "old_field_at_new_vertices_deg": residuals[0],
        "new_field_at_old_vertices_deg": residuals[1],
    }


def material(a, b, prior, final, row):
    ids, rim = row["inside"], row["rim"]
    before, old_ratio = read_fan(a, prior, row["side"])
    after, new_ratio = read_fan(b, final, row["side"])
    assert new_ratio < old_ratio
    np.testing.assert_array_equal(before[rim, :6], after[rim, :6])
    np.testing.assert_allclose(before[rim, 6:], after[rim, 6:], rtol=0, atol=0.0003)
    q = a.faces[prior]
    # Recover the donor using exported coordinates only. Slot 23 has crossed
    # the entire panel and must no longer sample the opposite side of the lip.
    old = a.points[q] @ FRAME.T
    new = b.points[ids] @ FRAME.T
    values = np.concatenate((old[..., 2:], a.moves[0, q], before[q]), axis=-1)
    expected = interpolate(old[..., :2], new[:, :2], values)
    depth = np.abs(expected[:, 0] - new[:, 2])
    speech = norm(expected[:, 1:4] - b.moves[0, ids])
    assert depth.max() < 0.14 and speech.max() < 0.205, (depth.max(), speech.max())
    np.testing.assert_allclose(expected[:, 4:6], after[ids, :2], rtol=0, atol=1e-6)
    np.testing.assert_array_equal(before[ids, 4:6], after[ids, 4:6])
    x, _, z = b.points[ids].T
    sdf = np.column_stack((0.5 + x / 235, 1 - (z + 21 - 1500) / 310))
    np.testing.assert_allclose(sdf, after[ids, 2:4], rtol=0, atol=1e-7)
    v, w = expected[:, -3:], after[ids, 6:]
    angle = np.degrees(np.arctan2(norm(np.cross(v, w)), (v * w).sum(1)))
    assert angle.max() < 0.025, angle.max()
    return {
        "uv_ratio": [old_ratio, new_ratio],
        "max_depth_mm": float(depth.max()),
        "max_speech_residual_mm": float(speech.max()),
        "max_light_deg": float(angle.max()),
        "speech_light": speech_light(a, b, prior, final),
    }


def check_fan(a, b, index, trace):
    old, new = [d.source["surface_crown"] for d in (a, b)]
    assert a.sha256 != b.sha256
    assert a.source["surface_bands"] == b.source["surface_bands"]
    assert new.keys() - old.keys() == {"chin_fan"} and old.keys() <= new.keys()
    for key in ("retired", "source_vertices", "hard", "chin_sole", "jaw_bridge"):
        assert old[key] == new[key]
    assert a.hard == b.hard and a.flags == b.flags and a.oral == b.oral
    assert a.floor == b.floor and len(a.points) == len(b.points)
    assert len(a.faces) == len(b.faces) and len(a.cells) == len(b.cells)
    assert trace(a) == trace(b)
    assert len(b.paths) == len(a.paths) + 12 and new["coupled"] == old["coupled"] + 8
    np.testing.assert_array_equal(a.moves[1:], b.moves[1:])
    panels = new["chin_fan"]
    assert [row["side"] for row in panels] == [-1, 1]
    free, rims, details = [], [], []
    x, y = (np.ones(len(d.faces), bool) for d in (a, b))
    cells = set(map(frozenset, a.cells))
    assert len(cells) == len(a.cells)
    for row in panels:
        inside, rim, side = row["inside"], row["rim"], row["side"]
        assert len(set(inside)) == 33 and len(set(rim)) == 28
        assert not set(inside).intersection(free + rims + rim)
        midline = set(rim[:2] + rim[-3:])
        assert a.hard.intersection(inside + rim) == midline
        if side > 0:
            assert set(rim).intersection(free + rims) == midline
        prior, final = [oriented_disk_mask(d.faces, rim, inside, side) for d in (a, b)]
        for d, mask in ((a, prior), (b, final)):
            np.testing.assert_array_equal(np.isin(d.faces, inside).any(1), mask)
        assert x[prior].all() and y[final].all()
        x[prior] = y[final] = False
        # Remove five central and three outer cells. Four on each side of
        # that trade now carry the same total area at unchanged triangle cost.
        center = set(inside[:6] + [inside[23], rim[0], rim[-1], rim[-2]])
        corner = set(inside[15:23])
        drop = {q for q in cells if q <= center or q <= corner}
        assert len(drop) == 8 and sum(q <= center for q in drop) == 5
        assert len(row["cells"]) == 8
        cells.difference_update(drop)
        cells.update(map(frozenset, row["cells"]))
        seam = rim[-1]
        assert (a.cells == seam).sum() == 6 and (b.cells == seam).sum() == 4
        for d, want in ((a, [4, 3, 3, 5, 3, 3]), (b, [3, 4, 4, 3, 4, 4])):
            ids = np.array(inside)[[2, 3, 17, 18, 19, 23]]
            np.testing.assert_array_equal(np.bincount(d.cells.ravel())[ids], want)
        (sleeve,) = [
            r for r in b.source["surface_bands"]["sleeves"] if r["side"] == side
        ]
        np.testing.assert_array_equal(index[sleeve["rails"][0][2:]], rim[9:0:-1])
        details.append({"side": side, **material(a, b, prior, final, row)})
        free.extend(inside)
        rims.extend(rim)
    assert cells == set(map(frozenset, b.cells)) and len(cells) == len(b.cells)
    np.testing.assert_array_equal(a.faces[x], b.faces[y])
    np.testing.assert_array_equal(a.keys[x], b.keys[y])
    np.testing.assert_array_equal(a.tags[x], b.tags[y])
    for m, n in ((a.points, b.points), (a.moves[0], b.moves[0])):
        np.testing.assert_array_equal(np.flatnonzero(norm(m - n)), sorted(free))
    ring = np.isin(b.faces[y], rims)
    # Even an unchanged triangle with exactly the same normal at rest can
    # give Blender a different axis for rotating its normal during speech.
    # Preserve the incident loop order for every fan with exterior support.
    support = np.unique(b.faces[y][ring])
    for i in support:
        old_fan = a.faces[(a.faces == i).any(1)]
        new_fan = b.faces[(b.faces == i).any(1)]
        np.testing.assert_array_equal(old_fan, new_fan)
    drift = abs(a.light[x] - b.light[y])
    assert not drift[~ring].any()
    rest, posed = [float(t.max()) for t in (drift[ring, :3], drift[ring, 3:])]
    assert rest < 0.0003 and posed < 0.006, (rest, posed)
    assert drift[ring, 6:].max() < 0.00015
    normals = [d.light[m][ring] for d, m in ((a, x), (b, y))]
    u, v = (n[:, :3] + n[:, 3:6] for n in normals)
    opening = np.degrees(np.arctan2(norm(np.cross(u, v)), (u * v).sum(1)))
    assert opening.max() < 0.45, opening.max()
    return {
        "parent_sha256": a.sha256,
        "moved": sorted(free),
        "outside_triangles": int(x.sum()),
        "unchanged_flags": len(b.flags),
        "rim_normal_error": rest,
        "rim_morph_normal_error": posed,
        "fixed_rim_fans": len(support),
        "rim_speech_angle_deg": float(opening.max()),
        "panels": details,
    }
