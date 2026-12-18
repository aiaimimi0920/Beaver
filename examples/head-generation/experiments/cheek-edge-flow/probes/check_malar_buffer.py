"""Recheck both exported blink keys, including the ring outside the 4 x 2 core."""

import numpy as np
from surface_quality import corner_check


def principal(rest, grid):
    # Use the two bilinear tangents rather than the diagonal basis of the solver.
    def basis(p):
        a, b, c, d = p[grid].transpose(1, 0, 2)
        return np.stack((b - a + c - d, d - a + c - b), axis=-1)

    _, r = np.linalg.qr(basis(rest))
    unit = np.linalg.inv(r)

    def evaluate(p):
        return np.linalg.svd(basis(p) @ unit, compute_uv=False)[:, -1]

    return evaluate


def patch_stats(old, new, orbit):
    # Keep check_mixed_keys usable in Blender without the plotting stack.
    from compare_malar_coupling import compression_meter, vertical_stations
    from compare_orbital_turn import blink_stations, hinges
    from compare_surface_finish import measures
    from compare_surface_insets import neighborhood

    plan = orbit["blink"]
    nodes = np.asarray(plan["buffer"]["nodes"])
    lanes = np.asarray(plan["lanes"])
    assert nodes.shape == (8, 3) and np.unique(nodes).size == 24
    np.testing.assert_array_equal(nodes[2:6, :2], lanes)
    assert not np.isin(nodes, orbit["locked"]).any()
    assert not np.isin(nodes, list(new.hard)).any()
    sign = int(np.sign(new.points[nodes[0, 0], 0]))
    assert (sign * new.points[nodes, 0] > 0).all()
    key = 1 if sign < 0 else 2
    delta = new.moves[key, nodes] - old.moves[key, nodes]
    np.testing.assert_allclose(delta, plan["buffer"]["delta_mm"], atol=0.00013, rtol=0)
    assert (
        np.linalg.norm(delta, axis=-1).max() < 0.1
        and new.moves[key, nodes, 2].min() >= 0
    )

    def local(g):
        return g[np.isin(g, nodes).any(1)]

    cells, rails = local(new.cells), local(new.paths)
    for a, b in ((cells, local(old.cells)), (rails, local(old.paths))):
        assert set(map(tuple, a)) == set(map(tuple, b))
    # Include the outside neighbor of every triangle incident to a moving node.
    adj = np.unique(local(new.faces))
    pairs = neighborhood(new.faces, adj, new.hard)
    pairs = pairs[np.isin(pairs, nodes).any((1, 2))]
    support = np.unique(np.r_[cells.ravel(), rails.ravel(), pairs.ravel()])
    np.testing.assert_array_equal(old.points[support], new.points[support])
    assert not new.moves[3 - key, support].any() and not new.moves[0, nodes].any()
    assert corner_check(new.points, new.moves[key], cells)["uncertified"] == 0
    core = np.isin(cells, lanes).any(1)
    assert len(cells) == 36 and core.sum() == 15
    cross, vertical = blink_stations(orbit), vertical_stations(orbit, rails)
    meter = compression_meter(new.points, cells, lanes)
    stretch = principal(new.points, cells)
    samples = []
    for t in np.arange(1, 17) / 16:
        states = [d.points + t * d.moves[key] for d in (old, new)]
        turn = np.array([measures(v, np.vstack((cross, vertical)))[0] for v in states])
        assert (turn[1] < turn[0]).all()
        limits = np.array([meter(v) for v in states])
        assert (limits[1, :2] > limits[0, :2]).all()
        lengths = np.array([stretch(v) for v in states])
        gain = lengths[1] - lengths[0]
        assert gain[core].min() > 0 and gain[~core].mean() > 0, (sign, t, gain)
        outer = lengths[:, ~core].min(1)
        assert outer[1] >= outer[0] and gain[~core].min() > -0.0015
        a, b = (measures(v, rails) for v in states)
        rms = np.sqrt(np.mean(np.array([a[0], b[0]]) ** 2, axis=1))
        changes = [
            max(b[0] - a[0]),
            max(b[1] / a[1]),
            max(hinges(states[1], pairs) - hinges(states[0], pairs)),
        ]
        assert (
            rms[1] < rms[0] and changes[0] < 1 and changes[1] < 1.04 and changes[2] < 1
        )
        samples.append(
            {
                "blink": float(t),
                "horizontal": turn[:, :4].tolist(),
                "vertical": turn[:, 4:].tolist(),
                "min_edge_stretch_corner": limits.tolist(),
                "core_gain": gain[core].tolist(),
                "outer_gain": gain[~core].tolist(),
                "outer_min": outer.tolist(),
                "turn_rms": rms.tolist(),
                "max_turn_spacing_fold": list(map(float, changes)),
            }
        )
    assert limits[1, 2] > limits[0, 2]
    return (
        key,
        nodes,
        {
            "side": sign,
            "max_mm": float(np.linalg.norm(delta, axis=-1).max()),
            "samples": samples,
        },
    )


