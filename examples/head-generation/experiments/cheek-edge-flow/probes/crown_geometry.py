"""Independent measurements on static crown triangles, not solver guide samples."""

from itertools import pairwise

import numpy as np
from compare_orbital_turn import hinges
from compare_surface_finish import clearance, measures
from compare_surface_insets import neighborhood
from disk_audit import boundary, oriented_disk_mask
from mouth_audit import norm, patch_distance
from physical_turn import arc_turns
from profile_projection import front_depth


def rim_hinges(d, mask, rim, side):
    """Measure actual neighbours on the final two-sided mesh, even at the midline."""
    assert len(rim) == 64
    edge = {}
    for k in np.flatnonzero(np.isin(d.faces, rim).sum(1) >= 2):
        face = d.faces[k]
        for i, j in pairwise([*face, face[0]]):
            if i in rim and j in rim:
                assert (i, j) not in edge
                edge[i, j] = k
    pairs = []
    for k, (u, v) in enumerate(pairwise([*rim, rim[0]])):
        i, j = (u, v) if side == 1 else (v, u)
        a = edge[i, j]
        assert mask[a] and d.tags[a] == 1
        if 32 <= k < 54:
            assert (j, i) not in edge, "Closed the open crown"
            continue
        assert (i in d.hard and j in d.hard) == (k >= 22)
        b = edge[j, i]
        assert not mask[b] and d.tags[b] == 1
        pairs.append([a, b])
    angles = hinges(d.points, d.faces[pairs])
    return {
        "brow_hinges_deg": angles[:22].tolist(),
        "outer_hinges_deg": angles[22:32].tolist(),
        "center_hinges_deg": angles[32:].tolist(),
    }


def sector(d, rim, inside, side):
    ids = np.r_[rim, inside]
    mask = oriented_disk_mask(d.faces, rim, inside, side)
    assert np.all(d.tags[mask] == 1)
    assert not np.isin(d.faces[~mask], inside).any()
    assert not d.moves[:, ids].any()
    assert d.points[ids, 2].min() > 1660 and not d.hard.intersection(inside)
    tri = d.faces[mask]
    cells = d.cells[np.isin(d.cells, ids).all(1)]
    paths = d.paths[np.isin(d.paths, inside).any(1)]
    assert len(tri) == 2 * len(inside) + len(rim) - 2
    border = boundary(tri)
    assert len(border) == len(rim) == len(set(rim))
    assert {i for i, j in border} == set(rim)
    edges = d.points[tri] - d.points[np.roll(tri, 1, 1)]
    unit = edges / norm(edges)[:, :, None]
    angle = np.degrees(np.arccos((-unit * np.roll(unit, 1, 1)).sum(-1).clip(-1, 1)))
    turn, ratio = measures(d.points, paths)
    pair = neighborhood(tri, ids, d.hard)
    jump = hinges(d.points, pair)
    width = norm(d.points[cells] - d.points[np.roll(cells, 1, 1)])
    length = norm(edges)
    stats = {
        "triangles": len(tri),
        "cells": len(cells),
        "stations": len(paths),
        "unpaired": len(tri) - 2 * len(cells),
        "min_max_triangle_angle": [float(angle.min()), float(angle.max())],
        "p90_peak_triangle_ratio": np.percentile(
            length.max(1) / length.min(1), [90, 100]
        ).tolist(),
        "p90_peak_quad_ratio": np.percentile(
            width.max(1) / width.min(1), [90, 100]
        ).tolist(),
        "min_quad_corner_sine": float(clearance(d.points, cells).min()),
        "p50_p90_peak_turn": np.percentile(turn, [50, 90, 100]).tolist(),
        "p90_peak_spacing": np.percentile(ratio, [90, 100]).tolist(),
        "p90_peak_hinge": np.percentile(jump, [90, 100]).tolist(),
        **rim_hinges(d, mask, rim, side),
    }
    return mask, border, stats


def check_winding(layers, side):
    """The authored main atlas mirrors across X. The face projection does not."""
    det = np.linalg.det((layers[:, 1:] - layers[:, :1]).swapaxes(1, 2))
    assert (side * det[:, 0] > 1e-10).all()
    assert (det[:, 1] < -1e-10).all()
    assert not det[:, 2].any()


