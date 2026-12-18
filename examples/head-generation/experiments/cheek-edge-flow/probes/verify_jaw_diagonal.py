"""Verify the oblique silhouette gain against the same cage with the old cuts."""

import json

import numpy as np
from compare_orbital_turn import hinges
from jaw_contours import compare_contours, connections, projected, turns
from PIL import Image, ImageDraw, ImageFont
from quad_projection import BG, CROSS, FLOW, WIRE, camera, draw_surface, sheet
from verify_cheek_course import COLUMNS, speech_clearance
from verify_jaw_envelope import STEPS, inputs, paired


def verify_side(a, b, panel, cuts, old):
    side = panel["side"]
    profile = compare_contours(a, b, side, diagonal=True)
    assert profile["improved"] > 70 and profile["worsened"] <= 10
    result = {
        "side": side,
        "contours": profile,
        "sole": paired(a, b, panel["grid"], (20, 33, 40, 69)),
        "flank": paired(a, b, panel["flank"], (30, 44, 60, 104)),
        "old_support": paired(a, b, old["inside"], (16, 25, 32, 56)),
    }
    for row in cuts:
        q = row["cell"]
        zone = paired(a, b, q, (10, 14, 20, 37))
        assert zone["worst_change"][5] < -0.2
        around = b.faces[np.isin(b.faces, q).any(1)]
        zone["gap"] = speech_clearance(b, around, 0.53)
        # A lower peak around a patch need not imply a lower internal fold.
        fold = []
        for d in (a, b):
            tile = d.faces[row["slots"]]
            assert tile.shape == (2, 3) and np.isin(tile, q).all()
            fold.append(
                [float(hinges(d.points + t * d.moves[0], tile[None])[0]) for t in STEPS]
            )
        zone["internal_fold_deg"] = fold
        result["lateral_cut" if row["region"] == 1 else "lower_cut"] = zone
    return result


def wire(d, row, candidate, view, size):
    # Omit only this quad from the pairing. Its real two export triangles
    # and their shared edge remain visible; every other quad stays intact.
    q = np.array(row["cell"])
    cells = d.cells[~np.isin(d.cells, q).all(1)]
    skin = d.faces[np.isin(d.tags, [1, 2])]
    edge = q[::2] if candidate else q[1::2]
    return draw_surface(
        d.points, skin, cells, view, size, [edge], [[*q, q[0]]], unpaired=True
    )


def profile_pair(a, b, yaw, size, *, pitch=0, labels=("原切分", "新切分")):
    """Plot the actual projected lines, not splines, with the same scale on x and y."""
    from jaw_contours import GRID

    lines = [projected(d.points, connections(d.faces), 1, pitch, yaw) for d in (a, b)]
    samples, turn = turns(lines[0])
    center = int(turn.argmin())
    x = samples[center]
    z = np.interp(x, GRID, lines[0])
    # Real-scale 8 mm square, centered on the former reversal.
    scale = size * 2 / 8

    def xy(i, v):
        return (i - x) * scale + size, size - (v - z) * scale

    picture = Image.new("RGB", (size * 2, size * 2), BG)
    draw = ImageDraw.Draw(picture)
    for k in range(-4, 5):
        draw.line([xy(x + k, z - 4), xy(x + k, z + 4)], fill="#263544", width=2)
        draw.line([xy(x - 4, z + k), xy(x + 4, z + k)], fill="#263544", width=2)
    for k, (line, color, label) in enumerate(
        zip(lines, (FLOW, CROSS), labels, strict=True)
    ):
        draw.line(
            [xy(i, v) for i, v in zip(GRID, line, strict=True)], fill=color, width=7
        )
        text = f"{label}　{turns(line)[1].min():.2f}°"
        draw.text(
            (32, 30 + 72 * k), text, font=ImageFont.truetype("msyh.ttc", 47), fill=color
        )
    draw.text(
        (2 * size - 32, 2 * size - 87),
        "每格 1 mm　/　横纵等比",
        anchor="ra",
        font=ImageFont.truetype("msyh.ttc", 42),
        fill=WIRE,
    )
    return picture.resize((size, size), Image.Resampling.LANCZOS)


def plate(a, b, panels, path):
    pictures = []
    for row, (label, yaw, pitch, scale) in zip(
        panels, [("侧颌", -34, -47, 0.128), ("下巴底面", -14, -62, 0.117)], strict=True
    ):
        screen = camera(a.points, (yaw, pitch, 1, 0, 0), 1)[row["cell"], :2]
        x, y = screen.mean(0) - 0.5
        for d, key in ((a, False), (b, True)):
            pic = wire(d, row, key, (yaw, pitch, scale, x, -y), 465)
            pictures.append((f"{label}　/　{('原切分', '新切分')[key]}", pic))
        turn = 12 if row["region"] == 1 else -12
        pictures.append((f"偏航 {turn:+}°　/　下缘投影", profile_pair(a, b, turn, 465)))
    sheet(
        pictures,
        3,
        "四边面不动　/　调整导出时的内部切分",
        "前两列：黄线为四边面边界，红线为实际导出对角线。右列：中性下缘局部，同一观察角下的 3 mm 反折峰值。",
    ).save(path)


def main():
    a, b, output = inputs("jaw_diagonal")
    for name in ("rows", "cells", "paths", "points", "index", "moves", "tags"):
        np.testing.assert_array_equal(getattr(a, name), getattr(b, name))
    changed = np.flatnonzero((a.faces != b.faces).any(1))
    assert len(changed) == 8
    crown = b.source["surface_crown"]
    sides = []
    for panel, old in zip(crown["jaw_envelope"], crown["chin_sole"], strict=True):
        cuts = [c for c in crown["jaw_diagonal"] if c["side"] == panel["side"]]
        assert [c["region"] for c in cuts] == [1, 2]
        sides.append(verify_side(a, b, panel, cuts, old))
        if panel["side"] == 1:
            plate(a, b, cuts, output.with_suffix(".png"))
    result = {"sha256": [a.sha256, b.sha256], "columns": COLUMNS, "sides": sides}
    with output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    for s in sides:
        print(
            "JAW_DIAGONAL",
            s["side"],
            s["contours"]["oblique_min_deg"],
            s["contours"]["improved"],
            s["contours"]["worsened"],
        )


if __name__ == "__main__":
    main()
