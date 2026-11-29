"""Headless Blender 4.3.2 3-way comparison (baseline vs previous vs candidate)."""

import argparse
from collections import Counter
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Euler, Vector

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from blender_verify import _aim_camera, _load_checkpoint_modules
from fixtures import load_fixture, make_face_evaluator
from metrics import _face_geom, compare_metrics, evaluate_mesh
from topology import build_rebuilt_face_blender as build_candidate_blender
from topology_v1 import build_rebuilt_face_blender as build_previous_blender

VIEWS = {
    "front": (Vector((0.0, -0.02, 1.655)), 0.0, 0.0, 0.28),
    "oblique45": (Vector((0.0, -0.02, 1.655)), 45.0, 0.0, 0.28),
    "side90": (Vector((0.0, -0.02, 1.655)), 90.0, 0.0, 0.28),
    "lower_closeup": (Vector((0.015, -0.05, 1.568)), 28.0, -14.0, 0.135),
}


def _count_boundary_loops(faces) -> int:
    edge_uses = Counter()
    for face in faces:
        for a, b in zip(face, face[1:] + face[:1]):
            edge_uses[(a, b) if a < b else (b, a)] += 1
    adj = {}
    for (a, b), cnt in edge_uses.items():
        if cnt == 1:
            adj.setdefault(a, []).append(b)
            adj.setdefault(b, []).append(a)
    seen = set()
    loops = 0
    for start in adj:
        if start in seen:
            continue
        loops += 1
        stack = [start]
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            stack.extend(n for n in adj[cur] if n not in seen)
    return loops


def _aux_diagnostics(verts, faces, style: dict) -> dict:
    ev = make_face_evaluator(style)
    c, h, y0 = ev["C"], ev["H"], ev["Y0"]
    mouth_y = y0 + h * c["mouth_height"]
    m_hw = h * c["mouth_half_width"]
    corner_devs = []
    for x, negz, y in verts:
        if x >= 0.0 and m_hw - 0.003 <= x <= m_hw + 0.012 and abs(y - mouth_y) <= 0.008:
            corner_devs.append(((-negz) - ev["depth"](x, y)) * 1e3)
    edge_nrms = {}
    for f in faces:
        ctr, nrm, _, _, _ = _face_geom(verts, f)
        if 0.020 <= ctr[0] <= 0.060 and 1.558 <= ctr[2] <= 1.598 and nrm[1] <= -0.35:
            for a, b in zip(f, f[1:] + f[:1]):
                edge_nrms.setdefault((a, b) if a < b else (b, a), []).append(nrm)
    dihedrals = []
    for (a, b), nlist in edge_nrms.items():
        if len(nlist) == 2:
            dot = max(-1.0, min(1.0, sum(nlist[0][d] * nlist[1][d] for d in range(3))))
            ang = math.degrees(math.acos(dot))
            mid = [round((verts[a][d] + verts[b][d]) * 0.5 * 1e3, 2) for d in range(3)]
            dihedrals.append((ang, mid))
    dihedrals.sort(key=lambda item: item[0], reverse=True)
    p95_idx = min(len(dihedrals) - 1, int(0.05 * len(dihedrals))) if dihedrals else 0
    return {
        "boundary_loop_count": _count_boundary_loops(faces),
        "mouth_corner_depth_deviation_mm": {
            "min_delta_mm": round(min(corner_devs, default=0.0), 4),
            "rms_delta_mm": round(
                math.sqrt(sum(d * d for d in corner_devs) / max(1, len(corner_devs))),
                4,
            ),
        },
        "lateral_cheek_dihedral_deg": {
            "p95_deg": round(dihedrals[p95_idx][0], 2) if dihedrals else 0.0,
            "max_deg": round(dihedrals[0][0], 2) if dihedrals else 0.0,
            "max_location_mm": dihedrals[0][1] if dihedrals else [],
        },
    }


def _make_mat(name: str, rgba, roughness: float):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = roughness
    return mat


