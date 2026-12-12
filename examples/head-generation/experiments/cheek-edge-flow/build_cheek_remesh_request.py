"""Build the opt-in fixed-rim cheek remesh generation request; never touches default outputs."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

WINDOWS_PREAMBLE = 'import os as _dot_os\nfrom pathlib import Path as _DotPath\n_dot_original_write = _DotPath.write_text\ndef _dot_write_lf(self, data, encoding=None, errors=None, newline=None):\n    return _dot_original_write(self, data, encoding=encoding or "utf-8", errors=errors, newline=newline or "")\n_DotPath.write_text = _dot_write_lf\n_dot_native_output = beaver_output\ndef beaver_output(relative):\n    path = _dot_os.path.normpath(_dot_native_output(relative))\n    if _dot_os.name == "nt" and path.startswith(chr(92) * 2 + "?" + chr(92)):\n        plain = path[4:]\n        if len(plain) < 248 and len(plain) > 3 and plain[1:3] == ":" + chr(92):\n            return plain\n    return path\n\r\n'

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("selection", "workspace", "output", "source-root"):
        parser.add_argument("--"+name, type=Path, required=True)
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--windows-compat",action="store_true")
    parser.add_argument("--guard-blink",action="store_true")
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    head = args.source_root
    sys.path[:0] = [str(head/"face_components"),str(head)]
    from bundle import build_raw_request
    from source_layout.package import literal_writes, modular_plan
    from source_layout.transport_sources import validate_native_frame
    if (args.workspace / args.prefix).exists():
        raise ValueError("Experimental prefix must be new")
    req = build_raw_request(json.loads(args.selection.read_text(encoding="utf-8-sig")),args.prefix,args.workspace)
    key = args.prefix+"pipeline.py"
    source, write = literal_writes(req["code"])[key]
    probe = (here/"probes/locked_cheek_remesh.py").read_text(encoding="utf-8")
    helper, boundary, _ = probe.partition('if __name__=="__main__":')
    insert_field = 'groups = {role: [o for o in PARTS if o["npr_role"] == role] for role in ["Face"]}'
    late = '        report["face_cheek_reflow"] = reflow_face_cheek(data, C)'
    live = (here/"probes/apply_locked_cheek_chart.py").read_text(encoding="utf-8")
    if not boundary or source.count(insert_field)!=1 or source.count(late)!=1 or req["code"].count(source)!=1:
        raise ValueError("Generator insertion contract changed")
    policy = (here/"probes/cheek_pose_floor.py").read_text(encoding="utf-8") if args.guard_blink else ""
    modified = source.replace(insert_field, helper+"\n"+policy+"\n"+live+"\n"+insert_field)
    guard = ", C" if args.guard_blink else ""
    modified = modified.replace(late,late+
        '\n        report["experimental_cheek_remesh"] = apply_locked_cheek_chart(data, report["ear_root_fit"], pinna_prior_normals'+guard+')')
    code = req["code"].replace(write,f"Path(beaver_output({key!r})).write_text({modified!r})",1)
    if code.count(source)!=1:
        raise ValueError("Unexpected generated pipeline duplication")
    req["code"] = code.replace(source,modified,1)
    result = modular_plan(req,args.prefix)
    generation = result["generation"]
    plan = result["source_packaging"]
    if args.windows_compat:
        generation["code"] = WINDOWS_PREAMBLE + generation["code"]
        plan["generation_script_sha256"] = hashlib.sha256(generation["code"].encode()).hexdigest()
    generation["timeoutSeconds"] = 540
    validate_native_frame(generation)
    args.output.write_text(json.dumps(generation),encoding="utf-8")
    args.output.with_suffix(".source-plan.json").write_text(json.dumps(plan),encoding="utf-8")

if __name__=="__main__":
    main()