def projected_maps(before, after, a, b, rim, inside, inv, side):
    """Recover the source sample independently from the final exported ray."""
    uv, normals = [], []
    for d, mask in ((before, a), (after, b)):
        faces = d.faces[mask]
        layers = d.channels[mask, :, 3:9].reshape(-1, 3, 3, 2)
        field = np.zeros((len(d.points), 3, 2))
        field[faces] = layers
        np.testing.assert_array_equal(field[faces], layers)
        check_winding(layers, side)
        uv.append(field)
        shading = np.zeros_like(d.points)
        shading[faces] = d.light[mask, :, :3]
        np.testing.assert_allclose(
            shading[faces], d.light[mask, :, :3], atol=0.00015, rtol=0
        )
        normals.append(shading)
    np.testing.assert_array_equal(uv[0][inv[rim]], uv[1][rim])
    origin = np.array([0.0, 10.0, 1650.0])
    old = before.faces[a]
    mat = before.points[old] - origin
    rays = after.points[inside] - origin
    coeff = np.linalg.solve(
        mat.transpose(0, 2, 1), np.broadcast_to(rays.T, (len(old), 3, len(inside)))
    )
    use = coeff.min(1).argmax(0)
    weights = coeff[use, :, np.arange(len(use))]
    weights /= weights.sum(1, keepdims=True)
    assert weights.min() > -1.0e-6
    used = old[use]
    sample = np.einsum("ni,nijk->njk", weights, uv[0][used])
    x, _, z = after.points[inside].T
    sample[:, 1] = np.column_stack((0.5 + x / 235, 1 - (z + 21 - 1500) / 310)).clip(
        0, 1
    )
    error = abs(sample - uv[1][inside]).max(axis=(0, 2))
    assert error.max() < 5e-7, error
    source = np.einsum("ni,nij->nj", weights, normals[0][used])
    result = normals[1][inside]
    turn = np.degrees(
        np.arctan2(norm(np.cross(source, result)), (source * result).sum(1))
    )
    assert turn.max() < 0.025, turn.max()
    return {"max_uv_error": error.tolist(), "max_normal_deg": float(turn.max())}


def sections(d, side):
    """Same millimetre sections, no rescaling by vertex or row count."""
    samples = []
    for z, stop in [
        (1676, 75),
        (1688, 75),
        (1700, 72),
        (1712, 65),
        (1724, 57),
        (1736, 45),
        (1748, 33),
    ]:
        x = side * np.arange(0.0, stop + 0.1, 0.25)
        depth = front_depth(d.points, d.faces, x, np.array([float(z)]))[:, 0]
        line = np.column_stack((x, depth, np.full_like(x, z)))
        turns = arc_turns(line, np.arange(len(x))[None], (6, 12))[0]
        samples.append({"z": z, "extent": stop, "peak_6_12mm": turns.tolist()})
    return samples


def compare_sector(before, after, plan, inv):
    rails = np.asarray(plan["rails"])
    rim = np.asarray(plan["rim"])
    inside = rails[:, 1:-1].ravel()
    original = np.asarray(plan["source_inside"])
    assert rails.shape == (9, 15) and len(set(inside)) == 117
    assert len(original) == len(set(original)) == 186
    side = plan["side"]
    a, old_edges, old = sector(before, inv[rim], original, side)
    b, new_edges, new = sector(after, rim, inside, side)
    assert {(inv[i], inv[j]) for i, j in new_edges} == old_edges
    assert (old["cells"], old["unpaired"]) == (201, 32)
    assert (new["cells"], new["unpaired"]) == (140, 16)
    assert new["min_quad_corner_sine"] > 0.76
    assert new["min_max_triangle_angle"][0] >= old["min_max_triangle_angle"][0]
    assert new["p90_peak_quad_ratio"][0] < old["p90_peak_quad_ratio"][0]
    assert new["p90_peak_triangle_ratio"][0] < old["p90_peak_triangle_ratio"][0]
    assert max(new["brow_hinges_deg"]) < max(old["brow_hinges_deg"])
    assert np.max(np.subtract(new["brow_hinges_deg"], old["brow_hinges_deg"])) < 2
    for key in ("outer_hinges_deg", "center_hinges_deg"):
        assert max(new[key]) <= max(old[key]), (key, old[key], new[key])
        assert np.max(np.subtract(new[key], old[key])) < 1, (key, old[key], new[key])
    for key in ("p50_p90_peak_turn", "p90_peak_hinge"):
        assert new[key][-1] < old[key][-1], (key, old, new)
    original_tri = before.points[before.faces[a]]
    target_tri = after.points[after.faces[b]]
    distances = [
        patch_distance(x, y)
        for x, y in [(original_tri, target_tri), (target_tri, original_tri)]
    ]
    assert np.max(distances) < 0.41, distances
    rise = np.diff(after.points[rails, 2], axis=1).max()
    assert rise < 0.04
    cuts = [sections(d, side) for d in (before, after)]
    peaks = np.asarray([[s["peak_6_12mm"] for s in group] for group in cuts])
    assert np.max(peaks[1] - peaks[0]) < 3 and peaks[1].max() < peaks[0].max()
    evidence = {
        "side": side,
        "before": old,
        "after": new,
        "max_row_rise_mm": float(rise),
        "bidirectional_sample_p90_max_mm": distances,
        "transfer": projected_maps(before, after, a, b, rim, inside, inv, side),
        "sections": cuts,
    }
    return a, b, evidence