def _setup_scene_base(shell_obj):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = False
    scene.render.resolution_x = 900
    scene.render.resolution_y = 900
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"

    world = bpy.data.worlds.new("CompareWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.92, 0.93, 0.95, 1.0)
        bg.inputs["Strength"].default_value = 0.8

    for obj in list(bpy.data.objects):
        if obj != shell_obj:
            obj.hide_render = True

    key_data = bpy.data.lights.new("KeyLight", type="SUN")
    key_data.energy = 2.6
    key = bpy.data.objects.new("KeyLight", key_data)
    key.rotation_euler = Euler((math.radians(52), 0.0, math.radians(-28)), "XYZ")
    bpy.context.collection.objects.link(key)

    fill_data = bpy.data.lights.new("FillLight", type="SUN")
    fill_data.energy = 1.1
    fill = bpy.data.objects.new("FillLight", fill_data)
    fill.rotation_euler = Euler((math.radians(70), 0.0, math.radians(145)), "XYZ")
    bpy.context.collection.objects.link(fill)

    cam_data = bpy.data.cameras.new("CompareCam")
    cam_data.type = "ORTHO"
    cam = bpy.data.objects.new("CompareCam", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam
    return scene, cam


def _render_views(scene, cam, out_dir: Path, stem: str, view_names) -> dict:
    paths = {}
    for name in view_names:
        target, yaw, pitch, scale = VIEWS[name]
        _aim_camera(cam, target, yaw, pitch, scale)
        path = out_dir / f"{stem}_{name}.png"
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        paths[name] = str(path)
    return paths


def _render_all_modes(shell_obj, sub_mod, out_dir: Path, version: str) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    scene, cam = _setup_scene_base(shell_obj)
    clay_mat = _make_mat("ReviewClay", (0.86, 0.81, 0.78, 1.0), 0.75)
    wire_mat = _make_mat("ReviewWire", (0.08, 0.10, 0.14, 1.0), 0.9)
    quad_mat = _make_mat("AuthorQuadMat", (0.86, 0.82, 0.79, 1.0), 0.78)
    tri_mat = _make_mat("AuthorTriMat", (0.88, 0.22, 0.16, 1.0), 0.65)
    ngon_mat = _make_mat("AuthorNgonMat", (0.15, 0.45, 0.90, 1.0), 0.65)

    # 1. Evaluated white clay (no wireframe) across all 4 views.
    shell_obj.data.materials.clear()
    shell_obj.data.materials.append(clay_mat)
    clay_paths = _render_views(
        scene, cam, out_dir, f"{version}_clay", ("front", "oblique45", "side90", "lower_closeup")
    )

    # 2. Evaluated wireframe overlay on oblique45 and lower_closeup.
    wire_obj = shell_obj.copy()
    wire_obj.data = shell_obj.data.copy()
    wire_obj.name = "FaceWireOverlay"
    bpy.context.collection.objects.link(wire_obj)
    wire_obj.data.materials.clear()
    wire_obj.data.materials.append(wire_mat)
    wf = wire_obj.modifiers.new("WireOverlay", "WIREFRAME")
    wf.thickness = 0.00045
    wf.offset = 0.00025
    wf.use_replace = True
    wf.use_even_offset = True
    eval_wire_paths = _render_views(
        scene, cam, out_dir, f"{version}_eval_wire", ("oblique45", "lower_closeup")
    )

    # 3. Authoring cage wireframe distinguishing quads vs triangles vs n-gons across all 4 views.
    sub_mod.show_render = False
    sub_mod.show_viewport = False
    wire_sub = wire_obj.modifiers.get(sub_mod.name)
    if wire_sub:
        wire_sub.show_render = False
        wire_sub.show_viewport = False
    wf.thickness = 0.00055
    wf.offset = 0.0003

    shell_obj.data.materials.clear()
    shell_obj.data.materials.append(quad_mat)
    shell_obj.data.materials.append(tri_mat)
    shell_obj.data.materials.append(ngon_mat)
    for poly in shell_obj.data.polygons:
        n = len(poly.vertices)
        poly.material_index = 0 if n == 4 else (1 if n == 3 else 2)
        poly.use_smooth = False
    author_wire_paths = _render_views(
        scene,
        cam,
        out_dir,
        f"{version}_author_wire",
        ("front", "oblique45", "side90", "lower_closeup"),
    )
    return {
        "clay": clay_paths,
        "author_wire": author_wire_paths,
        "eval_wire": eval_wire_paths,
    }


def _eval_obj_mesh(obj):
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ev_obj = obj.evaluated_get(dg)
    ev_mesh = ev_obj.to_mesh()
    try:
        verts = [tuple(v.co) for v in ev_mesh.vertices]
        faces = [tuple(p.vertices) for p in ev_mesh.polygons]
    finally:
        ev_obj.to_mesh_clear()
    return verts, faces


def _poly_breakdown(faces) -> dict:
    return {
        "quads": sum(len(f) == 4 for f in faces),
        "triangles": sum(len(f) == 3 for f in faces),
        "ngons": sum(len(f) not in (3, 4) for f in faces),
    }


def _run_case(style: dict, version: str, out_dir: Path) -> dict:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    face, shell, mouth, ears, crease_rules = _load_checkpoint_modules(style)
    c, h, y0 = face.C, face.H, face.Y0
    builders = {
        "baseline": shell.build_face,
        "previous": lambda: build_previous_blender(style),
        "candidate": lambda: build_candidate_blender(style),
    }
    build_report = builders[version]()
    face.build_eyes()
    shell_obj = next(o for o in face.PARTS if o.name == "Face shell editable half")
    front_count = shell_obj.get("front_surface_face_count", len(shell_obj.data.polygons))
    crease_edges, crease_counts = crease_rules.assign_creases(
        shell_obj, front_count, h, y0, face.width, c
    )

    _, cage_mirrored_faces = _eval_obj_mesh(shell_obj)
    half_faces = [tuple(p.vertices) for p in shell_obj.data.polygons]

    sub = shell_obj.modifiers.new("Semantic quad surface refinement", "SUBSURF")
    sub.subdivision_type = "CATMULL_CLARK"
    sub.levels = style["surface_subdivision_levels"]
    sub.render_levels = sub.levels
    crease_effect = crease_rules.measure_crease_effect(shell_obj, crease_edges)
    ear_reports = ears.fit_ear_roots(shell_obj)
    oral_report = mouth.validate_oral_clearance(shell_obj)

    verts, faces = _eval_obj_mesh(shell_obj)
    metrics = evaluate_mesh(verts, faces, style)
    aux = _aux_diagnostics(verts, faces, style)
    renders = _render_all_modes(shell_obj, sub, out_dir, version)
    return {
        "build_report": build_report,
        "authoring_polygon_breakdown": {
            "half": _poly_breakdown(half_faces),
            "mirrored": _poly_breakdown(cage_mirrored_faces),
        },
        "evaluated_polygon_breakdown": _poly_breakdown(faces),
        "crease_counts": crease_counts,
        "crease_effect": crease_effect,
        "ear_roots_matched": [len(r["root_positions"]) for r in ear_reports],
        "oral_clearance": oral_report,
        "aux_diagnostics": aux,
        "evaluated_metrics": metrics,
        "renders": renders,
    }


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("output/lower-face-topology-v2"))
    args = parser.parse_args(argv)
    out_root = args.out.resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    results = {}
    summary = {}
    for fixture_name in ("retained_baseline", "faye_straight_tapered"):
        style = load_fixture(fixture_name)
        case_dir = out_root / fixture_name
        runs = {
            ver: _run_case(style, ver, case_dir)
            for ver in ("baseline", "previous", "candidate")
        }
        comparisons = {
            "previous_vs_baseline": compare_metrics(
                runs["baseline"]["evaluated_metrics"], runs["previous"]["evaluated_metrics"]
            ),
            "candidate_vs_baseline": compare_metrics(
                runs["baseline"]["evaluated_metrics"], runs["candidate"]["evaluated_metrics"]
            ),
            "candidate_vs_previous": compare_metrics(
                runs["previous"]["evaluated_metrics"], runs["candidate"]["evaluated_metrics"]
            ),
        }
        results[fixture_name] = {**runs, "comparisons": comparisons}
        summary[fixture_name] = {
            "versions": {
                ver: {
                    "mctc_cv": runs[ver]["evaluated_metrics"]["cross_region"][
                        "mouth_corner_to_chin_area_cv"
                    ],
                    "mctc_max_min": runs[ver]["evaluated_metrics"]["cross_region"][
                        "mouth_corner_to_chin_area_max_over_min"
                    ],
                    "chin_center_density": runs[ver]["evaluated_metrics"]["cross_region"][
                        "chin_center_density_faces_per_cm2"
                    ],
                    "chin_underside_ar_max": runs[ver]["evaluated_metrics"]["cross_region"][
                        "chin_underside_ar_max"
                    ],
                    "boundary_edges": runs[ver]["evaluated_metrics"]["topology"][
                        "boundary_edges"
                    ],
                    "boundary_loops": runs[ver]["aux_diagnostics"]["boundary_loop_count"],
                    "cheek_dihedral_p95_max": [
                        runs[ver]["aux_diagnostics"]["lateral_cheek_dihedral_deg"]["p95_deg"],
                        runs[ver]["aux_diagnostics"]["lateral_cheek_dihedral_deg"]["max_deg"],
                    ],
                    "mouth_corner_min_delta_mm": runs[ver]["aux_diagnostics"][
                        "mouth_corner_depth_deviation_mm"
                    ]["min_delta_mm"],
                    "crease_counts": runs[ver]["crease_counts"],
                    "authoring_mirrored_polys": runs[ver]["authoring_polygon_breakdown"][
                        "mirrored"
                    ],
                }
                for ver in ("baseline", "previous", "candidate")
            },
            "candidate_vs_baseline": comparisons["candidate_vs_baseline"],
        }

    report_path = out_root / "comparison_report_v2.json"
    report_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print("COMPARISON_V2_SUMMARY:", json.dumps(summary, indent=2))
    print("REPORT_PATH:", str(report_path))


if __name__ == "__main__":
    main()
