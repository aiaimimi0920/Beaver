"""Independently verify the contraction and isolated cut on the two actual exports."""

import numpy as np
from disk_audit import oriented_disk_mask
from temple_audit import interpolate, max_residual, norm


def bridge_fields(d, mask, side, sign):
    tri = d.faces[mask]
    assert (d.tags[mask] == 1).all()
    assert not d.moves[1:, tri].any()
    maps = d.keys[mask, :, 3:9].reshape(-1, 3, 3, 2)
    det = np.linalg.det(np.diff(maps, axis=1).swapaxes(1, 2))
    assert np.all(det[:, 0] * side > 1e-10)
    assert np.all(det[:, 1] * sign > 1e-10) and not det[:, 2].any()
    values = np.concatenate((d.keys[mask, :, 3:9], d.light[mask, :, :3]), axis=-1)
    field = np.zeros((len(d.points), 9))
    field[tri] = values
    np.testing.assert_array_equal(field[tri, :6], values[:, :, :6])
    np.testing.assert_allclose(field[tri, 6:], values[:, :, 6:], atol=0.00015, rtol=0)
    return field


def match_panel(a, b, old, new, inv, row, split=False):
    side = row["side"]
    sign = -1 if split else 1
    rim = row["split" if split else "rim"]
    first = bridge_fields(a, old, side, sign)
    last = bridge_fields(b, new, side, sign)
    np.testing.assert_array_equal(first[inv[rim], :6], last[rim, :6])
    np.testing.assert_allclose(first[inv[rim], 6:], last[rim, 6:], rtol=0, atol=0.0003)
    source, target = a.faces[old], b.faces[new]
    residual = []
    for t in (0, 0.5, 1):
        p = a.points[source] + t * a.moves[0, source]
        q = b.points[target] + t * b.moves[0, target]
        for patch in (p, q):
            assert (np.linalg.det(np.diff(patch[:, :, 1:], axis=1)) * side > 0).all()
        residual.append(max_residual(p, q))
    if split:
        assert max(residual) < 0.03
        return residual
    assert max(residual) < 0.16
    # Invert the YZ map in the parent mesh. The X adjustment compensates
    # for the new chord, but is not part of the UV, normal or key sampling.
    inside = row["inside"]
    x, y, z = b.points[inside].T
    values = np.column_stack((a.points[:, 0], first, a.moves[0]))
    expected = interpolate(
        a.points[source, 1:], np.column_stack((y, z)), values[source]
    )
    lift = (x - expected[:, 0]) * side
    assert (lift > 0).all() and lift.max() < 0.15
    expected[:, 3] = 0.5 + x / 235
    expected[:, 4] = 1 - (z + 21 - 1500) / 310
    uv = float(abs(expected[:, 1:7] - last[inside, :6]).max())
    u, v = expected[:, 7:10], last[inside, 6:]
    normal = float(np.degrees(np.arctan2(norm(np.cross(u, v)), (u * v).sum(1))).max())
    key = float(norm(expected[:, 10:] - b.moves[0, inside]).max())
    assert uv < 1e-6 and normal < 0.025 and key < 0.00013
    return {
        "side": side,
        "max_lateral_mm": residual,
        "max_uv_error": uv,
        "max_normal_deg": normal,
        "max_key_error_mm": key,
    }


