import ast
import base64
import json
import os
import unittest
import zlib
from pathlib import Path

from build_coupled_nasal_request import (
    HOOK,
    INSERT,
    MODULE_NAME,
    STAGE_EXEC,
    _verified_stage,
    build_profile_request,
    sha,
)


def sample_stage(body):
    payload = base64.b85encode(zlib.compress(body.encode()))
    stage = (
        "__import__('zlib').decompress(__import__('base64').b85decode("
        f"{payload!r})).decode('utf-8')"
    )
    code = (
        "import types\nfrom pathlib import Path\n"
        f"for _pipeline_stage_name, _pipeline_stage_source in [('pipeline_runtime.py', {stage})]:\n"
        f"    {STAGE_EXEC}\n"
    )
    return code


def stage_arguments(generated):
    module = ast.parse(generated)
    hook = next(
        node
        for node in module.body
        if isinstance(node, ast.FunctionDef) and node.name == "_build_nasal_stage"
    )
    selection = hook.body[0]
    assert isinstance(selection, ast.If)
    compare = selection.test
    assert isinstance(compare, ast.Compare)
    assert ast.literal_eval(compare.comparators[0]) == "pipeline_runtime.py"
    invocation = selection.body[-1].value
    assert isinstance(invocation, ast.Call) and invocation.func.attr == "replace"
    expected_literal = ast.literal_eval(invocation.args[0])
    addition = invocation.args[1]
    assert isinstance(addition, ast.BinOp) and isinstance(addition.op, ast.Add)
    return expected_literal, ast.literal_eval(addition.left) + ast.literal_eval(
        addition.right
    )


class NasalRequest(unittest.TestCase):
    def setup(self, runtime):
        source = sample_stage(runtime)
        self.request = {"code": source, "outputs": []}
        self.plan = {
            "prefix": "assets/aster/fixture/",
            "generation_script_sha256": sha(source.encode()),
        }
        return source

    def test_matches_exact_fairing_and_normal_hook(self):
        sentinel = (
            '    if data is not None:\n        flag = report["nose_arc_fairing"]\n'
        )
        stage = sentinel + HOOK + "=0\n"
        old = self.setup(stage)
        module = "def apply_coupled_nose(*args):\n    return None\n"
        result, plan = build_profile_request(self.request, self.plan, module)
        self.assertEqual(_verified_stage(result["code"]), stage)
        self.assertEqual(stage_arguments(result["code"]), (HOOK, INSERT + HOOK))
        self.assertEqual(self.request["code"], old)
        self.assertEqual(
            plan["coupled_nasal_profile"]["base_recipe_sha256"], sha(old.encode())
        )
        self.assertEqual(plan["generation_script_sha256"], sha(result["code"].encode()))
        self.assertEqual(
            result["outputs"],
            [
                {
                    "path": "assets/aster/fixture/" + MODULE_NAME,
                    "expectedSha256": sha(module.encode()),
                }
            ],
        )

    def test_fails_closed_on_unknown_stage_or_stale_receipt(self):
        self.setup("pass")
        with self.assertRaisesRegex(ValueError, "Unknown"):
            build_profile_request(self.request, self.plan, "")
        self.plan["generation_script_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "does not match"):
            build_profile_request(self.request, self.plan, "")

    def test_verified_local_control_when_supplied(self):
        p = os.environ.get("BEAVER_NASAL_REVIEW_REQUEST")
        if not p:
            self.skipTest("No locally owned review fixture")
        y = Path(p)
        src = json.loads(y.read_bytes())
        receipt = json.loads(y.with_suffix(".source-plan.json").read_bytes())
        mod = Path(__file__).with_name(MODULE_NAME).read_text()
        result, updated = build_profile_request(src, receipt, mod)
        self.assertEqual(len(result["outputs"]), len(src["outputs"]) + 1)
        self.assertEqual(
            updated["coupled_nasal_profile"]["base_recipe_sha256"],
            receipt["generation_script_sha256"],
        )
        self.assertEqual(_verified_stage(src["code"]), _verified_stage(result["code"]))
        self.assertEqual(stage_arguments(result["code"]), (HOOK, INSERT + HOOK))


if __name__ == "__main__":
    unittest.main()
