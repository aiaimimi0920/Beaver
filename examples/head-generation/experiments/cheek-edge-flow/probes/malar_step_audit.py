"""Audit the malar bridge on the exported channels, independently of its layout code."""

import numpy as np
from disk_audit import oriented_disk_mask
from temple_audit import interpolate, max_residual, norm


def step_field(d, mask, side):
    tri = d.faces[mask]
    assert (d.tags[mask] == 1).all()
    maps = d.keys[mask, :, 3:9].reshape(-1, 3, 3, 2)
    det = np.linalg.det(np.diff(maps, axis=1).swapaxes(1, 2))
    assert np.all(det[:, 0] * side > 1e-10)
    assert np.all(det[:, 1] < -1e-10) and not det[:, 2].any()
    values = np.concatenate((d.keys[mask, :, 3:9], d.light[mask, :, :3]), axis=-1)
    field = np.zeros((len(d.points), 9))
    field[tri] = values
    np.testing.assert_array_equal(field[tri, :6], values[:, :, :6])
    np.testing.assert_allclose(field[tri, 6:], values[:, :, 6:], rtol=0, atol=0.00015)
    return field


def samples(a, b, old, new, row):
    side = row["side"]
    key = 1 if side < 0 else 2
    rim, inside = np.array(row["rim"]), np.array(row["inside"])
    first, last = step_field(a, old, side), step_field(b, new, side)
    np.testing.assert_array_equal(first[rim, :6], last[rim, :6])
    np.testing.assert_allclose(first[rim, 6:], last[rim, 6:], atol=0.0003, rtol=0)
    # Recover the interpolation weights from actual YZ positions. Do not
    # read the author's handles or assume the nearest vertex on a thin face.
    source, target = a.faces[old], b.faces[new]
    x, y, z = b.points[inside].T
    values = np.column_stack((a.points[:, 0], first, a.moves[key]))
    expected = interpolate(
        a.points[source, 1:], np.column_stack((y, z)), values[source]
    )
    np.testing.assert_allclose(x, expected[:, 0], rtol=0, atol=0.00008)
    expected[:, 3] = 0.5 + x / 235
    expected[:, 4] = 1 - (z + 21 - 1500) / 310
    uv = float(abs(expected[:, 1:7] - last[inside, :6]).max())
    u, v = expected[:, 7:10], last[inside, 6:]
    normal = float(np.degrees(np.arctan2(norm(np.cross(u, v)), (u * v).sum(1))).max())
    blink = float(norm(expected[:, 10:] - b.moves[key, inside]).max())
    assert uv < 1e-6 and normal < 0.025 and blink < 0.00013
    residual = []
    for t in (0, 0.5, 1):
        p = a.points[source] + t * a.moves[key, source]
        q = b.points[target] + t * b.moves[key, target]
        for patch in (p, q):
            assert (np.linalg.det(np.diff(patch[:, :, 1:], axis=1)) * side > 0).all()
        residual.append(max_residual(p, q))
    assert max(residual) < 0.17
    return {
        "side": side,
        "max_lateral_mm_open_half_closed": residual,
        "max_uv_error": uv,
        "max_normal_deg": normal,
        "max_blink_interpolation_error_mm": blink,
    }


