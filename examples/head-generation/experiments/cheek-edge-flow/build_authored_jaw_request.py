"""Build the opt-in authored jaw-junction experiment using the normal native entry."""
import argparse
import ast
import base64
import hashlib
import json
from pathlib import Path
import sys
import zlib
from build_late_cheek_request import WINDOWS_PREAMBLE


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("selection","workspace","output","source-root"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--prefix",required=True)
    parser.add_argument("--windows-compat",action="store_true")
    parser.add_argument("--support-band",action="store_true")
    args=parser.parse_args()
    head=args.source_root
    sys.path[:0]=[str(head/"face_components"),str(head)]
    from bundle import build_raw_request
    from source_layout.package import literal_writes,modular_plan
    from source_layout.transport_sources import validate_native_frame
    req=build_raw_request(json.loads(args.selection.read_text(encoding="utf-8-sig")),args.prefix,args.workspace)
    key=args.prefix+"shell.py"
    pipe_key=args.prefix+"pipeline.py"
    writes=literal_writes(req["code"])
    source,write=writes[key]
    pipe,pipe_write=writes[pipe_key]
    after_layout="    shell_faces.extend(cheek)"
    report='        "jaw_boundary_fairing": jaw_fairing,'
    marker="def build_face():"
    junction="    underside, cheek = build_chin_sweep(verts, bottom_rows, outer)"
    if args.support_band:
        module="authored_jaw_band.py"
        anchor=after_layout
        add="    jaw_junction = retime_authored_jaw_band(verts, shell_faces, bottom_rows[-1][0], len(side_path)*cols+cols-1)"
    else:
        module="authored_jaw_junction.py"
        anchor=junction
        add="    underside, cheek, jaw_junction = rebuild_authored_jaw_junction(verts, underside, cheek, bottom_rows, outer+[len(side_path)*cols+cols-1])"
    helper=Path(__file__).with_name(module).read_text(encoding="utf-8")
    if any(source.count(m)!=1 for m in (marker,anchor,report)) or req["code"].count(write)!=1:
        raise ValueError("Authored shell insertion contract changed")
    modified=source.replace(marker,helper+"\n\n"+marker).replace(anchor,anchor+"\n"+add)
    modified=modified.replace(report,report+'\n        "experimental_authored_jaw_junction": jaw_junction,')
    # The bundle carries both an executable module and its retained source.
    # Decode once and feed the same text to both, then require a runtime receipt.
    data=base64.b85encode(zlib.compress(modified.encode("utf-8"),9))
    variable="_authored_jaw_shell"
    registered=[n for n in ast.walk(ast.parse(req["code"])) if isinstance(n,ast.Call)
                and isinstance(n.func,ast.Name) and n.func.id=="compile" and len(n.args)>=3
                and isinstance(n.args[1],ast.Constant) and n.args[1].value in ("shell","shell.py")]
    if len(registered)!=1 or req["code"].count(pipe)!=1:
        raise ValueError(f"Expected one executable shell and pipeline; shell={len(registered)}")
    compiled=registered[0]
    if not isinstance(compiled.args[0],ast.Constant) or compiled.args[0].value!=source:
        raise ValueError("Executable shell and retained source do not match")
    register=ast.get_source_segment(req["code"],compiled)
    req["code"]=req["code"].replace(register,
        f"compile({variable}, {compiled.args[1].value!r}, 'exec')",1)
    decode=(f"{variable}=__import__('zlib').decompress("
            f"__import__('base64').b85decode({data!r})).decode('utf-8')\n")
    req["code"]=decode+req["code"].replace(write,
        f"Path(beaver_output({key!r})).write_text({variable})",1)
    built="report = build_face()"
    if pipe.count(built)!=1:
        raise ValueError("Expected single build_face call")
    new_pipe=pipe.replace(built,built+
        '\nassert "experimental_authored_jaw_junction" in report, "Experimental shell did not run"')
    req["code"]=req["code"].replace(pipe_write,
        f"Path(beaver_output({pipe_key!r})).write_text({new_pipe!r})",1).replace(pipe,new_pipe,1)
    manifest_key=args.prefix+"input-manifest.json"
    raw,expression=literal_writes(req["code"])[manifest_key]
    manifest=json.loads(raw)
    manifest["shell.py"]=hashlib.sha256(modified.encode("utf-8")).hexdigest()
    req["code"]=req["code"].replace(expression,
        f"Path(beaver_output({manifest_key!r})).write_text({json.dumps(manifest,indent=2)!r})",1)
    result=modular_plan(req,args.prefix)
    generation,plan=result["generation"],result["source_packaging"]
    if args.windows_compat:
        generation["code"]=WINDOWS_PREAMBLE+generation["code"]
        plan["generation_script_sha256"]=hashlib.sha256(generation["code"].encode()).hexdigest()
    generation["timeoutSeconds"]=540
    validate_native_frame(generation)
    args.output.write_text(json.dumps(generation),encoding="utf-8")
    args.output.with_suffix(".source-plan.json").write_text(json.dumps(plan),encoding="utf-8")


if __name__=="__main__":
    main()
