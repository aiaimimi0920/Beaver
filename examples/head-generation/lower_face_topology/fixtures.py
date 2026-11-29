"""Authorized repo-local fixtures and pure-Python analytic surface evaluator."""

import ast
import copy
import importlib.util
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
HEAD_GEN = HERE.parent
CHECKPOINT = HEAD_GEN / "checkpoints" / "current"


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_fixture(name: str) -> dict:
    """Return a deep-copied style dictionary for a fixed repo-local fixture."""
    base = json.loads((CHECKPOINT / "face_style.json").read_text(encoding="utf-8"))
    if name == "retained_baseline":
        return base
    if name == "faye_straight_tapered":
        face_presets = json.loads(
            (HEAD_GEN / "face_library" / "presets.json").read_text(encoding="utf-8")
        )
        mouth_presets = json.loads(
            (HEAD_GEN / "mouth_library" / "presets.json").read_text(encoding="utf-8")
        )
        controls = json.loads(
            (HEAD_GEN / "faye-face-demo" / "controls.json").read_text(encoding="utf-8")
        )
        face_mod = _load_module(
            HEAD_GEN / "face_library" / "face_design.py", "lft_face_design"
        )
        mouth_mod = _load_module(
            HEAD_GEN / "mouth_library" / "mouth_design.py", "lft_mouth_design"
        )
        face_cfg = {**face_presets["straight-tapered"], **controls["face_overrides"]}
        mouth_cfg = {**mouth_presets["lip-band"], **controls["mouth_overrides"]}
        styled, _ = face_mod.apply_design(base, face_cfg)
        styled = mouth_mod.apply(styled, mouth_cfg)
        return styled
    raise ValueError(f"Unknown fixture: {name}")


def _extract_functions(source: str, wanted: set[str], scope: dict) -> None:
    tree = ast.parse(source)
    nodes = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in wanted
    ]
    found = {node.name for node in nodes}
    missing = wanted - found
    if missing:
        raise ValueError(f"Missing expected functions: {sorted(missing)}")
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "<analytic>", "exec"), scope)


def make_face_evaluator(style: dict) -> dict:
    """Compile pure analytic geometry helpers from checkpoints/current without bpy."""
    c = copy.deepcopy(style["calibration"])
    face_src = (CHECKPOINT / "face.py").read_text(encoding="utf-8")
    shell_src = (CHECKPOINT / "shell.py").read_text(encoding="utf-8")
    mouth_src = (CHECKPOINT / "mouth.py").read_text(encoding="utf-8")
    use_mouth_bow = bool(c.get("mouth_seam_bow_height", 0))
    if use_mouth_bow:
        surface_dir = str(HEAD_GEN / "facial_surface")
        sys.path.insert(0, surface_dir)
        try:
            smt = _load_module(
                HEAD_GEN / "facial_surface" / "source_mouth_templates.py",
                "lft_mouth_templates",
            )
        finally:
            if surface_dir in sys.path:
                sys.path.remove(surface_dir)
        face_src = smt.adapt_mouth_face(face_src, True)
        mouth_src = smt.adapt_mouth_companions("mouth.py", mouth_src, True)
    scope = {
        "STYLE": copy.deepcopy(style),
        "C": c,
        "H": c["height_m"],
        "Y0": c["origin_y_m"],
        "Z0": c["chin_depth_m"],
        "MOUTH_Y": c["origin_y_m"] + c["height_m"] * c["mouth_height"],
        "REST_GAP": c["height_m"] * c["mouth_rest_half_gap"],
        "math": math,
        "sin": math.sin,
        "cos": math.cos,
        "pi": math.pi,
        "exp": math.exp,
        "sqrt": math.sqrt,
    }
    face_fns = {
        "curve",
        "width",
        "nose_profile_factor",
        "nose",
        "lip_shoulder_support",
        "lip_detail_depth",
        "base_depth",
        "rim_depth",
        "depth",
        "coord",
        "eye_contour",
    }
    if use_mouth_bow:
        face_fns |= {"mouth_profile_shift", "mouth_rest_seam_y"}
    _extract_functions(face_src, face_fns, scope)
    _extract_functions(
        shell_src,
        {
            "upper_boundary_offset",
            "upper_boundary_depth",
            "jaw_return_position",
            "chin_underside_height",
            "chin_underside_depth_offset",
            "fair_jaw_boundary",
            "add_posterior_return",
        },
        scope,
    )
    _extract_functions(
        mouth_src,
        {"rest_seam_y", "mouth_half_contour", "boundary_mouth_angles"},
        scope,
    )
    return scope


