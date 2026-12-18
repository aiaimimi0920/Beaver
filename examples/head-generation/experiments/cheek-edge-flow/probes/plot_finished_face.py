"""Whole-face views and expression details from one verified, original GLB."""

import argparse
from pathlib import Path

import numpy as np
from orbital_audit import orbital_banks
from quad_projection import camera, draw_surface, sheet
from verify_lower_relief import load


def detail(points, groups, yaw, pitch, span):
    screen = camera(points, (yaw, pitch, 1, 0, 0), 1)[np.unique(groups), :2]
    x, y = (screen.max(0) + screen.min(0)) / 2 - 0.5
    return yaw, pitch, span, x, -y


def plate(d, size=820):
    """Render the exported cuts for occlusion, including every unpaired skin face."""
    skin = d.faces[np.isin(d.tags, (1, 2))]
    free_triangles = len(skin) - 2 * len(d.cells)
    panels = []

    def add(label, p, view):
        image = draw_surface(p, skin, d.cells, view, size, unpaired=True)
        panels.append((label, image))

    for angle, spec in (
        ("正面", (0, 0, 1.04, 0, 0)),
        ("斜侧 38°", (-38, -6, 1.08, -0.03, 0)),
        ("侧面 79°", (-79, -4, 1.08, 0, 0)),
    ):
        add("中性　/　" + angle, d.points, spec)

    corner = orbital_banks(d, d.index, 1)
    eye = np.asarray(corner["posts"])[:11]
    cheek = np.r_[eye.ravel(), np.ravel(corner["lanes"])]
    blink = d.moves[1] + d.moves[2]
    half = d.points + 0.5 * blink
    closed = d.points + blink
    speech = d.points + d.moves[0]
    add("半闭　/　下眼睑至颧骨", half, detail(half, cheek, -32, 0, 0.225))
    add("全闭　/　外眼角至侧脸", closed, detail(closed, eye[:7], -53, -8, 0.21))
    lips = d.faces[d.tags == 10]
    chin = np.ravel(d.source["surface_crown"]["chin_fan"][1]["inside"])
    jaw = np.r_[np.ravel(lips), chin, np.asarray(d.rows[1]).ravel()]
    add("张口　/　唇角、下巴及下颌", speech, detail(speech, jaw, -28, -22, 0.45))
    return sheet(
        panels,
        3,
        "Aster　/　全脸四边面带与表情",
        f"皮肤：{len(d.cells)} 个实配四边面，{free_triangles} 个未配对三角面。"
        "按实导出三角面遮挡，仅隐藏核验过的格内对角线。",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    d = load(args.receipt, args.folder)
    image = plate(d)
    with args.output.open("xb") as file:
        image.save(file, format="PNG")
    print("FACE_PLATE", d.sha256, image.size)


if __name__ == "__main__":
    main()
