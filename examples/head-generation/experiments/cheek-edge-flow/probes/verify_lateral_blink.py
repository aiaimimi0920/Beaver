"""Compare the outer eyelid and its cheek landing on an unchanged exported chart."""

import json

import numpy as np
from check_malar_buffer import check_mixed_keys
from compare_malar_coupling import compression_meter
from mouth_audit import check_uv
from orbital_audit import lateral_bank, orbital_banks
from orbital_motion import blink_field, mixed_drift, rates
from plot_finished_face import detail
from quad_projection import draw_surface, sheet
from swept_clearance import skin_clearance
from verify_cheek_course import COLUMNS, inspect
from verify_jaw_envelope import STEPS, inputs, paired
from verify_lid_sweep import skin_pairs
from verify_malar_weave import retained


def regional_checks(x, y, charts, temporal):
    """Include both the directly displaced triangles and their fixed quad partners."""
    groups = {}
    for label, ids, cells, paths, triangles, folds, full in charts:
        near = paired(x, y, ids, (cells, paths, triangles, folds), method=inspect)
        complete = paired(x, y, ids, (cells, paths, 2 * cells, full))
        result = {"incident": near, "complete": complete}
        if label in temporal:
            result["rates"] = rates(x, y, ids, (paths, folds))
        groups[label] = result
    return groups


def patches(x, y, row, key):
    crown = x.source["surface_crown"]
    step = crown["malar_step"]["panels"][key - 1]["cells"]
    woven = crown["malar_weave"]["panels"][key - 1]["active"]
    charts = (
        ("core", row["lanes"], 15, 28, 28, 49, 53),
        ("lateral", row["lateral"], 40, 77, 79, 132, 134),
        ("contact_support", np.asarray(row["lateral"])[:, 0], 20, 38, 38, 68, 72),
        ("weave", woven, 42, 74, 78, 129, 141),
        ("step", step, 17, 21, 32, 55, 61),
        ("sweep", row["sweep"], 73, 143, 142, 239, 247),
        ("both_banks", row["active"], 92, 179, 181, 301, 307),
    )
    return regional_checks(x, y, charts, {"lateral", "core", "weave"})


def motion(x, y, row):
    gauges = [compression_meter(d.points, d.cells, row["lanes"]) for d in (x, y)]
    strain = np.stack(
        [
            [gauge(d.points + t * d.moves[0]) for t in STEPS]
            for d, gauge in zip((x, y), gauges, strict=True)
        ]
    )
    assert (strain[1, 1:] > strain[0, 1:]).all(), (strain[1] - strain[0]).min(0)
    tracks = retained(x, y, row, history=True)
    assert max(tracks["max_change_deg"]) < 0
    # 12 crossings, nine six-point column peaks, then three independent
    # rows at four physical spans. Never average away the third row.
    sample = np.asarray(tracks["samples_deg"])
    columns = sample[:, :, 12:21].max(2)
    across = sample[:, :, 21:33].reshape(2, len(STEPS), 3, 4)[..., -1]
    assert (columns[1] < columns[0] - 0.5).all()
    assert (across[1, 32:, :2] < across[0, 32:, :2] - 1).all()
    assert across[1, -1].max() < across[0, -1].max() - 2
    return {
        "edge_center_sine": strain.tolist(),
        "column_peak_deg": columns.tolist(),
        "rows_8mm_deg": across.tolist(),
        "tracks": tracks,
    }


def compare(a, b, key):
    side = 2 * key - 3
    row = orbital_banks(a, a.index, side)
    assert row == orbital_banks(b, b.index, side)
    bank = lateral_bank(a, a.index, side)
    record = b.source["surface_crown"]["lateral_blink"]["panels"][key - 1]
    ids = bank["active"]
    assert ids == record["active"] and record["side"] == side
    delta = b.moves[key] - a.moves[key]
    np.testing.assert_array_equal(np.flatnonzero(delta.any(1)), np.sort(ids))
    np.testing.assert_allclose(delta[ids], record["key_delta_mm"], atol=1e-8, rtol=0)
    fixed = np.asarray(bank["posts"])[:, [0, 1, 5]]
    np.testing.assert_array_equal(a.moves[:, fixed], b.moves[:, fixed])
    x, y = (blink_field(d, key) for d in (a, b))
    groups = patches(x, y, row, key)
    mask = np.isin(a.faces, ids).any(1)
    tri = a.faces[mask]
    chart = {"side": side, "inside": ids, "rim": np.setdiff1d(tri, ids).tolist()}
    assert len(tri) == 79 and len(chart["rim"]) == 27
    surface = mixed_drift(a, b, tri, side)
    assert surface["mixed_upper_mm"] < 0.14
    return {
        "side": side,
        "regions": groups,
        "motion": motion(x, y, row),
        "surface": surface,
        "material": check_uv(a, b, chart, ear_masks=(mask, mask)),
        "clearance": skin_clearance(b, tri, side, 0.02),
        "nonadjacent": skin_pairs(b, tri, side, 0.4, patch_slack=0.00025),
    }


def plate(a, b, report, output):
    bank = lateral_bank(a, a.index, 1)
    rows, posts = np.asarray(bank["rows"]), np.asarray(bank["posts"])
    view = detail(a.points + a.moves[2] / 2, posts, -29, -3, 0.154)
    skin = a.faces[np.isin(a.tags, [1, 2])]
    shots = []
    for step, pose in ((0, "睁眼"), (32, "半闭"), (64, "全闭")):
        for i, d in enumerate((a, b)):
            p = d.points + STEPS[step] * (d.moves[1] + d.moves[2])
            img = draw_surface(p, skin, d.cells, view, 584, rows, posts, unpaired=True)
            lateral = max(report["rows_8mm_deg"][i][step])
            column = report["column_peak_deg"][i][step]
            label = ("原版", "精修")[i]
            shots.append(
                (f"{pose}　{label}　横排 {lateral:.2f}°　纵列 {column:.2f}°", img)
            )
    sheet(
        shots,
        2,
        "外侧下眼睑至颧骨　/　三排九列同步变形",
        "红线：横排两段相邻 8 mm 弦的最大夹角。金线：纵列相邻边的最大转角。两项均按三维实边测量。",
    ).save(output)


def verify_bank(stage, bank, check_side, draw):
    a, b, out = inputs(stage)
    for name in ("index", "cells", "faces", "tags", "paths"):
        np.testing.assert_array_equal(getattr(a, name), getattr(b, name))
    np.testing.assert_array_equal(a.moves[0], b.moves[0])
    ids = np.concatenate([bank(a, a.index, side)["active"] for side in (-1, 1)])
    np.testing.assert_array_equal(
        np.flatnonzero((a.points != b.points).any(1)), np.sort(ids)
    )
    assert a.hard == b.hard and not a.hard.intersection(ids)
    sides = [check_side(a, b, key) for key in (1, 2)]
    report = {
        "sha256": [a.sha256, b.sha256],
        "mixed_keys": check_mixed_keys(b.points, b.moves, b.cells),
        "columns": COLUMNS,
        "sides": sides,
    }
    draw(a, b, sides[1]["motion"], out.with_suffix(".png"))
    with out.open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2, allow_nan=False)
    for s in sides:
        print(
            stage.upper(),
            s["side"],
            s["surface"]["mixed_upper_mm"],
            np.asarray(s["motion"]["rows_8mm_deg"])[:, -1],
        )


if __name__ == "__main__":
    verify_bank("lateral_blink", lateral_bank, compare, plate)