def check_buffers(old, new):
    report = []
    allowed = np.zeros((2, len(new.points)), dtype=bool)
    extended = []
    for plan in new.bands["insets"]:
        if "orbit" in plan:
            orbit = plan["orbit"]
            key, nodes, row = patch_stats(old, new, orbit)
            allowed[key - 1, nodes] = True
            halo = orbit["blink"].get("halo")
            if halo:
                # The earlier 36-cell test remains exactly the same. The
                # extended skin has a different baseline outside this stencil.
                extra = np.asarray(halo["nodes"])
                assert extra.shape in ((12,), (14,)) and len(np.unique(extra)) == len(
                    extra
                )
                assert not np.isin(extra, nodes).any()
                assert not (new.hard | set(orbit["locked"])).intersection(extra)
                assert (row["side"] * new.points[extra, 0] > 0).all()
                delta = new.moves[key, extra] - old.moves[key, extra]
                np.testing.assert_allclose(
                    delta, halo["delta_mm"], atol=0.00013, rtol=0
                )
                assert (
                    not new.moves[3 - key, extra].any()
                    and not new.moves[0, extra].any()
                )
                row["halo_max_mm"] = float(np.linalg.norm(delta, axis=1).max())
                assert row["halo_max_mm"] < 0.1 and new.moves[key, extra, 2].min() >= 0
                allowed[key - 1, extra] = True
                extended.append(len(extra))
            report.append(row)
    assert extended in ([], [12, 12], [14, 14])
    assert allowed.sum() == 48 + sum(extended) and len(report) == 2
    count = len(old.points)
    change = new.moves[1:].copy()
    change[:, :count] -= old.moves[1:]
    assert not change[~allowed].any()
    return report


def check_mixed_keys(points, moves, cells):
    """Bound signed corners over independent mouth and blink weights, not just a diagonal."""
    from math import comb

    mouth, left, right = moves
    active = np.any(moves[:, cells] != 0, axis=(2, 3))
    if np.any(active[1] & active[2]):
        raise ValueError("Both blink keys affect the same cell")
    # Each quad therefore sees at most two independent channels. One-
    # dimensional checks also cover the static cells and both blink sides.
    blink = left + right
    for delta in (mouth, blink):
        assert not corner_check(points, delta, cells)["uncertified"]
    both = active[0] & (active[1] | active[2])
    grid = cells[both]
    if not both.any():
        return {"cells": len(cells), "mixed": 0}
    # Position is affine, so the dot between a corner normal and the
    # quad's mean area vector has degree <=4 in each parameter. Recover
    # its tensor-product Bernstein coefficients from 5 x 5 evaluations.
    t = np.linspace(0, 1, 5)
    B = np.stack([comb(4, i) * t**i * (1 - t) ** (4 - i) for i in range(5)], axis=1)
    w = t[:, None, None, None, None]
    pose = points[grid] + w * mouth[grid] + w.swapaxes(0, 1) * blink[grid]
    edge = np.roll(pose, -1, axis=-2) - pose
    area = np.cross(np.roll(edge, 1, axis=-2), edge)
    values = (area * area.mean(-2, keepdims=True)).sum(-1)
    inv = np.linalg.inv(B)
    coeff = np.einsum("ij,kl,jlmn->ikmn", inv, inv, values)
    peak = np.max(abs(values), axis=(0, 1))
    if not (coeff > 1.0e-9 * peak).all():
        raise ValueError("Uncertified mixed mouth/blink quad")
    return {
        "cells": len(cells),
        "mixed": len(grid),
        "min_relative_bound": float((coeff / peak).min()),
    }
