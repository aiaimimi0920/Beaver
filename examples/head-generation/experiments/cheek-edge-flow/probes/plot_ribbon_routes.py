"""Local side projection of the six working hypotheses. Never a generation input."""

import itertools
import sys
from pathlib import Path

import numpy as np
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_ribbon_cage import CAGE, REFERENCE, cage, check_reference, primitive

COLORS = ("#ff826e", "#ffb34e", "#e6db64", "#63d69c", "#50c9ff", "#c99aff")


def plot(xyz, faces, lines, title, offset, sign):
    # Look from the same side as the 90° Godot capture. The authored file
    # contains only the opposite half of a mirror modifier.
    xyz = np.array(xyz, dtype=float)
    xyz[:, 0] *= sign
    xyz[:, 1:] -= xyz[:, 1:].min(axis=0)
    xyz *= 235 / np.ptp(xyz[:, 2])
    tree = BVHTree.FromPolygons(xyz.tolist(), faces)
    screen = [590, 564] - xyz[:, 1:] * 4
    paths = [
        f'<g transform="translate({offset},0)">',
        '<rect x="6" y="6" width="628" height="606" rx="12" fill="#182333"/>',
        f'<text x="28" y="48" fill="#f2f6ff" font-size="25">{title}</text>',
        '<g clip-path="url(#window)" fill="none" stroke="#596c83" stroke-width="1.2">',
    ]
    edges = {tuple(sorted((i, j))) for f in faces for i, j in zip(f, (*f[1:], f[0]))}
    for i, j in sorted(edges):
        if min(xyz[i, 2], xyz[j, 2]) > 123 or max(xyz[i, 0], xyz[j, 0]) < 0:
            continue
        # Clip occluded wires by casting into the original polygon mesh.
        count = max(1, int(np.ceil(np.linalg.norm(screen[i] - screen[j]) / 2)))
        ends = np.linspace(screen[i], screen[j], count + 1)
        step = (xyz[j] - xyz[i]) / count
        start = None
        for k in range(count + 1):
            if k != count:
                x, y, z = xyz[i] + step * (k + 0.5)
                hit = tree.ray_cast((200, y, z), (-1, 0, 0))[0]
                if hit is None or hit.x <= x + 0.01:
                    if start is None:
                        start = ends[k]
                    continue
            if start is not None:
                u, v = start
                a, b = ends[k]
                paths.append(f'<path d="M{u:.2f} {v:.2f}L{a:.2f} {b:.2f}"/>')
                start = None
    paths.append("</g>")
    for n, (line, color) in enumerate(zip(lines, COLORS, strict=True), 1):
        assert all(tuple(sorted(pair)) in edges for pair in itertools.pairwise(line))
        points = " ".join(f"{x:.2f},{y:.2f}" for x, y in screen[list(line)])
        paths.append(
            f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="4"/>'
        )
        for i in line:
            x, y = screen[i]
            paths.append(
                f'<circle cx="{x}" cy="{y}" r="4" fill="{color}" stroke="#111a29"/>'
            )
        x, y = screen[line[0]]
        paths.append(f'<circle cx="{x + 17}" cy="{y}" r="9" fill="{color}"/>')
        paths.append(
            f'<text x="{x + 17}" y="{y + 5}" text-anchor="middle" fill="#101a27" font-size="15">{n}</text>'
        )
    paths.append("</g>")
    return "".join(paths)


def main():
    old, new, ref, out = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    check_reference(ref)
    xyz, tri, *_ = primitive(ref)
    chart = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="670" font-family="Arial" font-weight="bold">',
        '<rect width="1920" height="670" fill="#0f1723"/>',
        '<clipPath id="window"><rect x="10" y="72" width="620" height="520"/></clipPath>',
    ]
    for j, (path, title) in enumerate(
        ((old, "Base   /   cage"), (new, "Ribbon   /   cage"))
    ):
        points, polygons, *_ = cage(path)
        chart.append(plot(points, polygons, CAGE, title, j * 640, 1))
    chart.append(
        plot(xyz, tri.tolist(), REFERENCE, "Reference   /   surface", 1280, -1)
    )
    chart.append(
        '<text x="32" y="650" fill="#bdcedf" font-size="21">Right profile   /   1–6: inferred surface paths, not the original markup   /   Dots: actual vertices   /   Gray: surrounding edges</text></svg>'
    )
    out.write_text("".join(chart), encoding="utf-8")


if __name__ == "__main__":
    main()
