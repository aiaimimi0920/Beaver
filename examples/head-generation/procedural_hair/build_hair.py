"""Blender 5.3 entry script: build procedural anime hair, textures, and merged aster_head.glb."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from dynamics_export import build_schema3_dynamics, save_schema3_dynamics
from glb_hair_merge import merge_hair, write_hair_definition_tres
from layered_style import generate_layered_strands
from parameters import resolve_palette, validate
from recipe import load_recipe
from recipe_eval import evaluate_recipe
from skull_fit import build_inner_cap, clear_curve_outside_face, fit_skull
from strand_loft import (
    VertexOwnership,
    assemble_mesh,
    loft_strand,
    oct_encode,
    sample_adaptive_curve,
)
from textures import save_hair_textures


def _measure_geometry(
    pos: np.ndarray,
    nrm: np.ndarray,
    uv0: np.ndarray,
    tris: np.ndarray,
    skull,
    strand_count: int,
    extra: dict | None = None,
) -> dict:
    """Validate finite areas and compute quantitative Face/ear clearance metrics."""
    if not (
        np.isfinite(pos).all() and np.isfinite(nrm).all() and np.isfinite(uv0).all()
    ):
        raise ValueError("Nonfinite hair geometry generated")
    p0, p1, p2 = pos[tris[:, 0]], pos[tris[:, 1]], pos[tris[:, 2]]
    areas = 0.5 * np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=1)
    min_area = float(areas.min())
    if min_area <= 1e-12:
        raise ValueError(f"Degenerate hair triangle detected: min_area={min_area}")

    front_face = skull.face_points[
        (skull.face_points[:, 1] < -0.045)
        & (skull.face_points[:, 2] >= skull.chin_z + 0.015)
        & (skull.face_points[:, 2] <= skull.brow_z + 0.025)
    ]
    hair_front = pos[(pos[:, 1] < -0.045) & (pos[:, 2] <= skull.brow_z + 0.025)]
    inside_face_verts = 0
    if len(front_face) and len(hair_front):
        for hp in hair_front:
            d2 = np.einsum("ij,ij->i", front_face - hp, front_face - hp)
            ni = int(np.argmin(d2))
            if float(d2[ni]) < 0.010**2 and float(
                np.linalg.norm(hp - skull.center)
            ) < float(np.linalg.norm(front_face[ni] - skull.center)):
                inside_face_verts += 1

    ez0, ez1 = skull.ear_z_range
    ey0, ey1 = skull.ear_y_range
    ear_zone = pos[
        (np.abs(pos[:, 0]) > 0.088)
        & (np.abs(pos[:, 0]) < skull.ear_x_max - 0.001)
        & (pos[:, 1] >= ey0)
        & (pos[:, 1] <= ey1)
        & (pos[:, 2] >= ez0)
        & (pos[:, 2] <= ez1)
    ]
    metrics = {
        "strand_count": strand_count,
        "vertex_count": len(pos),
        "triangle_count": len(tris),
        "min_triangle_area_m2": min_area,
        "inside_front_face_vertices": inside_face_verts,
        "inside_ear_vertices": len(ear_zone),
        "bbox_min_mm": [round(float(x * 1000.0), 1) for x in pos.min(0)],
        "bbox_max_mm": [round(float(x * 1000.0), 1) for x in pos.max(0)],
    }
    if extra:
        metrics.update(extra)
    return metrics


def build_hair_geometry(
    face_points: np.ndarray, params: dict[str, float]
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict]:
    """Generate complete Hair triangle mesh using legacy layered style (CPU-only)."""
    skull = fit_skull(face_points)
    cap = build_inner_cap(skull, params["crown_loft_m"], params["part_offset_m"])
    specs = generate_layered_strands(skull, params)
    parts = [cap]
    for s in specs:
        raw_curve, arc_u = sample_adaptive_curve(
            s.points, s.samples, params["adaptive_curvature_weight"]
        )
        safe_curve = clear_curve_outside_face(
            raw_curve,
            skull,
            thickness_m=s.thickness_m,
            min_clearance=0.0050 if s.uv_band != 3 else 0.0030,
            clear_ears=True,
        )
        parts.append(
            loft_strand(
                s, skull.center, curve_override=safe_curve, arc_u_override=arc_u
            )
        )
    pos, nrm, uv0, _, tris = assemble_mesh(parts)
    geo_nrm = np.vstack([p[3] for p in parts])
    nrm_yup = np.stack([geo_nrm[:, 0], geo_nrm[:, 2], -geo_nrm[:, 1]], axis=-1)
    uv2_gltf = oct_encode(nrm_yup)
    metrics = _measure_geometry(pos, nrm, uv0, tris, skull, len(specs))
    return pos, nrm, uv0, uv2_gltf, tris, metrics


def build_recipe_geometry(
    face_points: np.ndarray,
    recipe: dict,
    *,
    body_points: np.ndarray | None = None,
    lod_level: int = 0,
) -> tuple[
    np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, VertexOwnership, dict
]:
    """Generate Hair triangle mesh & per-vertex ownership from any declarative HairRecipe."""
    skull = fit_skull(face_points)
    pos, nrm, uv0, geo_nrm, tris, ownership, info = evaluate_recipe(
        recipe, skull, body_points=body_points, lod_level=lod_level
    )
    nrm_yup = np.stack([geo_nrm[:, 0], geo_nrm[:, 2], -geo_nrm[:, 1]], axis=-1)
    uv2_gltf = oct_encode(nrm_yup)
    metrics = _measure_geometry(
        pos, nrm, uv0, tris, skull, info["total_lock_count"], extra=info
    )
    return pos, nrm, uv0, uv2_gltf, tris, ownership, metrics


def run_blender_build(
    base_glb: Path,
    out_dir: Path,
    res_prefix: str,
    overrides: dict[str, float] | None = None,
    palette_overrides: dict[str, tuple[float, float, float]] | None = None,
    *,
    recipe_path: Path | None = None,
    lod_level: int = 0,
    has_sdf360: bool = True,
    emit_dynamics: bool = False,
) -> dict:
    """Build procedural Hair in Blender 5.3, export tangents/UVs/normals, and merge into GLB."""
    import bpy

    recipe = load_recipe(recipe_path) if recipe_path else None
    if recipe is not None:
        params = validate({**recipe["params"], **(overrides or {})})
        recipe["params"] = params
        pal_src = {k: tuple(v) for k, v in recipe["palette"].items()}
        if palette_overrides:
            pal_src.update(palette_overrides)
        palette = resolve_palette(pal_src)
        style_name = recipe["style_id"]
    else:
        params = validate(overrides)
        palette = resolve_palette(palette_overrides)
        style_name = "layered-feather-bob"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Read exact Face & Body neutral vertices from base_glb
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(base_glb))
    face_obj = bpy.data.objects.get("Face")
    if face_obj is None:
        raise ValueError(f"Missing Face object in {base_glb}")
    face_pts = np.array([v.co[:] for v in face_obj.data.vertices], dtype=np.float64)
    body_obj = bpy.data.objects.get("Body")
    body_pts = (
        np.array([v.co[:] for v in body_obj.data.vertices], dtype=np.float64)
        if body_obj is not None
        else None
    )

    # 2. Build pure procedural hair geometry & textures
    ownership = None
    if recipe is not None:
        pos, nrm, uv0, uv2_gltf, tris, ownership, metrics = build_recipe_geometry(
            face_pts, recipe, body_points=body_pts, lod_level=lod_level
        )
    else:
        pos, nrm, uv0, uv2_gltf, tris, metrics = build_hair_geometry(face_pts, params)
    tex_paths = save_hair_textures(out_dir, palette, params, size=1024)

    # 3. Create clean Blender Hair mesh object with custom normals, UV0, UV2, and white COLOR_0
    bpy.ops.wm.read_factory_settings(use_empty=True)
    me = bpy.data.meshes.new("Hair")
    me.from_pydata(pos.tolist(), [], tris.tolist())
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))

    # UV0: strand-aligned (u=root->tip, v=band/width)
    uv_layer0 = me.uv_layers.new(name="UVMap")
    loops_v = np.empty(len(me.loops), dtype=np.int32)
    me.loops.foreach_get("vertex_index", loops_v)
    uv0_loops = uv0[loops_v].astype(np.float32)
    uv_layer0.data.foreach_set("uv", uv0_loops.ravel())

    # UV2 (TEXCOORD_1): flip V here because glTF export flips V = 1 - v_blender,
    # while face_outline_pixels.gdshader reads raw UV2 without flipping!
    uv_layer1 = me.uv_layers.new(name="UVMap.001")
    uv2_bl = np.stack([uv2_gltf[:, 0], 1.0 - uv2_gltf[:, 1]], axis=-1).astype(
        np.float32
    )
    uv_layer1.data.foreach_set("uv", uv2_bl[loops_v].ravel())

    # Vertex color Color = white RGBA (required by npr_part_visible)
    col = me.color_attributes.new(name="Color", type="BYTE_COLOR", domain="CORNER")
    col.data.foreach_set("color", np.ones((len(me.loops), 4), dtype=np.float32).ravel())

    # Custom blended anime shading normals
    me.normals_split_custom_set_from_vertices(nrm.tolist())
    me.update()

    # Bind single Hair PBR material referencing hair_base.png + vertex Color so glTF exports
    # valid material, tangents, and white COLOR_0 (required by npr_part_visible)
    mat = bpy.data.materials.new(name="Hair")
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    tex_node = mat.node_tree.nodes.new("ShaderNodeTexImage")
    tex_node.image = bpy.data.images.load(str(tex_paths["hair_base.png"]))
    vcol_node = mat.node_tree.nodes.new("ShaderNodeVertexColor")
    vcol_node.layer_name = "Color"
    mix_node = mat.node_tree.nodes.new("ShaderNodeMix")
    mix_node.data_type = "RGBA"
    mix_node.blend_type = "MULTIPLY"
    mix_node.inputs["Factor"].default_value = 1.0
    mat.node_tree.links.new(tex_node.outputs["Color"], mix_node.inputs["A"])
    mat.node_tree.links.new(vcol_node.outputs["Color"], mix_node.inputs["B"])
    mat.node_tree.links.new(mix_node.outputs["Result"], bsdf.inputs["Base Color"])
    me.materials.append(mat)

    obj = bpy.data.objects.new("Hair", me)
    bpy.context.collection.objects.link(obj)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    # Save editable hair blend for inspection
    bpy.ops.wm.save_as_mainfile(
        filepath=str(out_dir / "procedural_hair.blend"), check_existing=False
    )

    # Export standalone Hair GLB with tangents, UVs, and custom normals
    tmp_glb = out_dir / "_hair_only.glb"
    bpy.ops.export_scene.gltf(
        filepath=str(tmp_glb),
        export_format="GLB",
        use_selection=True,
        export_texcoords=True,
        export_normals=True,
        export_tangents=True,
        export_yup=True,
        export_materials="EXPORT",
    )

    # 4. Merge Hair into base aster_head.glb (Body & Face + morphs bit-for-bit frozen)
    merged_bytes, merge_report = merge_hair(base_glb.read_bytes(), tmp_glb.read_bytes())
    (out_dir / "aster_head.glb").write_bytes(merged_bytes)
    tmp_glb.unlink()

    # 5. Optional automatic Beaver Schema 3 hair dynamics export (chains + weights + BVH)
    dyn_summary = None
    dyn_res_path = ""
    if emit_dynamics and ownership is not None:
        dyn_data = build_schema3_dynamics(
            merged_bytes, pos, ownership, style_id=style_name
        )
        save_schema3_dynamics(dyn_data, out_dir / "hair_dynamic_v1.json")
        dyn_res_path = res_prefix.rstrip("/") + "/hair_dynamic_v1.json"
        dyn_summary = {
            "schema": dyn_data["schema"],
            "bone_count": len(dyn_data["bones"]),
            "chain_count": len(dyn_data["chains"]),
            "chain_names": [c["name"] for c in dyn_data["chains"]],
            "weighted_hair_vertices": len(dyn_data["weights"]["2"]),
            "bvh_origin": dyn_data["head_surface"]["bvh_origin"],
            "collider_count": len(dyn_data["colliders"]),
        }

    # 6. Emit Godot 4 aster_definition.tres wiring anisotropy + hair_effects + UV2 outlines (+ dynamics)
    tres_text = write_hair_definition_tres(
        res_prefix,
        params,
        palette,
        has_sdf360=has_sdf360,
        hair_dynamics_path=dyn_res_path,
    )
    (out_dir / "aster_definition.tres").write_text(tres_text, encoding="utf-8")

    report = {
        "style": style_name,
        "lod_level": lod_level,
        "parameters": params,
        "palette": {k: list(v) for k, v in palette.items()},
        "geometry": metrics,
        "merge": merge_report,
        "dynamics": dyn_summary,
    }
    (out_dir / "hair_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-glb", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--res-prefix", required=True)
    parser.add_argument("--recipe", type=Path, default=None)
    parser.add_argument("--lod", type=int, default=0, choices=(0, 1, 2))
    parser.add_argument("--emit-dynamics", action="store_true")
    parser.add_argument("--overrides-json", type=Path, default=None)
    parser.add_argument("--no-sdf360", action="store_true")
    # Blender passes script args after "--"
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    args = parser.parse_args(argv)
    overrides = (
        json.loads(args.overrides_json.read_text(encoding="utf-8"))
        if args.overrides_json
        else None
    )
    report = run_blender_build(
        args.base_glb,
        args.output_dir,
        args.res_prefix,
        overrides,
        recipe_path=args.recipe,
        lod_level=args.lod,
        has_sdf360=not args.no_sdf360,
        emit_dynamics=args.emit_dynamics,
    )
    print(
        f"PROCEDURAL_HAIR_OK style={report['style']} lod={report['lod_level']} "
        f"strands={report['geometry']['strand_count']} "
        f"verts={report['geometry']['vertex_count']} tris={report['geometry']['triangle_count']} "
        f"inside_face={report['geometry']['inside_front_face_vertices']} "
        f"inside_ear={report['geometry']['inside_ear_vertices']}"
    )


if __name__ == "__main__":
    main()
