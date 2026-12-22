"""Binary glTF Hair replacement preserving frozen Body and Face (+ all morphs) bit-for-bit."""

from __future__ import annotations

import copy
import json
import struct


def read_glb(raw: bytes) -> tuple[dict, bytes]:
    """Parse a glTF 2.0 binary buffer into (json_doc, bin_chunk)."""
    if len(raw) < 20 or raw[:4] != b"glTF":
        raise ValueError("Invalid GLB header")
    jlen = struct.unpack_from("<I", raw, 12)[0]
    doc = json.loads(raw[20 : 20 + jlen].decode("utf-8"))
    start = 20 + jlen
    if len(raw) > start + 8:
        blen = struct.unpack_from("<I", raw, start)[0]
        return doc, raw[start + 8 : start + 8 + blen]
    return doc, b""


def _shift_texture_indices(value, offset: int) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            if k.endswith("Texture") and isinstance(v, dict) and "index" in v:
                v["index"] += offset
            else:
                _shift_texture_indices(v, offset)
    elif isinstance(value, list):
        for item in value:
            _shift_texture_indices(item, offset)


def merge_hair(base_raw: bytes, hair_raw: bytes) -> tuple[bytes, dict]:
    """Replace ONLY the Hair node mesh in base_raw; preserve Body and Face bit-for-bit."""
    base, oldbin = read_glb(base_raw)
    new, newbin = read_glb(hair_raw)
    before = copy.deepcopy(base)
    if len(base["buffers"]) != 1 or len(new["buffers"]) != 1:
        raise ValueError("Expected single-buffer GLB inputs")

    # 4-byte align oldbin before appending newbin
    pad_old = (-len(oldbin)) % 4
    old_padded = oldbin + (b"\x00" * pad_old)
    offset = len(old_padded)

    vo = len(base.get("bufferViews", []))
    ao = len(base.get("accessors", []))
    io = len(base.get("images", []))
    so = len(base.get("samplers", []))
    to = len(base.get("textures", []))
    mo = len(base.get("materials", []))

    for bv in new.get("bufferViews", []):
        bv = copy.deepcopy(bv)
        bv["buffer"] = 0
        bv["byteOffset"] = bv.get("byteOffset", 0) + offset
        base.setdefault("bufferViews", []).append(bv)

    for acc in new.get("accessors", []):
        acc = copy.deepcopy(acc)
        if "bufferView" in acc:
            acc["bufferView"] += vo
        if "sparse" in acc:
            for key in ("indices", "values"):
                acc["sparse"][key]["bufferView"] += vo
        base.setdefault("accessors", []).append(acc)

    for im in new.get("images", []):
        im = copy.deepcopy(im)
        if "bufferView" in im:
            im["bufferView"] += vo
        if "uri" in im:
            raise ValueError("Self-contained GLB required")
        base.setdefault("images", []).append(im)

    base.setdefault("samplers", []).extend(copy.deepcopy(new.get("samplers", [])))

    for tex in new.get("textures", []):
        tex = copy.deepcopy(tex)
        if "source" in tex:
            tex["source"] += io
        if "sampler" in tex:
            tex["sampler"] += so
        for ext in tex.get("extensions", {}).values():
            if isinstance(ext, dict) and "source" in ext:
                ext["source"] += io
        base.setdefault("textures", []).append(tex)

    for mat in new.get("materials", []):
        mat = copy.deepcopy(mat)
        _shift_texture_indices(mat, to)
        base.setdefault("materials", []).append(mat)

    if len(new.get("meshes", [])) != 1:
        raise ValueError("Hair export GLB must contain exactly one mesh")
    hair_mesh = copy.deepcopy(new["meshes"][0])
    if len(hair_mesh.get("primitives", [])) != 1:
        raise ValueError("Hair mesh must contain exactly one primitive")
    prim = hair_mesh["primitives"][0]
    prim["attributes"] = {k: v + ao for k, v in prim["attributes"].items()}
    if "indices" in prim:
        prim["indices"] += ao
    if "material" in prim:
        prim["material"] += mo
    if "targets" in prim:
        prim["targets"] = [{k: v + ao for k, v in t.items()} for t in prim["targets"]]

    hair_mesh_idx = next(
        (n["mesh"] for n in base["nodes"] if n.get("name") == "Hair"), None
    )
    if hair_mesh_idx is None:
        raise ValueError("Base GLB is missing Hair node")
    base["meshes"][hair_mesh_idx] = hair_mesh

    for key in ("extensionsUsed", "extensionsRequired"):
        if key in new:
            base[key] = sorted(set(base.get(key, []) + new[key]))

    frozen = {}
    for role in ("Body", "Face"):
        idx = next(n["mesh"] for n in base["nodes"] if n.get("name") == role)
        frozen[role] = base["meshes"][idx] == before["meshes"][idx]
        if not frozen[role]:
            raise RuntimeError(f"Unexpected mutation of frozen role {role}")

    bin_all = old_padded + newbin
    bin_all += b"\x00" * (-len(bin_all) % 4)
    base["buffers"][0]["byteLength"] = len(bin_all)

    j_bytes = json.dumps(base, separators=(",", ":")).encode("utf-8")
    j_bytes += b" " * (-len(j_bytes) % 4)
    total = 12 + 8 + len(j_bytes) + 8 + len(bin_all)
    raw = (
        struct.pack("<III", 0x46546C67, 2, total)
        + struct.pack("<II", len(j_bytes), 0x4E4F534A)
        + j_bytes
        + struct.pack("<II", len(bin_all), 0x004E4942)
        + bin_all
    )
    return raw, {
        "frozen_roles": frozen,
        "original_binary_prefix_preserved": bin_all[: len(oldbin)] == oldbin,
        "hair_attributes": sorted(prim["attributes"].keys()),
    }


