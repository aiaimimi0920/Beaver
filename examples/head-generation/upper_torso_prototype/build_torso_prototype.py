"""Blender 5.3 CLI + CPU builder for the reversible neck-shoulder-upper-torso prototype."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

HERE = Path(__file__).resolve().parent
HAIR_PKG = HERE.parent / "procedural_hair"
for _p in (HERE, HAIR_PKG):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from body_diagnostics import (
    compute_cross_section_profile,
    compute_mesh_vertex_identity,
    compute_neck_connection_metrics,
    inspect_cage_poles,
)
from body_performance_schema1 import (
    export_performance_schema1,
    export_soft_tissue_schema1,
    validate_performance_schema1,
    validate_soft_tissue_schema1,
    write_schema1_bundle,
)
from body_skeleton import (
    build_humanoid_skeleton,
    compute_skeleton_skin_weights,
    export_rig_layout_schema1,
    validate_rig_layout_schema1,
)
from body_skin_textures import write_prototype_skin_textures
from dynamics_export import _read_mesh_arrays, save_schema3_dynamics
from glb_body_merge import merge_body
from glb_hair_merge import read_glb
from torso_colliders import refit_dynamics_colliders_to_torso
from torso_mesh import build_control_cage, build_upper_torso_geometry
from torso_params import compute_proportion_report, validate


def _export_body_glb_blender(
    pos: np.ndarray,
    nrm: np.ndarray,
    uv0: np.ndarray,
    tris: np.ndarray,
    skel: dict[str, Any],
    skin_weights: list[list[list[float | int]]],
    out_glb: Path,
    out_blend: Path,
    pos_hand_open: np.ndarray | None = None,
    pos_hand_canonical: np.ndarray | None = None,
) -> None:
    import bpy
    from mathutils import Vector

    bpy.ops.wm.read_factory_settings(use_empty=True)
    mesh = bpy.data.meshes.new("UpperTorsoProto")
    mesh.from_pydata(pos.tolist(), [], tris.tolist())
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    uv_layer = mesh.uv_layers.new(name="UVMap")
    loop_vi = np.array([lp.vertex_index for lp in mesh.loops], dtype=np.int32)
    uv_flat = uv0[loop_vi].copy()
    uv_flat[:, 1] = 1.0 - uv_flat[:, 1]
    uv_layer.data.foreach_set("uv", uv_flat.reshape(-1).tolist())
    mesh.normals_split_custom_set_from_vertices(nrm.tolist())
    mesh.update()

    obj = bpy.data.objects.new("Body", mesh)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)

    # Author runtime HandOpen morph target (relaxed -> open/spread fingers, 0 extra bones, Schema-1 compatible!)
    if pos_hand_open is not None and len(pos_hand_open) == len(pos):
        obj.shape_key_add(name="Basis", from_mix=False)
        sk = obj.shape_key_add(name="HandOpen", from_mix=False)
        sk.value = 0.0
        sk.data.foreach_set(
            "co",
            np.asarray(pos_hand_open, dtype=np.float32).reshape(-1).tolist(),
        )
        if pos_hand_canonical is not None and len(pos_hand_canonical) == len(pos):
            sk_can = obj.shape_key_add(name="HandCanonical", from_mix=False)
            sk_can.value = 0.0
            sk_can.data.foreach_set(
                "co",
                np.asarray(pos_hand_canonical, dtype=np.float32).reshape(-1).tolist(),
            )

    # Export unskinned Body mesh for NPRCharacter GLB merge first (preserves NodePath("Body") contract!)
    bpy.ops.export_scene.gltf(
        filepath=str(out_glb),
        export_format="GLB",
        use_selection=True,
        export_apply=False,
        export_normals=True,
        export_tangents=True,
        export_texcoords=True,
        export_morph=True,
        export_morph_normal=False,
        export_morph_tangent=False,
        export_materials="NONE",
    )

    # Author canonical 16-bone Humanoid Armature + normalized Vertex Groups in the .blend source!
    arm_data = bpy.data.armatures.new("BeaverHumanoidRig")
    rig_obj = bpy.data.objects.new("BeaverHumanoidRig", arm_data)
    bpy.context.scene.collection.objects.link(rig_obj)
    bpy.context.view_layer.objects.active = rig_obj
    bpy.ops.object.mode_set(mode="EDIT")
    for bname, bparent, h_zup, t_zup in skel["bones_zup"]:
        eb = arm_data.edit_bones.new(bname)
        eb.head = Vector(h_zup.tolist())
        eb.tail = Vector(t_zup.tolist())
        if bparent:
            eb.parent = arm_data.edit_bones[bparent]
    bpy.ops.object.mode_set(mode="OBJECT")

    vgroups = {b[0]: obj.vertex_groups.new(name=b[0]) for b in skel["bones_zup"]}
    bnames = [b[0] for b in skel["bones_zup"]]
    for vi, infs in enumerate(skin_weights):
        for bi, w in infs:
            vgroups[bnames[int(bi)]].add([vi], float(w), "REPLACE")
    mod = obj.modifiers.new(name="Armature", type="ARMATURE")
    mod.object = rig_obj
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))


def run_build(
    base_glb: Path,
    output_dir: Path,
    overrides: dict[str, Any] | None = None,
    base_dynamics: Path | None = None,
    preset: str = "anime_standard",
    imported_body_yup: np.ndarray | None = None,
    distributed_elbow: bool = True,
    arm_profile: str = "v29",
) -> dict[str, Any]:
    """Generate the reversible 6-head A-pose base body merged onto a frozen Face+Hair GLB."""
    output_dir.mkdir(parents=True, exist_ok=True)
    base_bytes = base_glb.read_bytes()
    doc, bin_b = read_glb(base_bytes)
    face_yup, face_tris = _read_mesh_arrays(doc, bin_b, "Face")
    face_zup = np.column_stack([face_yup[:, 0], -face_yup[:, 2], face_yup[:, 1]])
    chin_z = float(face_zup[:, 2].min())

    params = validate(overrides, preset=preset)
    skel = build_humanoid_skeleton(chin_z, params, arm_profile=arm_profile)
    rig_layout = export_rig_layout_schema1(skel)
    rig_errors = validate_rig_layout_schema1(rig_layout)
    if rig_errors:
        raise RuntimeError(f"Invalid humanoid rig_layout_v1: {rig_errors}")
    (output_dir / "rig_layout_v1.json").write_text(
        json.dumps(rig_layout, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    cage_pos, cage_quads = build_control_cage(
        face_zup,
        params,
        distributed_elbow=distributed_elbow,
        arm_profile=arm_profile,
    )
    pos, nrm, uv0, tris = build_upper_torso_geometry(
        face_zup,
        params,
        face_tris=face_tris,
        distributed_elbow=distributed_elbow,
        hand_pose="relaxed",
        arm_profile=arm_profile,
    )
    pos_open, _, _, _ = build_upper_torso_geometry(
        face_zup,
        params,
        face_tris=face_tris,
        distributed_elbow=distributed_elbow,
        hand_pose="open",
        arm_profile=arm_profile,
    )
    pos_canonical = None
    if arm_profile in ("v30", "v31"):
        pos_canonical, _, _, _ = build_upper_torso_geometry(
            face_zup,
            params,
            face_tris=face_tris,
            distributed_elbow=distributed_elbow,
            hand_pose="canonical",
            arm_profile=arm_profile,
        )
    skin_weights = compute_skeleton_skin_weights(pos, skel, arm_profile=arm_profile)
    prop_report = compute_proportion_report(face_zup, pos, params)
    cross_sections = compute_cross_section_profile(face_zup, pos, params)
    pole_audit = inspect_cage_poles(cage_pos, cage_quads, chin_z, params)
    neck_metrics = compute_neck_connection_metrics(
        face_zup, pos, params, face_tris=face_tris, body_tris=tris
    )
    vertex_identity = compute_mesh_vertex_identity(pos, tris)

    tmp_body_glb = output_dir / "_tmp_body_only.glb"
    out_blend = output_dir / "upper_torso_prototype.blend"
    _export_body_glb_blender(
        pos,
        nrm,
        uv0,
        tris,
        skel,
        skin_weights,
        tmp_body_glb,
        out_blend,
        pos_hand_open=pos_open,
        pos_hand_canonical=pos_canonical,
    )

    merged_bytes, merge_rep = merge_body(base_bytes, tmp_body_glb.read_bytes())
    tmp_body_glb.unlink(missing_ok=True)
    if not (
        merge_rep["frozen_roles"].get("Face")
        and merge_rep["frozen_roles"].get("Hair")
        and merge_rep["original_binary_prefix_preserved"]
    ):
        raise RuntimeError(f"Frozen Face/Hair check failed: {merge_rep}")

    out_glb = output_dir / "aster_torso_proto.glb"
    out_glb.write_bytes(merged_bytes)
    write_prototype_skin_textures(output_dir)

    m_doc, m_bin = read_glb(merged_bytes)
    glb_body_yup, _ = _read_mesh_arrays(m_doc, m_bin, "Body")
    _, _ = _read_mesh_arrays(m_doc, m_bin, "Face")
    glb_hair_yup, _ = _read_mesh_arrays(m_doc, m_bin, "Hair")
    target_body_yup = (
        imported_body_yup if imported_body_yup is not None else glb_body_yup
    )
    perf_data, perf_meta = export_performance_schema1(
        target_body_yup,
        len(face_yup),
        len(glb_hair_yup),
        pos,
        skin_weights,
        skel,
    )
    soft_data = export_soft_tissue_schema1(len(target_body_yup))
    v_counts = (len(target_body_yup), len(face_yup), len(glb_hair_yup))
    perf_errors = validate_performance_schema1(perf_data, v_counts)
    soft_errors = validate_soft_tissue_schema1(soft_data, len(target_body_yup))
    if perf_errors or soft_errors:
        raise RuntimeError(f"Invalid Schema-1 export: {perf_errors} {soft_errors}")
    write_schema1_bundle(output_dir, perf_data, soft_data)

    dyn_src = base_dynamics or (base_glb.parent / "hair_dynamic_v1.json")
    dyn_refitted = False
    if dyn_src.exists():
        dyn_in = json.loads(dyn_src.read_text(encoding="utf-8"))
        dyn_out = refit_dynamics_colliders_to_torso(
            dyn_in,
            pos,
            face_zup,
            params,
            body_vertex_count=len(target_body_yup),
        )
        save_schema3_dynamics(dyn_out, output_dir / "hair_dynamic_v1.json")
        dyn_refitted = True

    report = {
        "prototype": "anime_fullbody_v5",
        "preset": preset,
        "reversible": True,
        "parameters": params,
        "geometry": {
            "vertex_count": len(pos),
            "glb_body_vertex_count": len(glb_body_yup),
            "triangle_count": len(tris),
            "vertex_identity": vertex_identity,
        },
        "proportions": prop_report,
        "cross_sections": cross_sections,
        "neck_connection": neck_metrics,
        "pole_audit": pole_audit,
        "merge": merge_rep,
        "rig_layout_schema1_bones": len(rig_layout["bones"]),
        "performance_schema1": perf_meta,
        "dynamics_colliders_refitted": dyn_refitted,
    }
    (output_dir / "torso_proportion_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        f"TORSO_PROTO_OK verts={len(pos)} tris={len(tris)} "
        f"sh_w={prop_report['shoulder_width_mm']}mm nk_w={prop_report['neck_width_mm']}mm "
        f"sh/skull={prop_report['shoulder_to_skull_width_ratio']} "
        f"tuck_above_chin={prop_report['neck_tuck_above_chin_mm']}mm "
        f"frozen={merge_rep['frozen_roles']}"
    )
    return report


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-glb", required=True)
    ap.add_argument("--output-dir", required=True)
    ap.add_argument("--overrides-json", default="")
    ap.add_argument("--base-dynamics", default="")
    ap.add_argument("--preset", default="anime_standard")
    ap.add_argument("--arm-profile", default="v29", choices=("v28", "v29", "v30", "v31"))
    ap.add_argument("--imported-body-verts-bin", default="")
    ap.add_argument("--legacy-pinch-elbow", action="store_true")
    args = ap.parse_args(argv)
    ov = json.loads(args.overrides_json) if args.overrides_json else None
    bd = Path(args.base_dynamics) if args.base_dynamics else None
    imp_body = (
        np.fromfile(args.imported_body_verts_bin, dtype=np.float32).reshape(-1, 3)
        if args.imported_body_verts_bin
        else None
    )
    run_build(
        Path(args.base_glb),
        Path(args.output_dir),
        ov,
        bd,
        preset=args.preset,
        imported_body_yup=imp_body,
        distributed_elbow=not args.legacy_pinch_elbow,
        arm_profile=args.arm_profile,
    )


if __name__ == "__main__":
    main()
