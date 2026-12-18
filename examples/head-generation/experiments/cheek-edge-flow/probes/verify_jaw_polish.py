"""Compare both banks of the oblique jaw support against the real cut-only GLB."""

import json

import numpy as np
from compare_surface_finish import measures
from envelope_audit import polish_ids
from jaw_contours import summarize, survey
from physical_turn import follow
from plot_return_flow import plot
from quad_projection import camera, sheet
from verify_cheek_course import COLUMNS, inspect, speech_clearance
from verify_jaw_diagonal import profile_pair
from verify_jaw_envelope import STEPS, inputs, paired, rails
from verify_lower_relief import compare_channels


def contours(a, b, side):
    x, y = [survey(d, side) for d in (a, b)]
    result = summarize(x, y)
    assert x.shape == y.shape == (305, 11)
    assert y[0, 5] > -0.035 and y[:, 5].min() > -2.45
    assert x[:, 5].min() < -5.6
    assert (y[:, 5] - x[:, 5]).min() > -0.12
    assert result["improved"] > 245 and result["rms_reversal_deg"][1] < 0.9
    return result


def polish_regions(a, b, panel, prior, spacing):
    assert prior["side"] == panel["side"] == spacing["side"]
    grid, bank, tail = [np.array(panel[k]) for k in ("grid", "flank", "rear")]
    moved = np.r_[grid.ravel(), bank, tail]
    panels = {
        "flank": (bank, (49, 65, 98, 167)),
        "sole": (grid, (26, 42, 52, 89)),
        "rear": (tail, (17, 23, 34, 55)),
        "all": (moved, (82, 113, 164, 265)),
        "old_flank": (bank[9:25], (30, 44, 60, 104)),
        "old_grid": (grid[:, :3], (20, 33, 40, 69)),
        "old_support": (prior["inside"], (16, 25, 32, 56)),
        "wing": (bank[:9], (16, 12, 32, 58)),
        "spacing": (b.index[spacing["active"]], (54, 76, 108, 177)),
        "front": (b.index[spacing["front"]], (9, 7, 18, 33)),
        "exit": (b.index[spacing["rear"]], (7, 3, 14, 26)),
    }
    clearance = {"flank": 1.0, "sole": 0.6, "rear": 0.6}
    if "oblique" in panel:
        extra = np.asarray(panel["oblique"])
        panels.update(
            oblique_front=(extra[:7], (19, 31, 38, 70)),
            oblique_rear=(extra[7:13], (11, 13, 22, 36)),
            oblique_wing=(extra[13:], (24, 35, 48, 89)),
            expanded=(polish_ids(panel), (105, 152, 210, 331)),
        )
        clearance.update(oblique_front=1.0, oblique_rear=0.6, oblique_wing=1.0)
    regions = {k: paired(a, b, ids, expected) for k, (ids, expected) in panels.items()}
    # A three-way port is not a quad; check its actual triangles as well.
    regions["port"] = paired(a, b, bank[[2, 3, 8]], (8, 4, 15, 28), inspect)
    for k, gap in clearance.items():
        ids = panels[k][0]
        tri = b.faces[np.isin(b.faces, ids).any(1)]
        regions[k]["gap"] = speech_clearance(b, tri, gap)
        paths = b.paths[np.isin(b.paths, ids).any(1)]
        turn = [
            np.array([measures(d.points + t * d.moves[0], paths)[0] for t in STEPS])
            for d in (a, b)
        ]
        regions[k]["largest_station_increase_deg"] = float(np.max(turn[1] - turn[0]))
    return regions


def compare(a, b, panel, prior, row, spacing):
    side = panel["side"]
    cols = follow(b.paths, row[:, -2:-5:-1].T, 0, 3)
    np.testing.assert_array_equal(np.array(panel["grid"])[:, :3], cols[:, 2:].T)
    regions = polish_regions(a, b, panel, prior, spacing)
    assert regions["flank"]["worst_change"][1] < -4
    assert regions["sole"]["worst_change"][1] < -3
    return {
        "side": side,
        "regions": regions,
        "lines": rails(a, b, cols, row[:, ::-1]),
        "contours": contours(a, b, side),
    }


def plate(a, b, results, dest):
    images = []
    cols = [line for s in results for line in s["lines"]["columns"]["lines"]]
    rows = [line for s in results for line in s["lines"]["rows"]["lines"]]
    x, y = camera(a.points, (0, -49, 1, 0, 0), 1)[np.unique(cols), :2].mean(0) - 0.5
    for i, d in enumerate((a, b)):
        image = plot(d, (0, -49, 0.255, x, -y), 510, rows, cols)
        peak = max(s["regions"]["sole"]["stats"][i]["samples"][0][1] for s in results)
        images.append((f"下巴底面　/　{('原版', '精修')[i]}　{peak:.2f}°", image))
    for pitch, yaw in ((-10, 0), (-4, 0), (0, 12), (0, -20)):
        image = profile_pair(a, b, yaw, 510, pitch=pitch, labels=("原版", "精修"))
        images.append((f"俯仰 {pitch:+}°　/　偏航 {yaw:+}°", image))
    sheet(
        images,
        2,
        "下巴与侧颌　/　让前后两排一起承接转向",
        "首行：三维转角。下两行：局部放大，红为原版、黄为精修，标注全段最小有向转角。",
    ).save(dest)


def main():
    a, b, out = inputs("jaw_polish")
    crown = b.source["surface_crown"]
    panels = crown["jaw_polish"]
    ids = np.concatenate([polish_ids(r) for r in panels])
    proof = compare_channels(a, b, ids, [])
    expected = (152, 912) if "oblique" in panels[0] else (110, 668)
    assert (proof["moved"], proof["projected_corners"]) == expected
    assert proof["max_rest_mm"] < 0.25
    # The same vertices and triangles correspond throughout the morph, and
    # no delta changed. The vertex bound therefore covers every convex point.
    proof["all_weights_surface_upper_mm"] = proof["max_rest_mm"]
    sides = [
        compare(a, b, *group)
        for group in zip(
            panels, crown["chin_sole"], b.rows, b.plans["jaw_spacing"], strict=True
        )
    ]
    plate(a, b, sides, out.with_suffix(".png"))
    with out.open("x", encoding="utf-8") as file:
        json.dump(
            {
                "sha256": [a.sha256, b.sha256],
                "columns": COLUMNS,
                "channels": proof,
                "sides": sides,
            },
            file,
            indent=2,
            allow_nan=False,
        )
    for s in sides:
        print(
            "JAW_POLISH",
            s["side"],
            s["contours"]["oblique_min_deg"],
            s["contours"]["rms_reversal_deg"],
        )


if __name__ == "__main__":
    main()
