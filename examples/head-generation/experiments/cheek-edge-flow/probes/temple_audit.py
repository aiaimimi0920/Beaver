"""Audit the two static temple disks on the exported mesh, not the planning cage."""

from itertools import pairwise

import numpy as np
from disk_audit import oriented_disk_mask


def norm(v):
    return np.linalg.norm(v, axis=-1)


def sector(d, mask, side):
    """Dihedrals include the other side of the rim, even across a crease."""
    tri = d.faces[mask]
    assert (d.tags[mask] == 1).all() and not d.moves[:, tri].any()
    assert np.all(np.linalg.det(np.diff(d.points[tri, 1:], axis=1)) * side > 0)
    directed = {}
    for k in np.flatnonzero(np.isin(d.faces, tri).sum(1) >= 2):
        face = d.faces[k]
        for edge in pairwise([*face, face[0]]):
            assert edge not in directed
            directed[edge] = k
    pairs = {
        tuple(sorted((i, directed[b, a])))
        for (a, b), i in directed.items()
        if mask[i] and (b, a) in directed
    }
    assert len(pairs) == (3 * len(tri) - 9) // 2 + 6
    v = d.points[d.faces[list(pairs)]]
    x, y = np.moveaxis(np.diff(v, axis=2), 2, 0)
    n = np.cross(x, y)
    n /= norm(n)[..., None]
    hinge = np.degrees(np.arccos(n.prod(1).sum(-1).clip(-1, 1)))
    p = d.points[tri]
    e = np.roll(p, -1, 1) - p
    unit = e / norm(e)[..., None]
    cosine = -(unit * np.roll(unit, 1, 1)).sum(-1)
    angle = np.degrees(np.arccos(cosine.clip(-1, 1)))
    maps = d.keys[mask, :, 3:9].reshape(-1, 3, 3, 2)
    det = np.linalg.det(np.diff(maps, axis=1).swapaxes(1, 2))
    assert np.all(det[:, 0] * side > 1e-10)
    assert np.all(det[:, 1] < -1e-10) and not det[:, 2].any()
    field = np.zeros((len(d.points), 9))
    values = np.concatenate((d.keys[mask, :, 3:9], d.light[mask, :, :3]), axis=-1)
    field[tri] = values
    np.testing.assert_array_equal(field[tri, :6], values[:, :, :6])
    np.testing.assert_allclose(field[tri, 6:], values[:, :, 6:], rtol=0, atol=0.00015)
    assert np.max(abs(d.light[mask, :, 3:])) < 0.0003
    return field, {
        "triangles": len(tri),
        "area_mm2": float(norm(np.cross(e[:, 0], e[:, 1])).sum() * 0.5),
        "triangle_deg": [float(angle.min()), float(angle.max())],
        "hinge_rms_peak_deg": [float(np.sqrt(np.mean(hinge**2))), float(hinge.max())],
    }


def interpolate(triangles, yz, values):
    """Barycentric reconstruction in an independently checked single-valued chart."""
    lift = np.concatenate((triangles, np.ones((*triangles.shape[:2], 1))), axis=-1)
    w = np.column_stack((yz, np.ones(len(yz)))) @ np.linalg.inv(lift)
    chosen = w.min(-1).argmax(0)
    weights = w[chosen, np.arange(len(yz))]
    assert weights.min() > -1e-8
    return np.einsum("ni,nij->nj", weights, values[chosen])


def max_residual(before, after):
    """The difference is affine on each overlay cell. Its extrema are at vertices
    and edge intersections, including places neither mesh has a vertex.
    """

    def cross(a, b):
        return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]

    old, new = (v[:, :, 1:] for v in (before, after))
    a, b = old.reshape(-1, 1, 2), np.roll(old, -1, 1).reshape(-1, 1, 2)
    c, d = new.reshape(-1, 2), np.roll(new, -1, 1).reshape(-1, 2)
    det = cross(b - a, d - c)
    div = np.where(abs(det) < 1e-10, 1, det)
    t = cross(c - a, d - c) / div
    u = cross(c - a, b - a) / div
    valid = (abs(det) >= 1e-10) & (t > 0) & (t < 1) & (u > 0) & (u < 1)
    hits = (a + t[..., None] * (b - a))[valid]
    yz = np.vstack((old.reshape(-1, 2), new.reshape(-1, 2), hits))
    left = interpolate(old, yz, before)
    right = interpolate(new, yz, after)
    return float(np.max(abs(left[:, 0] - right[:, 0])))


