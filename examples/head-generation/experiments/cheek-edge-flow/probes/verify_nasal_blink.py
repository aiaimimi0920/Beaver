"""Verify the inner lower lid on the real nose and eye, including the fixed fourth rail."""

import numpy as np
from compare_malar_coupling import compression_meter
from mouth_audit import check_uv
from orbital_audit import medial_bank, nasal_bank, orbital_banks
from orbital_motion import blink_field, mixed_drift
from plot_finished_face import detail
from quad_projection import draw_surface, sheet
from swept_clearance import skin_clearance
from verify_jaw_envelope import STEPS
from verify_lateral_blink import regional_checks, verify_bank
from verify_lid_sweep import skin_pairs, sweep_routes
from verify_malar_weave import retained
from verify_medial_fan import turns


def patches(x, y, row, fan):
    grid = np.asarray(row["medial"])
    charts = (
        ("core", row["inner"], 28, 54, 54, 91, 95),
        ("nasal", grid, 52, 102, 102, 169, 173),
        ("first_rail", grid[:, 0], 26, 50, 50, 89, 93),
        ("contact_support", grid[4:11, 0], 16, 30, 30, 54, 58),
        ("fan", fan["active"], 61, 119, 120, 197, 201),
        ("exit", fan["extension"], 18, 33, 34, 61, 65),
        ("sweep", row["sweep"], 73, 143, 142, 239, 247),
        ("both_banks", row["active"], 92, 179, 181, 301, 307),
    )
    return regional_checks(
        x, y, charts, {"core", "nasal", "first_rail", "contact_support", "fan"}
    )


def motion(x, y, row, posts):
    _, banks, nose = sweep_routes(x, row["side"])
    tracks = turns(x, y, posts, row, banks, nose, fixed_return=True)
    across = np.asarray(tracks["lines"]["medial"].pop("rows_8mm_deg"))
    assert across.shape == (2, 65, 3)
    assert (across[1, 32:, :2] < across[0, 32:, :2] - 1).all()
    assert across[1, -1].max() < across[0, -1].max() - 2
    # The outer crossing is not allowed to mask a loss on the inner one,
    # or to trade any of its own 43 improvements for the nasal correction.
    outer = retained(x, y, row, history=True)
    np.testing.assert_array_equal(*outer["samples_deg"])
    strain = []
    for d in (x, y):
        measure = compression_meter(d.points, d.cells, row["inner"], expected=28)
        strain.append([measure(d.points + t * d.moves[0]) for t in STEPS])
    strain = np.asarray(strain)
    assert (strain[1, 1:] >= strain[0, 1:] - 1e-8).all(), (strain[1] - strain[0]).min(0)
    assert (strain[1, -1] > strain[0, -1]).all()
    return {
        "edge_center_sine": strain.tolist(),
        "rows_8mm_deg": across.tolist(),
        "tracks": tracks,
        "fixed_outer": outer["groups"],
    }


def compare(a, b, key):
    side = 2 * key - 3
    row = orbital_banks(a, a.index, side)
    assert row == orbital_banks(b, b.index, side)
    fan = medial_bank(a, a.index, side)
    assert fan == medial_bank(b, b.index, side)
    bank = nasal_bank(a, a.index, side)
    record = b.source["surface_crown"]["nasal_blink"]["panels"][key - 1]
    ids = np.asarray(bank["active"])
    assert ids.tolist() == record["active"] and record["side"] == side
    posts = np.asarray(bank["posts"])
    locked = posts[:, [0, 1, 5, 6]]
    np.testing.assert_array_equal(a.points[locked], b.points[locked])
    np.testing.assert_array_equal(a.moves[:, locked], b.moves[:, locked])
    delta = b.moves[key] - a.moves[key]
    live = np.linalg.norm(a.moves[key, ids], axis=1) > 0.001
    assert live.sum() == 21
    np.testing.assert_array_equal(np.flatnonzero(delta.any(1)), np.sort(ids[live]))
    np.testing.assert_allclose(delta[ids], record["key_delta_mm"], atol=1e-8, rtol=0)
    x, y = (blink_field(d, key) for d in (a, b))
    regions = patches(x, y, row, fan)
    old, new = [r["samples"][-1] for r in regions["core"]["complete"]["stats"]]
    assert new[3] < old[3] - 0.1 and new[7] > old[7] + 0.1
    mask = np.isin(a.faces, ids).any(1)
    tri = a.faces[mask]
    rim = np.setdiff1d(tri, ids)
    assert len(tri) == 102 and len(rim) == 32
    chart = {"side": side, "inside": ids.tolist(), "rim": rim.tolist()}
    surface = mixed_drift(a, b, tri, side)
    assert surface["mixed_upper_mm"] < 0.065, surface
    return {
        "side": side,
        "regions": regions,
        "motion": motion(x, y, row, posts),
        "surface": surface,
        "material": check_uv(a, b, chart, ear_masks=(mask, mask)),
        "clearance": skin_clearance(b, tri, side, 0.02),
        "nonadjacent": skin_pairs(b, tri, side, 0.4, patch_slack=0.0005),
    }


def plate(a, b, report, output):
    posts = np.asarray(nasal_bank(a, a.index, 1)["posts"])
    rows = np.asarray(orbital_banks(a, a.index, 1)["rows"][1])
    view = detail(a.points + a.moves[2] / 2, posts[:, :6], -12, -2, 0.172)
    skin = a.faces[np.isin(a.tags, [1, 2])]
    shots = []
    for step, pose in ((0, "睁眼"), (32, "半闭"), (64, "全闭")):
        for i, d in enumerate((a, b)):
            p = d.points + STEPS[step] * (d.moves[1] + d.moves[2])
            img = draw_surface(
                p, skin, d.cells, view, 584, rows, posts[:, :6], unpaired=True
            )
            first, second, _ = report["rows_8mm_deg"][i][step]
            label = ("原版", "精修")[i]
            shots.append(
                (f"{pose}　{label}　第一排 {first:.2f}°　第二排 {second:.2f}°", img)
            )
    sheet(
        shots,
        2,
        "内眼角至鼻侧　/　十二条纵列与三排横向支撑",
        "红线：沿眶横排，按相邻 8 mm 弦测量三维转角。金线：从眼缝到固定承接排的纵列。",
    ).save(output)


if __name__ == "__main__":
    verify_bank("nasal_blink", nasal_bank, compare, plate)
