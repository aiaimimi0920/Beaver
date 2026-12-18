"""Measure the brow disks on actual export triangles, including the previous rim."""

import json
from collections import Counter

import numpy as np
from brow_audit import bank
from check_malar_buffer import check_mixed_keys
from compare_orbital_turn import hinges
from compare_surface_finish import clearance, measures
from compare_surface_insets import neighborhood
from crown_geometry import projected_maps, sections, sector
from mouth_audit import norm
from orbital_motion import blink_field
from quad_projection import camera, draw_surface, sheet
from surface_overlay import edges, track_bound
from verify_jaw_envelope import inputs
from verify_jaw_spacing import complete_panel
from verify_malar_step import triangle_angles


def overlay(a, b, triangles, side):
    # The patch is static including its boundary. Assign unused suffix
    # entries arbitrary finite values; only indexed triangles contribute.
    ids = np.unique(np.vstack(triangles))
    old = b.points[ids].copy()
    keep = ids < len(a.points)
    old[keep] = a.points[ids[keep]]
    for d, tri in zip((a, b), triangles, strict=True):
        assert not d.moves[:, np.unique(tri)].any()
    local = [np.searchsorted(ids, tri) for tri in triangles]
    (x, outer), (y, ring) = map(edges, local)
    np.testing.assert_array_equal(outer, ring)
    u, v = np.array([[side * 0.959, 0.284, 0], [0, 0, 1.0]])
    ray = np.cross(u, v)
    frame = np.stack((u, v, ray / norm(ray)))
    still = np.zeros_like(old)
    proof = track_bound(old, b.points[ids], still, still, local, (x, y), ring, frame, 1)
    assert proof["between_mm"] == 0 and proof["continuous_upper_mm"] < 0.33, proof
    return proof


def bends(d, paths):
    turn, pitch = measures(d.points, paths)
    return {
        "count": len(paths),
        "turn_rms_deg": float(np.sqrt(np.mean(turn**2))),
        "turn_p90_peak_deg": np.percentile(turn, [90, 100]).tolist(),
        "pitch_log_rms": float(np.sqrt(np.mean(np.log(pitch) ** 2))),
        "pitch_p90_peak": np.percentile(pitch, [90, 100]).tolist(),
    }


def local(d, ids, mask):
    def aspect(f):
        length = norm(d.points[f] - d.points[np.roll(f, 1, 1)])
        return float((length.max(1) / length.min(1)).max())

    faces = d.faces[mask]
    cells = d.cells[np.isin(d.cells, ids).any(1)]
    turns = d.paths[np.isin(d.paths, ids).any(1)]
    angles = triangle_angles(d.points, faces)
    jump = hinges(d.points, neighborhood(d.faces, np.unique(faces), d.hard))
    return {
        "cells": len(cells),
        "faces": len(faces),
        "min_sine": float(clearance(d.points, cells).min()),
        "quad_ratio": aspect(cells),
        "triangle_ratio": aspect(faces),
        "triangle_degrees": [float(angles.min()), float(angles.max())],
        "hinge_rms_deg": float(np.sqrt(np.mean(jump**2))),
        "hinge_p90_peak_deg": np.percentile(jump, [90, 100]).tolist(),
        **bends(d, turns),
    }, set(map(tuple, turns))


