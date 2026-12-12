"""Build an explicit one-off generation request with the archived rechart."""
import argparse
import json
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", type=Path, required=True)
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source-root", type=Path)
    parser.add_argument("--after-fit", action="store_true",
                        help="Apply the same chart after fitting the eyes and ears")
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    head = args.source_root or here.parents[1]
    sys.path[:0] = [str(head / "face_components"), str(head)]
    from bundle import build_raw_request
    from source_layout.package import literal_writes, modular_plan

    request = build_raw_request(json.loads(args.selection.read_text(encoding="utf-8-sig")),
                                args.prefix, args.workspace)
    key = args.prefix + "pipeline.py"
    source, write = literal_writes(request["code"])[key]
    probe = (here / "probes" / "rechart_fold_transition.py").read_text(encoding="utf-8")
    helper, boundary, _ = probe.partition('if __name__=="__main__":')
    marker = 'sub = shell.modifiers.new("Semantic quad surface refinement", "SUBSURF")'
    if args.after_fit:
        marker = "# Assemble the complete head 12 mm lower onto the frozen original neck."
    if not boundary or source.count(marker) != 1 or request["code"].count(source) != 1:
        raise ValueError("Generator insertion contract changed")
    modified = source.replace(marker, helper + '\nreport["experimental_cheek_chart"] = '
                              'rechart_fold_transition(shell.data, apply=True)\n' + marker)
    code = request["code"].replace(write, f"Path(beaver_output({key!r})).write_text({modified!r})")
    if code.count(source) != 1:
        raise ValueError("Unexpected generated pipeline duplication")
    request["code"] = code.replace(source, modified)
    result = modular_plan(request, args.prefix)
    args.output.write_text(json.dumps(result["generation"]), encoding="utf-8")
    args.output.with_suffix(".source-plan.json").write_text(
        json.dumps(result["source_packaging"]), encoding="utf-8")


if __name__ == "__main__":
    main()