def check_step(a, b, index, trace):
    old, new = (d.source["surface_crown"] for d in (a, b))
    assert a.source["surface_bands"] == b.source["surface_bands"]
    assert a.hard == b.hard and a.oral == b.oral and a.floor == b.floor
    assert new.keys() - old.keys() == {"malar_step"}
    for k in old.keys() - {"cells", "paths", "coupled"}:
        assert old[k] == new[k], k
    panels = new["malar_step"]["panels"]
    assert [r["side"] for r in panels] == [-1, 1]
    count = len(a.points)
    assert len(b.points) == count + 4 and len(b.faces) == len(a.faces) + 8
    added = [i for r in panels for i in r["inside"][-2:]]
    assert added == list(range(count, count + 4))
    np.testing.assert_array_equal(b.moves[:, added], 0)
    left, right = trace(a), trace(b)
    outside = [np.ones(len(d.faces), bool) for d in (a, b)]
    rim, interior, moved, details = [], [], [], []
    expected = a.cells.tolist()
    allowed = np.zeros(a.moves.shape[:2], dtype=bool)
    fresh = set(map(tuple, b.paths)) - set(map(tuple, a.paths))
    assert len(b.paths) == len(a.paths) + 20 and len(fresh) == 20
    assert new["coupled"] == old["coupled"] + 22
    plans = a.source["surface_bands"]["insets"]
    for row in panels:
        border, inside, side = row["rim"], row["inside"], row["side"]
        assert len(border) == 11 and len(inside) == 7 and len(row["cells"]) == 5
        assert not set(rim + interior).intersection(border + inside)
        assert a.hard.intersection(border + inside) == {border[i] for i in (0, 9, 10)}
        (plan,) = [
            p for p in plans if "orbit" in p and index[p["nodes"][0]] == border[0]
        ]
        nodes = index[plan["nodes"]]
        halo = index[plan["orbit"]["blink"]["halo"]["nodes"]]
        np.testing.assert_array_equal(inside[:4], nodes[1:5])
        np.testing.assert_array_equal(inside[2:5:2], halo[3:5])
        np.testing.assert_array_equal(border[8:], nodes[[5, 22, 23]])
        np.testing.assert_array_equal(row["removed"], index[plan["cells"][:2]])
        slot = expected.index(row["removed"][0])
        assert expected[slot : slot + 2] == row["removed"]
        expected[slot : slot + 2] = row["cells"]
        before = oriented_disk_mask(a.faces, border, inside[:5], -side)
        after = oriented_disk_mask(b.faces, border, inside, -side)
        assert before.sum() == 19 and after.sum() == 23
        np.testing.assert_array_equal(a.faces[before], row["source"])
        np.testing.assert_array_equal(before, np.isin(a.faces, inside[:5]).any(1))
        np.testing.assert_array_equal(after, np.isin(b.faces, inside).any(1))
        caps = {frozenset(inside[i : i + 2] + [inside[3]]) for i in (0, 1)}
        assert left.intersection(map(frozenset, a.faces[before])) == caps
        left.difference_update(caps)
        assert right.isdisjoint(map(frozenset, b.faces[after]))
        centers = inside[:4] + [inside[5]]
        assert all(sum(j == v for _, j, _ in fresh) == 2 for v in centers)
        details.append(samples(a, b, before, after, row))
        outside[0][before] = outside[1][after] = False
        rim.extend(border)
        interior.extend(inside)
        moved.extend(inside[0:1] + inside[2:5])
        allowed[1 if side < 0 else 2, inside[2:5:2]] = True
    assert left == right
    np.testing.assert_array_equal(expected, b.cells)
    distance = norm(b.points[:count] - a.points)
    change = norm(b.moves[:, :count] - a.moves)
    np.testing.assert_array_equal(np.flatnonzero(distance), sorted(moved))
    np.testing.assert_array_equal(change > 0, allowed)
    assert distance.max() < 1.25 and change.max() < 0.015
    x, y = outside
    for name in ("faces", "keys", "tags"):
        np.testing.assert_array_equal(getattr(a, name)[x], getattr(b, name)[y])
    ring = np.isin(a.faces[x], rim)
    delta = abs(a.light[x] - b.light[y])
    assert not delta[~ring].any()
    rest = float(delta[ring, :3].max())
    blink = float(delta[ring, 6:].max())
    assert rest < 0.0003 and delta[ring, 3:6].max() < 0.0003 and blink < 0.006
    return {
        "parent_sha256": a.sha256,
        "added": added,
        "moved": sorted(moved),
        "rekeyed": np.argwhere(allowed).tolist(),
        "max_rest_mm": float(distance.max()),
        "max_blink_change_mm": float(change.max()),
        "outside_triangles": int(x.sum()),
        "rim_normal_error": rest,
        "rim_blink_normal_error": blink,
        "unchanged_station_ids": len(a.paths),
        "unpaired_skin_triangles": len(right),
        "skin_triangles": len(b.skin),
        "panels": details,
    }
