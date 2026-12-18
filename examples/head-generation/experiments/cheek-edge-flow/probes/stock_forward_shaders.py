"""Emit stock Godot 4.6 Body/Hair stages in a new, isolated review directory.

Do not deploy to a custom POST_LIGHT engine or alter the installed NPR package.
No changes to Face, light(), texture lookups, SDF, or depth/stencil handling.
"""

import argparse
from pathlib import Path


def replace(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Unexpected shader revision at {old!r}")
    return source.replace(old, new)


def body(source):
    # The five inputs have the same default interpolation mode. Write each
    # packed varying as a whole; 4.6 rejects partial vertex-stage assignments.
    fields = {
        "npr_hosiery_domain": "float",
        "npr_equipment_domain": "float",
        "npr_hosiery_rest_position": "vec3",
        "npr_rain_uv": "vec2",
        "npr_rain_receiver": "float",
    }
    source = replace(source, "varying vec3 v_view_dir;", "")
    source = replace(
        source, "v_view_dir = CAMERA_POSITION_WORLD - v_world_position;", ""
    )
    source = replace(
        source,
        "normalize(v_view_dir)",
        "normalize(CAMERA_POSITION_WORLD - v_world_position)",
    )
    for name, kind in fields.items():
        source = replace(source, f"varying {kind} {name};", "")
        head, tail = source.split("void fragment() {")
        if head.count(name + " = ") != (2 if name == "npr_rain_uv" else 1):
            raise ValueError("Unexpected vertex inputs")
        source = (
            head.replace(name + " = ", kind + " " + name + " = ", 1)
            + "void fragment() {"
            + tail
        )
    source = replace(
        source,
        "void vertex() {",
        """varying vec4 review_domains;
varying vec4 review_rest;
void vertex() {""",
    )
    source = replace(
        source,
        "vec3 npr_hosiery_rest_position = CUSTOM0.yzw;",
        """vec3 npr_hosiery_rest_position = CUSTOM0.yzw;
    review_domains = vec4(npr_rain_uv, npr_hosiery_domain, npr_equipment_domain);
    review_rest = vec4(npr_hosiery_rest_position, npr_rain_receiver);""",
    )
    return replace(
        source,
        "void fragment() {",
        """void fragment() {
    vec2 npr_rain_uv = review_domains.xy;
    float npr_hosiery_domain = review_domains.z;
    float npr_equipment_domain = review_domains.w;
    vec3 npr_hosiery_rest_position = review_rest.xyz;
    float npr_rain_receiver = review_rest.w;""",
    )


def hair(source):
    # Unused NDC output; view vectors use the existing world-space position.
    if source.count("v_position_ndc") != 3 or source.count("v_view_dir_ws") != 4:
        raise ValueError("Unexpected hair position consumers")
    source = replace(source, "varying vec4 v_position_ndc;", "")
    source = replace(
        source, "v_position_ndc.xy = (position_cs.xy + position_cs.w) * 0.5;", ""
    )
    source = replace(source, "v_position_ndc.zw = position_cs.zw;", "")
    source = replace(source, "varying vec3 v_view_dir_ws;", "")
    source = replace(
        source,
        "v_view_dir_ws = CAMERA_POSITION_WORLD",
        "vec3 v_view_dir_ws = CAMERA_POSITION_WORLD",
    )
    source = replace(
        source,
        "normalize(v_view_dir_ws)",
        "normalize(CAMERA_POSITION_WORLD - v_position_ws)",
    )
    source = replace(
        source, "varying float v_hair_sheen_factor;", "varying vec2 review_hair_axes;"
    )
    source = replace(source, "varying float v_hair_side_factor;", "")
    source = replace(
        source, "v_hair_sheen_factor = dot(u_npr_hair_sheen_axis, view_ms);", ""
    )
    source = replace(
        source,
        "v_hair_side_factor = dot(u_npr_hair_side_axis, view_ms);",
        "review_hair_axes = vec2(dot(u_npr_hair_sheen_axis, view_ms), dot(u_npr_hair_side_axis, view_ms));",
    )
    return source.replace("v_hair_sheen_factor", "review_hair_axes.x").replace(
        "v_hair_side_factor", "review_hair_axes.y"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shaders", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    outputs = {
        k: fn((args.shaders / k).read_text(encoding="utf-8"))
        for k, fn in (
            ("body/body_npr.gdshader", body),
            ("hair/hair_base_common.gdshaderinc", hair),
        )
    }
    args.output.mkdir()
    for name, code in outputs.items():
        target = args.output / name
        target.parent.mkdir()
        target.write_text(code, encoding="utf-8", newline="\n")