def check_bridge(a, b, index, trace):
    old, new = (d.source["surface_crown"] for d in (a, b))
    assert a.source["surface_bands"] == b.source["surface_bands"]
    assert a.oral == b.oral and a.floor == b.floor
    assert new.keys() - old.keys() == {"jaw_bridge"}
    panels = new["jaw_bridge"]
    assert [r["side"] for r in panels] == [-1, 1]
    retired = sorted(r["source_inside"][-1] for r in panels)
    np.testing.assert_array_equal(new["retired"], sorted(old["retired"] + retired))
    drop = index[retired]
    assert len(set(drop)) == 2 and drop.min() >= 0
    inv = np.delete(np.arange(len(a.points)), drop)
    remap = np.full(len(a.points), -1)
    remap[inv] = np.arange(len(inv))
    assert len(b.points) == len(inv) and len(b.faces) == len(a.faces) - 4
    assert b.hard == set(remap[list(a.hard)]) and -1 not in b.hard
    assert len(b.cells) == len(a.cells) - 2
    assert new["coupled"] == old["coupled"] + 12
    assert {frozenset(remap[list(q)]) for q in trace(a)} == trace(b)
    expected = remap[a.cells]
    fresh = set(map(tuple, b.paths)) - set(map(tuple, remap[a.paths]))
    assert len(b.paths) == len(a.paths) + 12 and len(fresh) == 12
    outside = [np.ones(len(d.faces), dtype=bool) for d in (a, b)]
    rim, moved, details = [], [], []
    for row in panels:
        side, inside = row["side"], row["inside"]
        core, border, cut = index[row["source_inside"]], row["rim"], row["split"]
        assert len(border) == 12 and len(inside) == 3 and len(cut) == 4
        np.testing.assert_array_equal(remap[core[:3]], inside)
        assert not set(rim + moved).intersection(border + inside + cut)
        assert b.hard.intersection(border + inside + cut) == set(border[5:9])
        assert all(sum(j == v for _, j, _ in fresh) == 2 for v in inside)
        assert [int((a.cells == i).sum()) for i in core] == [5, 3, 5, 3]
        assert [int((b.cells == i).sum()) for i in inside] == [4, 4, 4]
        expected[a.cells == core[3]] = inside[1]
        before = oriented_disk_mask(a.faces, inv[border], core, -side)
        after = oriented_disk_mask(b.faces, border, inside, -side)
        assert before.sum() == 18 and after.sum() == 16
        np.testing.assert_array_equal(before, np.isin(a.faces, core).any(1))
        np.testing.assert_array_equal(after, np.isin(b.faces, inside).any(1))
        from_cut = oriented_disk_mask(a.faces, inv[cut], [], -side)
        to_cut = oriented_disk_mask(b.faces, cut, [], -side)
        assert from_cut.sum() == to_cut.sum() == 2
        assert set.intersection(*map(set, a.faces[from_cut])) == set(inv[cut[::2]])
        assert set.intersection(*map(set, b.faces[to_cut])) == set(cut[1::2])
        assert np.isin(b.cells, cut).all(1).sum() == 1
        data = match_panel(a, b, before, after, inv, row)
        data["cut_lateral_mm"] = match_panel(a, b, from_cut, to_cut, inv, row, True)
        details.append(data)
        outside[0][before | from_cut] = outside[1][after | to_cut] = False
        moved.extend(inside)
        rim.extend(border + cut)
    rows = expected[np.array([len(set(q)) == 4 for q in expected])]
    np.testing.assert_array_equal(rows, b.cells)
    x, y = outside
    np.testing.assert_array_equal(remap[a.faces[x]], b.faces[y])
    np.testing.assert_array_equal(a.keys[x], b.keys[y])
    np.testing.assert_array_equal(a.tags[x], b.tags[y])
    np.testing.assert_array_equal(a.moves[1:, inv], b.moves[1:])
    change = norm(a.moves[0, inv] - b.moves[0])
    shift = norm(a.points[inv] - b.points)
    np.testing.assert_array_equal(np.flatnonzero(change), sorted(moved))
    np.testing.assert_array_equal(np.flatnonzero(shift), sorted(moved))
    assert change.max() < 0.012 and shift.max() < 1.4
    edge = np.isin(b.faces[y], rim)
    delta = abs(a.light[x] - b.light[y])
    assert not delta[~edge].any()
    rest = float(delta[edge, :3].max())
    motion = float(delta[edge, 3:].max())
    assert rest < 0.0003 and motion < 0.006
    # Earlier receipts refer to their actual parent exports, not the
    # survivor IDs. Only the dense-to-final map is composed for the NPZ.
    mapping = index.copy()
    mapping[index >= 0] = remap[index[index >= 0]]
    return mapping, {
        "parent_sha256": a.sha256,
        "retired_parent": drop.tolist(),
        "moved": sorted(moved),
        "max_rest_mm": float(shift.max()),
        "max_speech_change_mm": float(change.max()),
        "outside_triangles": int(x.sum()),
        "rim_normal_error": rest,
        "rim_morph_normal_error": motion,
        "preserved_stations": len(a.paths),
        "unpaired_skin_triangles": len(trace(b)),
        "skin_triangles": len(b.skin),
        "panels": details,
    }
