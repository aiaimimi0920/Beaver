"""Reconstruct the chin contraction and both atlas sectors from native exports."""

from itertools import pairwise

import numpy as np
from disk_audit import boundary, oriented_disk_mask
from temple_audit import interpolate, norm


def chin_fields(d, mask, chain, side):
    faces, tag = d.faces[mask], d.tags[mask]
    assert set(tag) == {1, 2} and not d.moves[1:, faces].any()
    face, back = [boundary(faces[tag == k, ::side]) for k in (1, 2)]
    assert face.intersection((j, i) for i, j in back) == set(pairwise(chain))
    uv = d.keys[mask, :, 3:9]
    field = np.zeros((len(d.points), 6))
    field[faces] = uv
    np.testing.assert_array_equal(field[faces], uv)
    np.testing.assert_array_equal(
        uv[..., 4:], uv[0, 0, 4:] + np.zeros_like(uv[..., 4:])
    )
    derivative = np.diff(uv[..., :2], axis=1).swapaxes(1, 2)
    area = np.linalg.det(derivative) * np.where(tag == 1, side, -side)
    assert area.min() > 1e-5
    basis = np.diff(d.points[faces], axis=1).swapaxes(1, 2)
    scale = np.linalg.svd(
        derivative @ np.linalg.inv(np.linalg.qr(basis)[1]), compute_uv=False
    )
    normals = np.zeros((3, len(d.points), 3))
    light = d.light[mask, :, :3]
    for k in (1, 2):
        ids = faces[tag == k]
        normals[k, ids] = light[tag == k]
        np.testing.assert_allclose(
            normals[k, ids], light[tag == k], atol=0.00015, rtol=0
        )
    a, b = normals[1:, chain]
    angles = np.degrees(np.arctan2(norm(np.cross(a, b)), (a * b).sum(1)))
    assert (angles[:3] > 0.35).all() and (angles[3:] < 0.01).all()
    return (
        field,
        normals,
        {
            "split_deg": angles[:3].tolist(),
            "min_signed_uv": float(area.min()),
            "max_uv_ratio": float((scale[:, 0] / scale[:, 1]).max()),
        },
    )


def compare_panel(a, b, inv, core, row):
    side, rim, inner = row["side"], np.array(row["rim"]), np.array(row["inside"])
    prior = oriented_disk_mask(a.faces, inv[rim], core, side)
    final = oriented_disk_mask(b.faces, rim, inner, side)
    for d, mask, ids, counts in (
        (a, prior, core, [16, 23]),
        (b, final, inner, [10, 19]),
    ):
        np.testing.assert_array_equal(np.isin(d.faces, ids).any(1), mask)
        np.testing.assert_array_equal(np.bincount(d.tags[mask]), [0, *counts])
        assert not d.hard.intersection(d.faces[mask].flat)
        for t in (0, 0.5, 1):
            posed = d.points + t * d.moves[0]
            assert (np.linalg.det(np.diff(posed[d.faces[mask], :2], axis=1)) < -1).all()
    old_chain = np.r_[inv[rim[0]], core[[0, 1, 4, 11, 13, 6]], inv[rim[8]]]
    new_chain = np.r_[rim[0], inner[[0, 1, 4, 6]], rim[8]]
    first, light, prev = chin_fields(a, prior, old_chain, side)
    last, result, now = chin_fields(b, final, new_chain, side)
    assert now["max_uv_ratio"] < min(20, prev["max_uv_ratio"])
    np.testing.assert_array_equal(first[inv[rim]], last[rim])
    np.testing.assert_allclose(light[:, inv[rim]], result[:, rim], atol=0.0003, rtol=0)
    x, y, z = b.points[inner].T
    atlas = np.column_stack((0.5 + x / 235, 1 - (z + 21 - 1500) / 310))
    np.testing.assert_allclose(atlas, last[inner, 2:4], atol=1e-7, rtol=0)
    source = a.faces[prior]
    values = np.concatenate(
        (a.points[source, 2:3], a.moves[0, source], a.light[prior, :, :3]), axis=2
    )
    expected = interpolate(a.points[source, :2], np.column_stack((x, y)), values)
    depth = expected[:, 0] - z
    error = norm(expected[:, 1:4] - b.moves[0, inner])
    assert depth.min() > 0 and depth.max() < 0.14 and error.max() < 0.00014
    # Only the two split samples must follow the fold instead of the XY
    # projection. Recover their common edge parameters on both lighting fans.
    angles = []
    for tag in (1, 2):
        raw = light[tag, core[[0, 1, 4]]]
        curve = raw[:2] + np.array([[0.58], [0.80]]) * np.diff(raw, axis=0)
        goal = np.vstack((curve, expected[2:, 4:]))
        lit = result[tag, inner]
        valid = norm(lit) > 0.9
        r, s = goal[valid], lit[valid]
        angles.extend(np.degrees(np.arctan2(norm(np.cross(r, s)), (r * s).sum(1))))
    assert max(angles) < 0.025, max(angles)
    return (
        prior,
        final,
        {
            "side": side,
            "before": prev,
            "after": now,
            "max_depth_mm": float(depth.max()),
            "max_key_error_mm": float(error.max()),
            "max_normal_deg": float(max(angles)),
        },
    )