def compare(a, b, k):
    crown = b.source["surface_crown"]
    plan = crown["brow_flow"]["panels"][k]
    side, ids = plan["side"], plan["active"]
    before, after, ring = bank(a, b, k, Counter(b.cells.ravel()))
    old, removed = local(a, ids, before)
    new, added = local(b, ids, after)
    assert (old["cells"], new["cells"]) == (84, 100)
    shared = np.array(sorted(removed & added))
    assert (len(removed), len(added), len(shared)) == (137, 172, 117)
    common = [bends(d, shared) for d in (a, b)]
    assert common[1]["turn_rms_deg"] < common[0]["turn_rms_deg"]
    assert common[1]["turn_p90_peak_deg"][-1] < 12.6
    assert new["turn_p90_peak_deg"][-1] < 15 < old["turn_p90_peak_deg"][-1]
    assert new["pitch_p90_peak"][-1] < old["pitch_p90_peak"][-1]
    assert new["pitch_log_rms"] < 0.18 and new["min_sine"] > 0.76
    for name in ("quad_ratio", "triangle_ratio", "hinge_rms_deg"):
        assert new[name] < old[name], (name, new[name])
    assert new["hinge_p90_peak_deg"][-1] <= old["hinge_p90_peak_deg"][-1]
    assert new["triangle_degrees"][0] > old["triangle_degrees"][0]
    assert new["triangle_degrees"][1] < 105
    transfer = projected_maps(
        a, b, before, after, np.array(sorted(ring)), ids, np.arange(len(a.points)), side
    )
    parent = crown["panels"][k]
    rim, rails = np.array(parent["rim"]), np.array(parent["rails"])
    inside = rails[:, 1:-1].ravel()
    _, left, s0 = sector(a, rim, inside, side)
    _, right, s1 = sector(b, rim, np.r_[inside, plan["appended"]], side)
    assert left == right
    assert (s0["cells"], s0["unpaired"]) == (140, 16)
    assert (s1["cells"], s1["unpaired"]) == (156, 8)
    assert s1["min_quad_corner_sine"] > 0.76
    for name in ("brow_hinges_deg", "outer_hinges_deg", "center_hinges_deg"):
        assert max(s1[name]) - max(s0[name]) < 0.5
    # Only the six unbroken rows are horizontal parallels. Measure all
    # four reducing rows as well; do not score them as a rectangular grid.
    rise = float(np.diff(b.points[rails[3:], 2], axis=1).max())
    assert rise < 0.04
    levels = [float(np.diff(b.points[row, 2]).max()) for row in plan["rows"][:4]]
    assert max(levels) < 2.2
    cuts = [sections(d, side) for d in (a, b)]
    peaks = np.asarray([[s["peak_6_12mm"] for s in group] for group in cuts])
    assert np.max(peaks[1] - peaks[0]) < 1 and peaks[1].max() <= peaks[0].max()
    # Protect the adjoining arch, including its non-incident half cells
    # and their far-side neighbours, through the complete blink.
    arch = crown["temple_arch"][k]["active"]
    x, y = [complete_panel(blink_field(d, k + 1), arch) for d in (a, b)]
    np.testing.assert_allclose(x["samples"], y["samples"], rtol=0, atol=1e-10)
    return {
        "side": side,
        "local": [old, new],
        "shared": common,
        "transfer": transfer,
        "sector": [s0, s1],
        "horizontal_rise_mm": rise,
        "transition_rise_mm": levels,
        "surface": overlay(a, b, (a.faces[before], b.faces[after]), side),
        "sections": cuts,
        "arch_samples": len(x["samples"]),
    }


def plate(a, b, stats, path):
    pictures = []
    field = b.source["surface_crown"]["brow_flow"]["panels"][1]
    for yaw, pitch in ((0, 0), (-38, 9)):
        screen = camera(a.points, (yaw, pitch, 1, 0, 0), 1)[field["rows"][4], :2]
        x, y = screen.mean(0) - 0.5
        for d, name, r in zip(
            (a, b), ("原版", "错层汇流"), stats["local"], strict=True
        ):
            faces = d.faces[np.isin(d.tags, (1, 2))]
            spec = (yaw, pitch, 0.43, x, -y - 0.045)
            image = draw_surface(d.points, faces, d.cells, spec, 700, unpaired=True)
            peak = r["turn_p90_peak_deg"][-1]
            pictures.append(
                (f"{name}　/　{r['cells']} 格　最大连续转角 {peak:.2f}°", image)
            )
    sheet(
        pictures,
        2,
        "眉上至前额　/　把四处收束分散到四层",
        "同一机位；已配格处隐藏导出对角线，未配三角保留原边。统计包含眉下两排支撑，转角按三维原边计算。",
    ).save(path)


def main():
    a, b, out = inputs("brow_flow")
    np.testing.assert_array_equal(a.index, b.index)
    sides = [compare(a, b, k) for k in range(2)]
    result = {
        "sha256": [a.sha256, b.sha256],
        "sides": sides,
        "mixed_keys": check_mixed_keys(b.points, b.moves, b.cells),
    }
    plate(a, b, sides[1], out.with_suffix(".png"))
    with out.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    for r in sides:
        print("BROW_FLOW", r["side"], r["surface"], r["transfer"])


if __name__ == "__main__":
    main()