def build_baseline_cage(style: dict) -> dict:
    """Pure-Python replica of checkpoints/current/shell.py build_face() control cage."""
    ev = make_face_evaluator(style)
    c, h, y0, z0 = ev["C"], ev["H"], ev["Y0"], ev["Z0"]
    width = ev["width"]
    depth = ev["depth"]
    coord = ev["coord"]
    levels = [
        1.544, 1.551, 1.560, 1.570, 1.580, 1.590, 1.599, 1.6045,
        1.608, 1.614, 1.623, 1.633, 1.644, 1.655, 1.664, 1.673,
        1.685, 1.701, 1.720, 1.740, 1.760, 1.780,
    ]
    lateral = [0, 0.06, 0.12, 0.18, 0.25, 0.34, 0.44, 0.55, 0.67, 0.78, 0.87, 0.94, 1]
    rows, cols = len(levels), len(lateral)
    verts = []
    for y in levels:
        for i in range(cols):
            focus = max(0, min(1, (y - 1.544) / 0.026)) * max(
                0, min(1, (1.710 - y) / 0.028)
            )
            q = lateral[i] * focus + (i / (cols - 1)) * (1 - focus)
            x = width(y) * q
            top_blend = float(y > y0 + h * c["top_warp_start_height"])
            yy = (
                y
                - ev["upper_boundary_offset"](y, q)
                + h * c["chin_return_lift"] * q * q * math.exp(-(y - 1.544) / 0.008)
                + h * c["chin_front_lift"] * math.exp(-(y - y0) / (0.02 * h))
            )
            x = width(yy) * q if top_blend > 0 else x
            zz = ev["upper_boundary_depth"](x, yy, y, q)
            x, zz = ev["jaw_return_position"](x, yy, zz, q, depth(width(yy), yy))
            verts.append(coord(x, yy, zz))
    ej0, ej1, ei0, ei1 = levels.index(1.614), levels.index(1.673), 3, 11
    mj0, mj1, mi1 = levels.index(1.570), levels.index(1.599), 6
    faces = []
    for j in range(rows - 1):
        for i in range(cols - 1):
            if (ej0 <= j < ej1 and ei0 <= i < ei1) or (mj0 <= j < mj1 and i < mi1):
                continue
            faces.append(
                (j * cols + i, j * cols + i + 1, (j + 1) * cols + i + 1, (j + 1) * cols + i)
            )

    def patch(boundary, kind, closed):
        inner = []
        if kind == "eye":
            for vi in boundary:
                x, _, y = verts[vi]
                a = math.atan2(
                    (y - (y0 + h * c["eye_corner_y"])) / 0.030,
                    (x - style["eye_center_x_m"]) / 0.040,
                )
                inner.append(ev["eye_contour"](1, math.cos(a), math.sin(a) >= 0))
            mouth_angles = []
        else:
            mouth_angles = ev["boundary_mouth_angles"](
                [(verts[i][0], verts[i][2]) for i in boundary]
            )
            inner = [ev["mouth_half_contour"](a) for a in mouth_angles]
        rings = []
        for blend in (0, 0.30, 0.65):
            ring = []
            for k, vi in enumerate(boundary):
                bx, _, by = verts[vi]
                ix, iy = inner[k]
                x = ix * (1 - blend) + bx * blend
                y = iy * (1 - blend) + by * blend
                dz = 0.0
                if kind == "mouth":
                    a = mouth_angles[k]
                    key = (
                        "upper_lip_edge_depth_delta"
                        if math.sin(a) >= 0
                        else "lower_lip_edge_depth_delta"
                    )
                    dz = h * c[key] * abs(math.sin(a)) * (1 - blend) ** 2
                ring.append(len(verts))
                verts.append(coord(x, y, depth(x, y) + dz))
            rings.append(ring)
        rings.append(boundary)
        for ra, rb in zip(rings, rings[1:]):
            limit = len(boundary) if closed else len(boundary) - 1
            for k in range(limit):
                kn = (k + 1) % len(boundary)
                faces.append((ra[k], rb[k], rb[kn], ra[kn]))

    eye_boundary = (
        [ej0 * cols + i for i in range(ei0, ei1 + 1)]
        + [j * cols + ei1 for j in range(ej0 + 1, ej1 + 1)]
        + [ej1 * cols + i for i in range(ei1 - 1, ei0 - 1, -1)]
        + [j * cols + ei0 for j in range(ej1 - 1, ej0, -1)]
    )
    patch(eye_boundary, "eye", True)
    mouth_boundary = (
        [mj0 * cols + i for i in range(mi1 + 1)]
        + [j * cols + mi1 for j in range(mj0 + 1, mj1 + 1)]
        + [mj1 * cols + i for i in range(mi1 - 1, -1, -1)]
    )
    patch(mouth_boundary, "mouth", False)
    front_count = len(faces)
    base_row = [verts[i] for i in range(cols)]
    prev = list(range(cols))
    side_path = [cols - 1]
    for back, lift, spread in c["chin_underside_stations"]:
        curr = []
        for i, (_, negz, _) in enumerate(base_row):
            q = i / (cols - 1)
            curr.append(len(verts))
            half_w = min(
                base_row[-1][0] * spread,
                width(y0 + h * lift) * c["chin_return_boundary_inset"],
            )
            verts.append(
                (
                    half_w * q,
                    negz + ev["chin_underside_depth_offset"](back, lift, q),
                    ev["chin_underside_height"](lift, q),
                )
            )
        for i in range(cols - 1):
            faces.append((prev[i + 1], prev[i], curr[i], curr[i + 1]))
        prev = curr
        side_path.append(curr[-1])
    underside_count = len(faces) - front_count
    outer = [j * cols + cols - 1 for j in range(len(side_path))]
    faces.append((outer[0], side_path[1], outer[1]))
    for j in range(1, len(side_path) - 1):
        faces.append((side_path[j], side_path[j + 1], outer[j + 1], outer[j]))
    side_count = len(faces) - front_count - underside_count
    verts, _ = ev["fair_jaw_boundary"](verts, faces, c, h, y0, z0)
    final_cfg = dict(c)
    final_cfg.update(
        jaw_border_max_height=c["final_return_fairing_max_height"],
        jaw_border_iterations=c["final_return_fairing_iterations"],
        jaw_border_max_displacement_ratio=c["final_return_fairing_max_displacement"],
    )
    verts, _ = ev["fair_jaw_boundary"](verts, faces, final_cfg, h, y0, z0)
    return {
        "verts": verts,
        "faces": faces,
        "front_count": front_count,
        "underside_count": underside_count,
        "side_count": side_count,
        "rear_count": 0,
    }
