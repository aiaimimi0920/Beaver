"""Audit both exported blink keys at 16 nonzero weights; never infer a pole crossing."""

import numpy as np
from compare_malar_coupling import compression_meter, vertical_stations
from compare_orbital_turn import blink_stations, hinges
from compare_surface_finish import measures
from compare_surface_insets import neighborhood
from mouth_audit import frames, norm
from quad_projection import camera, draw_surface, sheet


def orbit_for(data, side):
    (orbit,) = [
        p["orbit"]
        for p in data.bands["insets"]
        if "orbit" in p and data.points[p["orbit"]["strip"][0][0], 0] * side > 0
    ]
    return orbit


def blink_side(before, after, side, *, balanced=False):
    key = 1 if side < 0 else 2
    orbit = orbit_for(after, side)
    fit = orbit["blink"]
    old = orbit_for(before, side)["blink"]["buffer"]
    lanes = np.asarray(fit["lanes"])
    nodes = np.asarray(fit["buffer"]["nodes"])
    np.testing.assert_array_equal(nodes, old["nodes"])
    halo = fit["halo"]
    if balanced:
        prior = orbit_for(before, side)["blink"]["halo"]
        np.testing.assert_array_equal(prior["nodes"], halo["nodes"])
        np.testing.assert_array_equal(prior["prior_mm"], halo["prior_mm"])
    else:
        np.testing.assert_allclose(
            halo["prior_mm"], old["delta_mm"], rtol=0, atol=0.000001
        )
    patch = np.r_[nodes.ravel(), halo["nodes"]]
    upper = np.asarray(orbit["strip"])[-6, 2:]
    # Always include the two contact-adjacent endpoints that were released
    # in the first experiment, even when both are now held at the old key.
    scope = np.union1d(patch, upper)
    assert len(np.unique(patch)) == len(patch) == 36 and not np.isin(upper, patch).any()
    assert len(scope) == 38 and not (set(orbit["locked"]) | after.hard).intersection(
        scope
    )
    assert (side * after.points[scope, 0] > 0).all()
    # Later temple and preauricular charts append static slots. An older
    # support export must still contain the entire measured stencil.
    n = len(before.points)
    assert n <= len(after.points) and not after.moves[key, n:].any()
    delta = after.moves[key, :n] - before.moves[key]
    changed = np.flatnonzero(norm(delta) > 0)
    assert len(changed) and set(changed) <= set(patch)
    assert not after.moves[[0, 3 - key]][:, scope].any()
    assert after.moves[key, patch, 2].min() >= 0

    def incident(grid):
        return grid[np.isin(grid, scope).any(1)]

    cells, rails = incident(after.cells), incident(after.paths)
    pairs = neighborhood(after.faces, np.unique(incident(after.faces)), after.hard)
    pairs = pairs[np.isin(pairs, scope).any((1, 2))]
    assert (len(cells), len(rails), len(pairs)) == (51, 93, 169)
    support = np.unique(np.r_[cells.ravel(), rails.ravel(), pairs.ravel()])
    assert support.max() < n
    np.testing.assert_array_equal(before.points[support], after.points[support])
    target = np.vstack((blink_stations(orbit), vertical_stations(orbit, rails)))
    assert {(min(a, c), b, max(a, c)) for a, b, c in target} <= set(map(tuple, rails))
    core = np.isin(cells, lanes).any(1)
    near = np.isin(cells, nodes).any(1)
    groups = {"core": core, "support": near & ~core, "fringe": ~near}
    assert [int(mask.sum()) for mask in groups.values()] == [15, 21, 15]
    np.testing.assert_array_equal(before.moves[key, upper], after.moves[key, upper])
    meter = compression_meter(after.points, cells, lanes)
    # Independent QR/SVD of bilinear partials at the center AND each corner.
    inverse = np.linalg.inv(np.linalg.qr(frames(after.points, cells))[1])
    active = np.isin(cells, scope)
    live = active | np.roll(active, 1, 1) | np.roll(active, -1, 1)
    samples = []
    for t in np.arange(1, 17) / 16:
        states = [d.points + t * d.moves[key] for d in (before, after)]
        turn = np.array([measures(p, target)[0] for p in states])
        assert (turn[1] < turn[0]).all()
        limits = np.array([meter(p) for p in states])
        assert (limits[1, :2] > limits[0, :2]).all()
        principal = np.stack(
            [
                np.linalg.svd(frames(p, cells) @ inverse, compute_uv=False)
                for p in states
            ]
        )
        sigma = principal[..., -1]
        peak = principal[..., 0].max((1, 2))
        peak_center = principal[:, :, 0, 0].max(1)
        center, tips = sigma[:, :, 0], sigma[:, :, 1:]
        gain = center[1] - center[0]
        tip_gain = tips[1] - tips[0]
        strata = {}
        for name, mask in groups.items():
            inside = live & mask[:, None]
            low = center[:, mask].min(1)
            low_tip = tips[:, inside].min(1)
            assert gain[mask].mean() > 0 and gain[mask].min() > -0.001
            assert tip_gain[inside].mean() > 0 and tip_gain[inside].min() > -0.003
            assert low[1] >= low[0] and low_tip[1] >= low_tip[0], (
                side,
                t,
                name,
                low,
                low_tip,
            )
            strata[name] = {
                "center_min": low.tolist(),
                "center_gain": gain[mask].tolist(),
                "all_corner_min": tips[:, mask].min((1, 2)).tolist(),
                "incident_corner_min": low_tip.tolist(),
                "corner_gain": tip_gain[mask].tolist(),
            }
        if balanced:
            assert peak[1] < peak[0] and peak_center[1] < peak_center[0]
            assert gain.min() > -0.00065 and tip_gain.min() > -0.001
            assert limits[1, 2] > limits[0, 2]
        else:
            assert gain[core].min() > 0
            assert tip_gain[core].min() > -0.00012 and (tip_gain[core] > 0).sum() >= 55
        # A missing contact point must not masquerade as an improvement of
        # the weakest cell. Test the actual triangles' key, not fitted offsets.
        if t == 1:
            masked = (center[0] < 0.80) & (np.isin(cells, patch).sum(1) == 1)
            endpoint = np.intersect1d(cells[masked], patch)
            assert len(endpoint) == 1 and not np.isin(endpoint, changed).any()
        angle, ratio = np.array([measures(p, rails) for p in states]).transpose(1, 0, 2)
        rms = np.sqrt((angle**2).mean(1))
        changes = [
            np.max(angle[1] - angle[0]),
            np.max(ratio[1] / ratio[0]),
            np.max(hinges(states[1], pairs) - hinges(states[0], pairs)),
        ]
        assert (
            rms[1] < rms[0] and changes[0] < 1 and changes[1] < 1.04 and changes[2] < 1
        )
        if balanced:
            assert changes[0] < 0.35 and changes[1] < 1.01 and changes[2] < 0.45
        samples.append(
            {
                "blink": float(t),
                "horizontal": turn[:, :4].tolist(),
                "vertical": turn[:, 4:].tolist(),
                "min_edge_center_sine": limits.tolist(),
                "turn_rms": rms.tolist(),
                "max_turn_ratio_fold": list(map(float, changes)),
                "peak_stretch": peak.tolist(),
                "peak_center_stretch": peak_center.tolist(),
                "zones": strata,
            }
        )
    return {
        "side": side,
        "changed": len(changed),
        "samples": samples,
        "peak_mm": float(norm(delta).max()),
        "cells": cells.tolist(),
        "crossings": target.tolist(),
        "hinges": len(pairs),
        "stations": len(rails),
    }


def blink_plate(before, after, result, dst):
    target = np.array(result["crossings"])
    panels = []
    center = np.asarray(orbit_for(after, -1)["blink"]["lanes"])
    x, y = camera(before.points, (26, 0, 1, 0, 0), 1)[center, :2].mean((0, 1)) - 0.5
    for sample in (None, result["samples"][7], result["samples"][-1]):
        t = 0 if sample is None else sample["blink"]
        for d, name in ((before, "支撑排"), (after, "协同精修")):
            p = d.points + t * d.moves[1]
            turns = measures(p, target)[0]
            text = f"{name}　闭眼{t:.0%}　横{turns[:4].max():.2f}°　纵{turns[4:].max():.2f}°"
            pic = draw_surface(
                p,
                d.faces,
                d.cells,
                (26, 0, 0.155, x, -y + 0.01),
                560,
                rails=target[:4],
                posts=target[4:],
            )
            panels.append((text, pic))
    sheet(
        panels,
        2,
        "下眼睑外侧至颧骨　/　双向变形",
        "同一机位、真实位移。红线沿眼眶，黄线从眼睑走向颧骨；数字为各方向在该姿态的最大转角。",
    ).save(dst)
