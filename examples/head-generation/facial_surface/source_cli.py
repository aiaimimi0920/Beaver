"""Command-line entry point for the standalone surface experiment."""

import argparse
import json
from pathlib import Path


def main(build_request, description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--parameters", required=True)
    parser.add_argument("--eyes", default="{}")
    parser.add_argument("--silhouette", default="{}")
    parser.add_argument("--lips", default="{}")
    parser.add_argument("--normals", default="{}")
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--reviewed-support-bound-m", type=float, required=True)
    parser.add_argument(
        "--style-profile",
        choices=["clean_emerald", "emerald_layered", "emerald_illustrated"],
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--blink", action="store_true", help="Experimental independent eyelid closure"
    )
    args = parser.parse_args()
    args.output.write_text(
        json.dumps(
            build_request(
                json.loads(args.parameters),
                json.loads(args.eyes),
                args.prefix,
                args.workspace,
                args.reviewed_support_bound_m,
                args.style_profile,
                blink=args.blink,
                silhouette_parameters=json.loads(args.silhouette),
                lip_parameters=json.loads(args.lips),
                normal_parameters=json.loads(args.normals),
            )
        )
    )
