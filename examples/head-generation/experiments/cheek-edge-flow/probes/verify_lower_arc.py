"""Check 11 continuous lower smile lines on exported meshes, including both banks."""

import numpy as np
from mouth_audit import check_uv
from physical_turn import arc_turns
from quad_projection import camera, draw_surface, sheet
from surface_overlay import drift_bound
from verify_cheek_course import speech_clearance
from verify_jaw_spacing import scan_turns
from verify_upper_wing import finish_groups, verify_finish


def compare_groups(a, b, row):
    def prior(name, key):
        (r,) = [t for t in a.plans[name] if t["side"] == row["side"]]
        return a.index[r[key]].ravel()

    tests = [
        ("inside", row["inside"], (16, 26, 58)),
        ("fan", row["fan"], (9, 12, 33)),
        ("active", row["active"], (65, 118, 216)),
        ("prior_corner", prior("cheek_course", "inside"), (13, 24, 47)),
        ("prior_wing", prior("upper_wing", "active"), (120, 235, 385)),
        ("prior_cheek", prior("cheek_course", "active"), (126, 242, 405)),
        ("prior_jaw", prior("jaw_spacing", "active"), (54, 76, 177)),
        ("prior_entry", prior("chin_entry", "grid"), (29, 44, 97)),
    ]

    def guard(key, change, diff):
        if key in ("inside", "fan", "active"):
            # The widest triangle at the chin entry is entirely fixed.
            # Keep it in the measurement, including in the core.
            assert (diff[:, :6] < 0).all(), (key, diff[:, :6].max(0))
            if key != "active":
                assert (diff[:, 6] < 0).all()
                if key == "inside":
                    assert change[8] == 0 and (np.delete(change, 8) < 0).all(), change
                else:
                    assert (change < 0).all(), change
        else:
            assert (diff[:, 1] <= 1e-9).all(), (key, diff[:, 1].max())

    return finish_groups(a, b, tests, guard)


def compare(a, b, row):
    side, free = row["side"], row["active"]
    result = compare_groups(a, b, row)
    result.update(
        scan_turns(a, b, row, rails=("rows", "columns", "wrap", "lips"), limit=2.3),
        side=side,
    )
    assert len(result["max_change_by_line_deg"]) == 11
    # At full opening one short lip return spans less than 16 mm.
    # The 8 mm test therefore uses only the uninterrupted long wrap.
    arc = np.asarray(row["wrap"])
    history = np.array(
        [
            [
                arc_turns(d.points + t * d.moves[0], arc, (8,), 513, knots=True)[0, 0]
                for t in np.linspace(0, 1, 65)
            ]
            for d in (a, b)
        ]
    )
    assert (history[1] < history[0]).all()
    result["wrap_8mm_deg"] = history.tolist()
    touched = np.isin(a.faces, free).any(1)
    tri = a.faces[touched]
    assert len(tri) == 122
    chart = {"side": side, "rim": np.setdiff1d(tri, free).tolist(), "inside": free}
    result["material"] = check_uv(a, b, chart, ear_masks=(touched, touched))
    result["surface"] = drift_bound(a, b, [tri, tri], side, steps=256, frontal=True)
    assert result["surface"]["continuous_upper_mm"] < 0.1
    result["clearance"] = speech_clearance(b, tri, 0.52)
    core = tri[np.isin(tri, row["inside"] + row["fan"]).any(1)]
    result["core_clearance"] = speech_clearance(b, core, 0.81)
    return result


def plate(a, b, row, stats, output):
    yaw, pitch = 14, -9
    middle = (
        camera(a.points, (yaw, pitch, 1, 0, 0), 1)[row["inside"] + row["fan"], :2].mean(
            0
        )
        - 0.5
    )
    view = (yaw, pitch, 0.179, middle[0], -middle[1] - 0.006)
    pictures = []
    for t, label in ((0, "中性"), (0.5, "半张嘴"), (1, "张嘴")):
        for i, d in enumerate((a, b)):
            pic = draw_surface(
                d.points + t * d.moves[0],
                d.faces[np.isin(d.tags, (1, 2))],
                d.cells,
                view,
                566,
                row["wrap"] + row["columns"][:-1],
                row["rows"] + row["lips"],
                unpaired=True,
            )
            caption = ("调整前", "调整后")[i]
            values = stats["inside"][i]["samples"][round(t * 64)]
            pictures.append(
                (
                    f"{label}　/　{caption}　转角 {values[1]:.1f}°　角正弦 {values[4]:.3f}",
                    pic,
                )
            )
    sheet(
        pictures,
        2,
        "下唇到下颊　/　长弧与口角下方的交叉面带",
        "红色为长弧与相邻纵列，黄色为四条横排和两条唇下支线。实导出格边，数值取同一处 16 格。",
    ).save(output)


if __name__ == "__main__":
    verify_finish("lower_arc", __doc__, compare, plate)