def check_sole(a, b, index, trace):
    old, new = [d.source["surface_crown"] for d in (a, b)]
    assert a.source["surface_bands"] == b.source["surface_bands"]
    assert a.oral == b.oral and a.floor == b.floor and a.sha256 != b.sha256
    assert new.keys() - old.keys() == {"chin_sole"} and old.keys() <= new.keys()
    panels = new["chin_sole"]
    assert [r["side"] for r in panels] == [-1, 1]
    retired = sorted(i for row in panels for i in row["source_inside"][9:])
    assert new["retired"] == sorted(old["retired"] + retired)
    drop = index[retired]
    assert len(set(drop)) == len(drop) == 10 and min(drop) >= 0
    inv = np.delete(np.arange(len(a.points)), drop)
    remap = np.full(len(a.points), -1)
    remap[inv] = np.arange(len(inv))
    assert len(b.points) == len(inv) and len(b.faces) == len(a.faces) - 20
    assert set(remap[list(a.hard)]) == b.hard and -1 not in b.hard
    assert {tuple(remap[list(key)]): value for key, value in a.flags.items()} == b.flags
    unpaired = trace(b)
    assert {frozenset(remap[list(q)]) for q in trace(a)} == unpaired
    assert len(b.cells) == len(a.cells) - 10 and len(b.paths) == len(a.paths) + 4
    assert new["coupled"] == old["coupled"] + 12
    keep = np.ones(len(a.cells), bool)
    expected = remap[a.cells]
    x, y = [np.ones(len(d.faces), bool) for d in (a, b)]
    moved, rims, details = [], [], []
    for row in panels:
        core = index[row["source_inside"]]
        inner, rim = row["inside"], row["rim"]
        assert len(core) == 14 and len(inner) == 9 and len(rim) == 13
        np.testing.assert_array_equal(remap[core[:9]], inner)
        assert not set(moved + rims).intersection(inner + rim)
        assert [int((a.cells == i).sum()) for i in core] == [
            5,
            3,
            4,
            4,
            4,
            5,
            4,
            4,
            4,
            3,
            3,
            3,
            4,
            5,
        ]
        assert [int((b.cells == i).sum()) for i in inner] == [4, 4, 3, 4, 4, 4, 4, 4, 4]
        box = core[[1, 4, 9, 10, 11]]
        removed = np.isin(a.cells, box).any(1)
        assert removed.sum() == 7 and keep[removed].all()
        keep[removed] = False
        expected[a.cells == core[12]] = inner[1]
        expected[a.cells == core[13]] = inner[4]
        extra = np.asarray(inner)[[[1, 2, 3, 4], [4, 5, 0, 1]]]
        np.testing.assert_array_equal(extra, row["cells"])
        prior, final, proof = compare_panel(a, b, inv, core, row)
        x[prior] = y[final] = False
        moved.extend(inner)
        rims.extend(rim)
        details.append(proof)
    wanted = np.vstack((expected[keep], *(r["cells"] for r in panels)))
    assert set(map(tuple, wanted)) == set(map(tuple, b.cells)) and len(wanted) == len(
        b.cells
    )
    np.testing.assert_array_equal(remap[a.faces[x]], b.faces[y])
    np.testing.assert_array_equal(a.keys[x], b.keys[y])
    np.testing.assert_array_equal(a.tags[x], b.tags[y])
    np.testing.assert_array_equal(a.moves[1:, inv], b.moves[1:])
    shift = norm(a.points[inv] - b.points)
    change = norm(a.moves[0, inv] - b.moves[0])
    np.testing.assert_array_equal(np.flatnonzero(shift), sorted(moved))
    assert (
        not set(np.flatnonzero(change)) - set(moved)
        and shift.max() < 3.7
        and change.max() < 0.2
    )
    ring = np.isin(b.faces[y], rims)
    delta = abs(a.light[x] - b.light[y])
    assert not delta[~ring].any()
    rest = float(delta[ring, :3].max())
    motion = float(delta[ring, 3:].max())
    assert rest < 0.0003 and motion < 0.006, (rest, motion)
    mapping = index.copy()
    mapping[index >= 0] = remap[index[index >= 0]]
    return mapping, {
        "parent_sha256": a.sha256,
        "retired_parent": drop.tolist(),
        "moved": sorted(moved),
        "max_rest_mm": float(shift.max()),
        "max_speech_change_mm": float(change.max()),
        "outside_triangles": int(x.sum()),
        "unchanged_flags": len(b.flags),
        "rim_normal_error": rest,
        "rim_morph_normal_error": motion,
        "unpaired_skin_triangles": len(unpaired),
        "skin_triangles": len(b.skin),
        "panels": details,
    }
