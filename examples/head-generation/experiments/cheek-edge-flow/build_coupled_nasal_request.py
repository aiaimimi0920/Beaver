"""Build an opt-in Beaver nose profile request from a verified head recipe.

This stage extends the generator, not an already exported mesh. It accepts the
current full authored-face request format and rejects unsupported stage layouts.
"""

import argparse
import ast
import base64
import copy
import hashlib
import json
import zlib
from pathlib import Path

STAGE_EXEC = (
    'exec(compile(_pipeline_stage_source, _pipeline_stage_name, "exec"), globals())'
)
HOOK = '        data.normals_split_custom_set(corner_normals)\n        report["flat_geometric_triangles"]'
INSERT = (
    '        report["coupled_nasal_profile"] = _profile_module.apply_coupled_nose('
    'data, corner_normals, report["nose_arc_fairing"]["apex_blender_z"])\n'
)
MODULE_NAME = "nasal_profile_coupled.py"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def _verified_stage(source):
    for node in ast.parse(source).body:
        if not isinstance(node, ast.For) or not isinstance(node.target, ast.Tuple):
            continue
        names = tuple(getattr(item, "id", "") for item in node.target.elts)
        if names != ("_pipeline_stage_name", "_pipeline_stage_source"):
            continue
        if not isinstance(node.iter, ast.List):
            break
        for item in node.iter.elts:
            if not isinstance(item, ast.Tuple) or len(item.elts) != 2:
                continue
            name, encoded = item.elts
            if (
                not isinstance(name, ast.Constant)
                or name.value != "pipeline_runtime.py"
            ):
                continue
            chunks = [
                x.value
                for x in ast.walk(encoded)
                if isinstance(x, ast.Constant) and isinstance(x.value, bytes)
            ]
            if len(chunks) != 1:
                raise ValueError("Runtime stage must be a single compressed literal")
            return zlib.decompress(base64.b85decode(chunks[0])).decode()
    raise ValueError("Cannot locate a supported full head runtime stage")


def build_profile_request(request, source_plan, module_source):
    result = copy.deepcopy(request)
    code = result["code"]
    base_sha = sha(code.encode())
    if base_sha != source_plan["generation_script_sha256"]:
        raise ValueError("Head recipe does not match its source plan")
    prefix = source_plan["prefix"]
    if (
        not isinstance(prefix, str)
        or not prefix.startswith("assets/aster/")
        or not prefix.endswith("/")
        or ".." in prefix
    ):
        raise ValueError("Head output prefix is not supported")
    stage = _verified_stage(code)
    if (
        code.count(STAGE_EXEC) != 1
        or stage.count(HOOK) != 1
        or 'report["nose_arc_fairing"]' not in stage
    ):
        raise ValueError("Unknown nasal/control normal stage")
    companion = prefix + MODULE_NAME
    if any(x.get("path") == companion for x in result["outputs"]):
        raise ValueError("Request already contains the coupled profile")
    script = (
        "_profile_module = types.ModuleType('beaver_coupled_nasal_profile')\n"
        f"_profile_source = {module_source!r}\n"
        f"exec(compile(_profile_source, {MODULE_NAME!r}, 'exec'), _profile_module.__dict__)\n"
        "def _build_nasal_stage(name, source):\n"
        "    if name == 'pipeline_runtime.py':\n"
        f"        assert source.count({HOOK!r}) == 1\n"
        f"        return source.replace({HOOK!r}, {INSERT!r} + {HOOK!r})\n"
        "    return source\n"
    )
    anchor = "for _pipeline_stage_name, _pipeline_stage_source in "
    if code.count(anchor) != 1:
        raise ValueError("Cannot bind coupled nasal stage")
    code = code.replace(anchor, script + anchor, 1)
    code = code.replace(
        STAGE_EXEC,
        'exec(compile(_build_nasal_stage(_pipeline_stage_name, _pipeline_stage_source), _pipeline_stage_name, "exec"), globals())',
        1,
    )
    code += f'\nPath(beaver_output({companion!r})).write_text(_profile_source, encoding="utf-8", newline="")\n'
    ast.parse(code)
    result["code"] = code
    module_sha = sha(module_source.encode())
    result["outputs"].append({"path": companion, "expectedSha256": module_sha})
    receipt = dict(source_plan)
    receipt["generation_script_sha256"] = sha(code.encode())
    receipt["coupled_nasal_profile"] = {
        "base_recipe_sha256": base_sha,
        "profile_source_sha256": module_sha,
        "stage": "after aperture, before native split-normal and pose assembly",
    }
    return result, receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--source-plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    plan_path = args.output.with_suffix(".source-plan.json")
    if args.output.exists() or plan_path.exists():
        parser.error("Output request or receipt exists")
    module = Path(__file__).with_name(MODULE_NAME).read_text(encoding="utf-8")
    result, receipt = build_profile_request(
        json.loads(args.request.read_bytes()),
        json.loads(args.source_plan.read_bytes()),
        module,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=True, indent=2) + "\n", encoding="utf-8"
    )
    plan_path.write_text(
        json.dumps(receipt, ensure_ascii=True, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