def write_hair_definition_tres(
    res_prefix: str,
    params: dict[str, float],
    palette: dict[str, tuple[float, float, float]],
    *,
    has_sdf360: bool = True,
    hair_dynamics_path: str = "",
) -> str:
    """Emit a Godot 4 NPRCharacterDefinition .tres enabling hair anisotropy, effects & UV2 outlines."""
    p = res_prefix.rstrip("/")
    hr, hg, hb = palette["highlight_rgb"]
    sr, sg, sb = palette["silhouette_rgb"]
    orr, org, orb = palette.get("outline_rgb", (0.17, 0.25, 0.36))
    aniso_s = params["anisotropy_strength"]
    aniso_r = params["anisotropy_roughness"]
    aniso_sh = params["anisotropy_shift"]
    sil_s = params["silhouette_strength"]
    mat_script = (
        "res://addons/npr_character_frame/shaders/face/sdf360/sdf_materials.gd"
        if has_sdf360
        else "res://addons/npr_character_frame/npr_character_materials.gd"
    )
    sdf_ext = (
        f'[ext_resource type="Texture2D" path="{p}/sdf/face_sdf360.png" id="sdf360_atlas"]\n'
        if has_sdf360
        else ""
    )
    sdf_prop = 'face_sdf360 = ExtResource("sdf360_atlas")\n' if has_sdf360 else ""
    s_arr = ", ".join([f"{aniso_s:.4f}"] * 8)
    r_arr = ", ".join([f"{aniso_r:.4f}"] * 8)
    sh_arr = ", ".join([f"{aniso_sh:.4f}"] * 8)
    out_arr = ", ".join([f"{orr:.4f}, {org:.4f}, {orb:.4f}, 1"] * 8)

    dyn_prop = (
        f'hair_dynamics_data_path = "{hair_dynamics_path}"\n'
        if hair_dynamics_path
        else ""
    )
    return f"""[gd_resource type="Resource" script_class="NPRCharacterDefinition" format=3]

[ext_resource type="Script" path="res://addons/npr_character_frame/npr_character_definition.gd" id="1"]
[ext_resource type="PackedScene" path="{p}/aster_head.glb" id="2"]
[ext_resource type="Script" path="{mat_script}" id="3"]
[ext_resource type="Script" path="res://addons/npr_character_frame/runtime/npr_material_profile.gd" id="prof_script"]
[ext_resource type="Texture2D" path="res://assets/aster/textures/body_base.png" id="4"]
[ext_resource type="Texture2D" path="res://assets/aster/textures/body_ilm.png" id="5"]
[ext_resource type="Texture2D" path="res://assets/aster/textures/body_lut.png" id="6"]
[ext_resource type="Texture2D" path="res://assets/aster/textures/body_ramp.png" id="7"]
[ext_resource type="Texture2D" path="res://assets/aster/textures/body_cool_ramp.png" id="8"]
[ext_resource type="Texture2D" path="{p}/face_base.png" id="9"]
[ext_resource type="Texture2D" path="{p}/face_ilm.png" id="10"]
[ext_resource type="Texture2D" path="{p}/face_map.png" id="11"]
[ext_resource type="Texture2D" path="res://assets/aster/textures/face_ramp.png" id="12"]
[ext_resource type="Texture2D" path="{p}/hair_base.png" id="13"]
[ext_resource type="Texture2D" path="{p}/hair_ilm.png" id="14"]
[ext_resource type="Texture2D" path="{p}/hair_effects.png" id="hair_fx"]
[ext_resource type="Texture2D" path="res://assets/aster/textures/hair_ramp.png" id="15"]
[ext_resource type="Texture2D" path="res://assets/aster/textures/hair_cool_ramp.png" id="16"]
{sdf_ext}
[sub_resource type="Resource" id="Materials"]
script = ExtResource("3")
body_base = ExtResource("4")
body_ilm = ExtResource("5")
body_lut = ExtResource("6")
body_ramp = ExtResource("7")
body_cool_ramp = ExtResource("8")
face_base = ExtResource("9")
face_ilm = ExtResource("10")
face_map = ExtResource("11")
face_outline_control = ExtResource("11")
face_ramp = ExtResource("12")
sdf_on_uv2 = true
{sdf_prop}hair_base = ExtResource("13")
hair_ilm = ExtResource("14")
hair_effects = ExtResource("hair_fx")
hair_ramp = ExtResource("15")
hair_cool_ramp = ExtResource("16")
hair_outline_smooth_normal_source = 2

[sub_resource type="Resource" id="Profile"]
script = ExtResource("prof_script")
region_outline_enabled = true
outline_colors = PackedColorArray({out_arr})
hair_anisotropy_enabled = true
hair_anisotropy_strengths = PackedFloat32Array({s_arr})
hair_anisotropy_roughness = PackedFloat32Array({r_arr})
hair_anisotropy_shifts = PackedFloat32Array({sh_arr})
hair_anisotropy_color = Color({hr:.4f}, {hg:.4f}, {hb:.4f}, 1)
hair_anisotropy_global_strength = 1.0
hair_silhouette_strength = {sil_s:.4f}
hair_silhouette_power = 2.2
hair_silhouette_tint = Color({sr:.4f}, {sg:.4f}, {sb:.4f}, 1)

[resource]
script = ExtResource("1")
model_scene = ExtResource("2")
material_set = SubResource("Materials")
material_profile = SubResource("Profile")
{dyn_prop}display_height = 0.0
"""