def local_check(a, b, old, new, row):
    side = row["side"]
    rim, inside = np.array(row["rim"]), np.array(row["inside"])
    start, prev = sector(a, old, side)
    final, now = sector(b, new, side)
    assert now["triangle_deg"][0] >= prev["triangle_deg"][0] - 1e-6
    assert now["triangle_deg"][1] < 119
    assert np.all(np.array(now["hinge_rms_peak_deg"]) < prev["hinge_rms_peak_deg"])
    np.testing.assert_array_equal(start[rim, :6], final[rim, :6])
    np.testing.assert_allclose(start[rim, 6:], final[rim, 6:], atol=0.0003, rtol=0)
    source = a.faces[old]
    x, y, z = b.points[inside].T
    expected = interpolate(a.points[source, 1:], np.column_stack((y, z)), start[source])
    expected[:, 2] = 0.5 + x / 235
    expected[:, 3] = 1 - (z + 21 - 1500) / 310
    uv = float(abs(expected[:, :6] - final[inside, :6]).max())
    u, v = expected[:, 6:], final[inside, 6:]
    light = float(np.degrees(np.arctan2(norm(np.cross(u, v)), (u * v).sum(1))).max())
    assert uv < 5e-7 and light < 0.025
    height = max_residual(a.points[source], b.points[b.faces[new]])
    assert height < 0.16
    cells = np.array(row["cells"])
    p = b.points[cells]
    e = np.roll(p, -1, 1) - p
    c = np.cross(np.roll(e, 1, 1), e)
    axis = c.mean(1, keepdims=True)
    sine = (c * axis).sum(-1) / (norm(axis) * norm(e) * np.roll(norm(e), 1, 1))
    paths = b.paths[b.paths[:, 1] == inside[0]]
    assert len(paths) == 2 and sine.min() > 0.76
    l, r = np.diff(b.points[paths], axis=1).transpose(1, 0, 2)
    turn = np.degrees(np.arctan2(norm(np.cross(l, r)), (l * r).sum(1)))
    assert turn.max() < 10
    return {
        "side": side,
        "before": prev,
        "after": now,
        "max_lateral_residual_mm": height,
        "max_uv_error": uv,
        "max_normal_deg": light,
        "min_corner_sine": float(sine.min()),
        "stations": paths.tolist(),
        "turn_deg": turn.tolist(),
    }


def check_temple(a, b, trace):
    old, new = (d.source["surface_crown"] for d in (a, b))
    assert a.source["surface_bands"] == b.source["surface_bands"]
    assert a.hard == b.hard and a.oral == b.oral and a.floor == b.floor
    assert new.keys() - old.keys() == {"temple_return"}
    for key in old.keys() - {"cells", "paths"}:
        assert old[key] == new[key], key
    panels = new["temple_return"]["panels"]
    assert [r["side"] for r in panels] == [-1, 1]
    added = [r["inside"][1] for r in panels]
    assert added == [len(a.points), len(a.points) + 1]
    assert len(b.points) == len(a.points) + 2 and len(b.faces) == len(a.faces) + 4
    np.testing.assert_array_equal(a.moves, b.moves[:, : len(a.points)])
    np.testing.assert_array_equal(b.moves[:, added], 0)
    np.testing.assert_array_equal(
        b.cells, np.vstack([a.cells, *(r["cells"] for r in panels)])
    )
    left, right = trace(a), trace(b)
    outside = [np.ones(len(d.faces), bool) for d in (a, b)]
    rim, moved, details = [], [], []
    for fold, row in zip(old["panels"], panels, strict=True):
        border, inside, side = row["rim"], row["inside"], row["side"]
        assert border == fold["rim"][28:33] + border[5:]
        assert len(border) == 9 and len(inside) == 2 and len(row["cells"]) == 5
        assert set(border[:5]) == b.hard.intersection(border + inside)
        assert not set(rim + moved).intersection(border + inside)
        before = oriented_disk_mask(a.faces, border, inside[:1], -side)
        after = oriented_disk_mask(b.faces, border, inside, -side)
        assert before.sum() == 9 and after.sum() == 11
        np.testing.assert_array_equal(a.faces[before], row["source"])
        assert not np.isin(a.faces[~before], inside[:1]).any()
        assert not np.isin(b.faces[~after], inside).any()
        assert set(map(frozenset, a.faces[before])) <= left
        assert right.intersection(map(frozenset, b.faces[after])) == {
            frozenset(row["tip"])
        }
        left.difference_update(map(frozenset, a.faces[before]))
        right.remove(frozenset(row["tip"]))
        details.append(local_check(a, b, before, after, row))
        outside[0][before] = outside[1][after] = False
        rim.extend(border)
        moved.append(inside[0])
    assert left == right
    keep = np.delete(np.arange(len(a.points)), moved)
    np.testing.assert_array_equal(a.points[keep], b.points[keep])
    np.testing.assert_array_equal(a.paths, b.paths[~np.isin(b.paths[:, 1], moved)])
    x, y = outside
    for name in ("faces", "keys", "tags"):
        np.testing.assert_array_equal(getattr(a, name)[x], getattr(b, name)[y])
    boundary = np.isin(a.faces[x], rim)
    delta = abs(a.light[x] - b.light[y])
    assert not delta[~boundary].any() and delta[boundary].max() < 0.0003
    return {
        "parent_sha256": a.sha256,
        "added": added,
        "reused": moved,
        "outside_triangles": int(x.sum()),
        "unchanged_stations": len(a.paths),
        "rim_normal_error": float(delta[boundary].max()),
        "unpaired_skin_triangles": len(right) + 2,
        "skin_triangles": len(b.skin),
        "panels": details,
    }
