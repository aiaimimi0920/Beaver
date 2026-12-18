"""Orthographic surface plots of actual mesh edges, using the capture_ribbon cameras."""

from itertools import pairwise

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from quad_hypotheses import incidence

BG = "#101923"
WIRE = "#acd7e9"
FLOW = "#ff6359"
CROSS = "#ffcc67"
CHIN = (30, -40, 0.30, 0.14, -0.29)


def camera(points, spec, size):
    yaw, pitch, scale, dx, dy = spec
    a, b = np.radians([yaw, pitch])
    u, v = np.cos([a, b])
    s, t = np.sin([a, b])
    # Blender x,y,z -> Godot x,z,-y; Godot YXZ, neutral AABB normalization.
    basis = np.array([[u, -s * v, s * t], [0, t, v], [-s, -u * v, u * t]])
    centered = points - (points.max(0) + points.min(0)) / 2
    eye = centered @ basis.T / np.ptp(points[:, 2]) - [dx, dy, 0]
    return (eye * [1, -1, 1] / scale + [0.5, 0.5, 0]) * size


def rgb(color):
    return tuple(bytes.fromhex(color[1:]))


def face_shading(screen, triangles, cells, paired=None):
    p = screen[triangles]
    normals = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    graph = incidence(triangles)
    for cell in cells:
        # Use a single area normal even for a warped pair. Otherwise
        # the fill itself can suggest a diagonal that isn't a drawn edge.
        pair = {
            k
            for e in pairwise([*cell, cell[0]])
            for k in graph[tuple(sorted(e))]
            if set(triangles[k]) <= set(cell)
        }
        if len(pair) != 2:
            raise ValueError(f"Ambiguous occlusion pair {cell}")
        if paired is not None:
            if not paired.isdisjoint(pair):
                raise ValueError("Repeated export triangle")
            paired.update(pair)
        i, j = pair
        normals[i] = normals[j] = normals[i] + normals[j]
    return abs(normals @ [-0.38, 0.44, 0.81]) / np.maximum(
        np.linalg.norm(normals, axis=1), 1e-12
    )


def draw_surface(
    points,
    triangles,
    cells,
    spec,
    size,
    rails=(),
    posts=(),
    marked=(),
    raw=False,
    *,
    unpaired=False,
):
    # The original triangles are used for depth only. Never fill a nonplanar
    # quad using the other diagonal or use a spline in place of an edge.
    n = size * 2
    screen = camera(points, spec, n)
    paired = set() if unpaired else None
    shade = face_shading(screen, triangles, () if raw else cells, paired)
    lines = dict.fromkeys(incidence(triangles if raw else cells), (WIRE, 1.3))
    if unpaired:
        rest = [t for i, t in enumerate(triangles) if i not in paired]
        lines.update(dict.fromkeys(incidence(rest), (WIRE, 1.3)))
    for paths, ink, width in [(posts, CROSS, 3.8), (rails, FLOW, 4.7)]:
        for path in paths:
            for a, b in pairwise(path):
                key = tuple(sorted((a, b)))
                if key not in lines:
                    raise ValueError(f"Not a cell edge: {key}")
                lines[key] = (ink, width)
    pixels = np.full((n, n, 3), rgb(BG), dtype=np.uint8)
    depth = np.full((n, n), -np.inf)
    for tri, diffuse in zip(triangles, shade, strict=True):
        p = screen[tri]
        x0, y0 = np.maximum(0, np.floor(p[:, :2].min(0)).astype(int))
        x1, y1 = np.minimum(n, np.ceil(p[:, :2].max(0)).astype(int))
        if x1 <= x0 or y1 <= y0:
            continue
        a, b, c = p
        normal = np.cross(b - a, c - a)
        if abs(normal[2]) < 1e-8:
            continue
        y, x = np.ogrid[y0:y1, x0:x1]
        x, y = x + 0.5, y + 0.5
        weights = []
        strokes = []
        for i, j in [(1, 2), (2, 0), (0, 1)]:
            dx, dy = p[j, :2] - p[i, :2]
            area = dx * (y - p[i, 1]) - dy * (x - p[i, 0])
            weights.append(area / normal[2])
            line = lines.get(tuple(sorted((tri[i], tri[j]))))
            if line:
                color, width = line
                strokes.append((width, color, abs(area) < width * np.hypot(dx, dy)))
        z = sum(w * q[2] for w, q in zip(weights, p))
        box = np.s_[y0:y1, x0:x1]
        inside = (z > depth[box]) & (np.minimum.reduce(weights) >= -1e-9)
        if not inside.any():
            continue
        depth[box][inside] = z[inside]
        pixels[box][inside] = np.array([35, 51, 67]) + diffuse * np.array([42, 52, 61])
        for _, ink, stroke in sorted(strokes, key=lambda item: item[0]):
            pixels[box][inside & stroke] = rgb(ink)
    image = Image.fromarray(pixels)
    draw = ImageDraw.Draw(image)
    for i in marked:
        x, y, z = np.rint(screen[i]).astype(int)
        if 0 < x < n and 0 < y < n and z >= depth[y, x] - 4:
            draw.ellipse(
                (x - 11, y - 11, x + 11, y + 11), fill="#fff2b0", outline=BG, width=3
            )
    return image.resize((size, size), Image.Resampling.LANCZOS)


def sheet(panels, cols, title, caption):
    w = panels[0][1].width
    h = w + 54
    image = Image.new(
        "RGB",
        (cols * w + 16 * (cols + 1), 136 + h * ((len(panels) + cols - 1) // cols)),
        BG,
    )
    draw = ImageDraw.Draw(image)

    def label(x, y, t, size, color):
        font = ImageFont.truetype("msyh.ttc", size)
        draw.text((x, y), t, font=font, fill=color)
        if draw.textbbox((x, y), t, font=font)[2] > image.width:
            raise ValueError("Caption exceeds sheet width")

    label(26, 12, title, 34, "#ffffff")
    label(28, 66, caption, 22, "#9fbdce")
    for k, (name, plot) in enumerate(panels):
        x, y = 16 + (k % cols) * (w + 16), 114 + (k // cols) * h
        label(x + 12, y, name, 24, "#7ce4d1")
        image.paste(plot, (x, y + 42))
    return image
