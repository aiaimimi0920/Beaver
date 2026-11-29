"""Headless Blender 4.3.2 verification and three-view topology renderer."""

import argparse
import builtins
import copy
import importlib
import json
import math
import sys
import types
from pathlib import Path

import bpy
from mathutils import Euler, Vector

HERE = Path(__file__).resolve().parent
HEAD_GEN = HERE.parent
CHECKPOINT = HEAD_GEN / "checkpoints" / "current"
SURFACE = HEAD_GEN / "facial_surface"

if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from fixtures import load_fixture
from metrics import compare_metrics, evaluate_mesh
from topology import build_rebuilt_face_blender


def _load_checkpoint_modules(style: dict):
    for mod_name in (
        "face",
        "shell",
        "mouth",
        "ears",
        "crease_rules",
        "eye_socket",
        "eye_accents",
        "accent_attachment",
        "thin_ribbon",
        "tuft_fit",
        "side_leaf",
        "main_curve",
        "main_flank",
    ):
        sys.modules.pop(mod_name, None)
    builtins.STYLE = copy.deepcopy(style)
    if str(CHECKPOINT) not in sys.path:
        sys.path.insert(0, str(CHECKPOINT))
    use_bow = bool(style["calibration"].get("mouth_seam_bow_height", 0))
    if use_bow:
        if str(SURFACE) not in sys.path:
            sys.path.insert(0, str(SURFACE))
        import source_mouth_templates as smt

        for name in ("face", "mouth", "crease_rules"):
            src = (CHECKPOINT / f"{name}.py").read_text(encoding="utf-8")
            if name == "face":
                src = smt.adapt_mouth_face(src, True)
            else:
                src = smt.adapt_mouth_companions(f"{name}.py", src, True)
            mod = types.ModuleType(name)
            mod.__file__ = str(CHECKPOINT / f"{name}.py")
            sys.modules[name] = mod
            exec(compile(src, mod.__file__, "exec"), mod.__dict__)
    else:
        import face
        import mouth
        import crease_rules
    import shell
    import ears

    return (
        sys.modules["face"],
        shell,
        sys.modules["mouth"],
        ears,
        sys.modules["crease_rules"],
    )


def _setup_render_scene(shell_obj):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = False
    scene.render.resolution_x = 900
    scene.render.resolution_y = 900
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    world = bpy.data.worlds.new("ReviewWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.92, 0.93, 0.95, 1.0)
        bg.inputs["Strength"].default_value = 0.8

    clay = bpy.data.materials.new("ReviewClay")
    clay.use_nodes = True
    bsdf = clay.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.86, 0.81, 0.78, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.75

    wire_mat = bpy.data.materials.new("ReviewWire")
    wire_mat.use_nodes = True
    w_bsdf = wire_mat.node_tree.nodes.get("Principled BSDF")
    if w_bsdf:
        w_bsdf.inputs["Base Color"].default_value = (0.08, 0.10, 0.14, 1.0)
        w_bsdf.inputs["Roughness"].default_value = 0.9

    shell_obj.data.materials.clear()
    shell_obj.data.materials.append(clay)

    # Create a dedicated quad wireframe cage copy so true topology loops read crisply.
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

    for obj in list(bpy.data.objects):
        if obj not in (shell_obj, wire_obj):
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

    cam_data = bpy.data.cameras.new("ReviewCam")
    cam_data.type = "ORTHO"
    cam = bpy.data.objects.new("ReviewCam", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam
    return scene, cam


def _aim_camera(cam, target: Vector, yaw_deg: float, pitch_deg: float, ortho_scale: float):
    dist = 0.8
    yaw = math.radians(yaw_deg)
    pitch = math.radians(pitch_deg)
    direction = Vector(
        (
            math.sin(yaw) * math.cos(pitch),
            -math.cos(yaw) * math.cos(pitch),
            math.sin(pitch),
        )
    )
    cam.location = target + direction * dist
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.ortho_scale = ortho_scale


def _render_views(shell_obj, out_dir: Path, prefix: str) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    scene, cam = _setup_render_scene(shell_obj)
    views = {
        "front": (Vector((0.0, -0.02, 1.655)), 0.0, 0.0, 0.28),
        "oblique45": (Vector((0.0, -0.02, 1.655)), 45.0, 0.0, 0.28),
        "side90": (Vector((0.0, -0.02, 1.655)), 90.0, 0.0, 0.28),
        "lower_closeup": (Vector((0.015, -0.05, 1.568)), 28.0, -14.0, 0.135),
    }
    paths = {}
    for name, (target, yaw, pitch, scale) in views.items():
        _aim_camera(cam, target, yaw, pitch, scale)
        path = out_dir / f"{prefix}_{name}.png"
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        paths[name] = str(path)
    return paths


def _run_case(style: dict, rebuilt: bool, out_dir: Path, prefix: str) -> dict:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    face, shell, mouth, ears, crease_rules = _load_checkpoint_modules(style)
    c, h, y0 = face.C, face.H, face.Y0
    if rebuilt:
        build_report = build_rebuilt_face_blender(style)
    else:
        build_report = shell.build_face()
    face.build_eyes()
    shell_obj = next(o for o in face.PARTS if o.name == "Face shell editable half")
    front_count = shell_obj.get("front_surface_face_count", len(shell_obj.data.polygons))
    crease_edges, crease_counts = crease_rules.assign_creases(
        shell_obj, front_count, h, y0, face.width, c
    )
    sub = shell_obj.modifiers.new("Semantic quad surface refinement", "SUBSURF")
    sub.subdivision_type = "CATMULL_CLARK"
    sub.levels = style["surface_subdivision_levels"]
    sub.render_levels = sub.levels
    crease_effect = crease_rules.measure_crease_effect(shell_obj, crease_edges)
    ear_reports = ears.fit_ear_roots(shell_obj)
    oral_report = mouth.validate_oral_clearance(shell_obj)

    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ev_obj = shell_obj.evaluated_get(dg)
    ev_mesh = ev_obj.to_mesh()
    try:
        verts = [tuple(v.co) for v in ev_mesh.vertices]
        faces = [tuple(p.vertices) for p in ev_mesh.polygons]
    finally:
        ev_obj.to_mesh_clear()

    metrics = evaluate_mesh(verts, faces, style)
    renders = _render_views(shell_obj, out_dir, prefix)
    return {
        "build_report": build_report,
        "crease_counts": crease_counts,
        "crease_effect": crease_effect,
        "ear_roots_matched": [len(r["root_positions"]) for r in ear_reports],
        "oral_clearance": oral_report,
        "evaluated_metrics": metrics,
        "renders": renders,
    }


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("output/lower-face-topology-review"),
    )
    args = parser.parse_args(argv)
    out_root = args.out.resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    results = {}
    for fixture_name in ("retained_baseline", "faye_straight_tapered"):
        style = load_fixture(fixture_name)
        case_dir = out_root / fixture_name
        baseline = _run_case(style, False, case_dir, "baseline")
        rebuilt = _run_case(style, True, case_dir, "rebuilt")
        results[fixture_name] = {
            "baseline": baseline,
            "rebuilt": rebuilt,
            "comparison": compare_metrics(
                baseline["evaluated_metrics"], rebuilt["evaluated_metrics"]
            ),
        }

    report_path = out_root / "comparison_report.json"
    report_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    summary = {k: v["comparison"] for k, v in results.items()}
    print("COMPARISON_SUMMARY:", json.dumps(summary, indent=2))
    print("REPORT_PATH:", str(report_path))


if __name__ == "__main__":
    main()
