"""Build the opt-in authored jaw-junction experiment using the normal native entry."""

import argparse
import ast
import base64
import hashlib
import json
import sys
import zlib
from functools import partial
from pathlib import Path

from build_late_cheek_request import WINDOWS_PREAMBLE
from finished_sections import FACE_PASSES
from section_payload import pack_face_stages, pack_sections, section_sources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("selection", "workspace", "output", "source-root"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--prefix", required=True)
    parser.add_argument(
        "--blink-lower-share",
        type=float,
        default=None,
        help="Override eyelid closure lower-lid share: -1 for eye-shape adaptive (0.14..0.28), or explicit [0.12, 0.45]",
    )
    parser.add_argument("--windows-compat", action="store_true")
    parser.add_argument(
        "--oral-collar",
        action="store_true",
        help="Rebuild the subdivided lip to cavity connection on the field layout",
    )
    parser.add_argument(
        "--speech-support",
        action="store_true",
        help="Fit lower lip strain and separate inner and outer shading",
    )
    parser.add_argument(
        "--crown-fit",
        action="store_true",
        help="Fit the assembled forehead to the recovered hair shell",
    )
    parser.add_argument(
        "--ear-panel",
        action="store_true",
        help="Rebuild the fan under each ear bridge on the fitted cheek",
    )
    parser.add_argument(
        "--eye-wall-uv",
        action="store_true",
        help="Unfold extruded eye and lash sidewalls inside their atlas islands",
    )
    parser.add_argument(
        "--lip-profile",
        action="store_true",
        help="Reconstruct resting lip volume while retaining the fitted opening",
    )
    parser.add_argument(
        "--liner-return",
        action="store_true",
        help="Rebuild the lateral liner return before blink and shading",
    )
    parser.add_argument(
        "--lip-roll", action="store_true", help="Refit speech after the neutral profile"
    )
    parser.add_argument(
        "--return-span",
        action="store_true",
        help="Bridge the longest lateral underside cell",
    )
    parser.add_argument(
        "--chin-fork", action="store_true", help="Reweave the two-valent chin junction"
    )
    parser.add_argument(
        "--surface-bands",
        action="store_true",
        help="Rebuild and jointly space whole-face quad bands",
    )
    parser.add_argument(
        "--sparse-crown",
        action="store_true",
        help="Compact only the stationary forehead after the dense expression fit",
    )
    parser.add_argument(
        "--lid-relief",
        action="store_true",
        help="Couple upper-lid blink rails without moving the open mesh",
    )
    parser.add_argument(
        "--lower-relief",
        action="store_true",
        help="Ease the lower cheek fold and chin return after the dense fit",
    )
    parser.add_argument(
        "--chin-entry",
        action="store_true",
        help="Couple the cheek-to-chin entry to the harmonic jaw motion",
    )
    parser.add_argument(
        "--temple-return",
        action="store_true",
        help="Connect the static lateral triangles to the compact forehead",
    )
    parser.add_argument(
        "--malar-step",
        action="store_true",
        help="Carry both malar columns through the recessed temple step",
    )
    parser.add_argument(
        "--jaw-bridge",
        action="store_true",
        help="Join the ear-front split to the jaw and balance the cheek cut",
    )
    parser.add_argument(
        "--lid-sweep",
        action="store_true",
        help="Distribute blink strain along the final lower lid and cheek",
    )
    parser.add_argument(
        "--cheek-course",
        action="store_true",
        help="Join the interrupted mouth-side quads through the moving cheek",
    )
    parser.add_argument(
        "--jaw-spacing",
        action="store_true",
        help="Balance both banks of the jaw crease at rest and during speech",
    )
    parser.add_argument(
        "--surface-finish",
        nargs="?",
        const="full",
        choices=("wing", "full"),
        help="Fit both lip arcs, or stop at the upper wing for comparison",
    )
    parser.add_argument(
        "--orbital-finish",
        action="store_true",
        help="Balance the two lower orbital banks with the cheek during closure",
    )
    parser.add_argument(
        "--temporal-arc",
        action="store_true",
        help="Couple the upper blink return to the stationary temple",
    )
    parser.add_argument(
        "--chin-sole",
        action="store_true",
        help="Carry the chin rails through the moving two-sector underside",
    )
    parser.add_argument(
        "--chin-fan",
        action="store_true",
        help="Route the lower lip into both chin corners without a six-way pinch",
    )
    layout = parser.add_mutually_exclusive_group()
    layout.add_argument("--support-band", action="store_true")
    layout.add_argument("--quad-ribbon", action="store_true")
    layout.add_argument(
        "--section-lattice", choices=("anterior", "extended", "guided", "field")
    )
    layout.add_argument(
        "--finished-face",
        nargs="?",
        const="full",
        choices=FACE_PASSES,
        help="Finish the face including both ears, or replay an earlier pass (mentum stops before ears)",
    )
    args = parser.parse_args()
    if args.finished_face:
        if args.surface_finish == "wing":
            parser.error("--finished-face cannot stop at the upper wing")
        args.section_lattice = "field"
        args.surface_finish = "full"
        for stage in (
            "oral_collar",
            "speech_support",
            "crown_fit",
            "ear_panel",
            "eye_wall_uv",
            "lip_profile",
            "liner_return",
            "lip_roll",
            "return_span",
            "chin_fork",
            "surface_bands",
            "sparse_crown",
            "lid_relief",
            "lower_relief",
            "chin_entry",
            "temple_return",
            "malar_step",
            "jaw_bridge",
            "lid_sweep",
            "cheek_course",
            "jaw_spacing",
            "orbital_finish",
            "temporal_arc",
            "chin_sole",
            "chin_fan",
        ):
            setattr(args, stage, True)
    if args.oral_collar and args.section_lattice != "field":
        parser.error("--oral-collar requires --section-lattice field")
    if args.speech_support and not args.oral_collar:
        parser.error("--speech-support requires --oral-collar")
    if args.lip_profile and not args.speech_support:
        parser.error("--lip-profile requires --speech-support")
    if args.lip_roll and not args.lip_profile:
        parser.error("--lip-roll requires --lip-profile")
    if args.return_span and args.section_lattice != "field":
        parser.error("--return-span requires --section-lattice field")
    if args.chin_fork and not args.return_span:
        parser.error("--chin-fork requires --return-span")
    if args.surface_bands and not (args.chin_fork and args.lip_roll and args.ear_panel):
        parser.error("--surface-bands requires --chin-fork, --ear-panel and --lip-roll")
    if args.sparse_crown and not (args.surface_bands and args.crown_fit):
        parser.error("--sparse-crown requires --surface-bands and --crown-fit")
    if args.lid_relief and not args.surface_bands:
        parser.error("--lid-relief requires --surface-bands")
    if args.lower_relief and not args.surface_bands:
        parser.error("--lower-relief requires --surface-bands")
    if args.chin_entry and not args.lower_relief:
        parser.error("--chin-entry requires --lower-relief")
    if args.temple_return and not args.sparse_crown:
        parser.error("--temple-return requires --sparse-crown")
    if args.malar_step and not args.temple_return:
        parser.error("--malar-step requires --temple-return")
    if args.jaw_bridge and not (args.malar_step and args.chin_entry):
        parser.error("--jaw-bridge requires --malar-step and --chin-entry")
    if args.lid_sweep and not (args.jaw_bridge and args.lid_relief):
        parser.error("--lid-sweep requires --jaw-bridge and --lid-relief")
    if args.cheek_course and not args.lid_sweep:
        parser.error("--cheek-course requires --lid-sweep")
    if args.jaw_spacing and not args.cheek_course:
        parser.error("--jaw-spacing requires --cheek-course")
    if args.surface_finish and not args.jaw_spacing:
        parser.error("--surface-finish requires --jaw-spacing")
    if args.orbital_finish and args.surface_finish != "full":
        parser.error("--orbital-finish requires --surface-finish full")
    if args.temporal_arc and not args.orbital_finish:
        parser.error("--temporal-arc requires --orbital-finish")
    if args.chin_sole and not args.temporal_arc:
        parser.error("--chin-sole requires --temporal-arc")
    if args.chin_fan and not args.chin_sole:
        parser.error("--chin-fan requires --chin-sole")
    if args.crown_fit and args.section_lattice != "field":
        parser.error("--crown-fit requires --section-lattice field")
    if args.ear_panel and args.section_lattice != "field":
        parser.error("--ear-panel requires --section-lattice field")
    if args.eye_wall_uv and args.section_lattice != "field":
        parser.error("--eye-wall-uv requires --section-lattice field")
    if args.liner_return and not args.eye_wall_uv:
        parser.error("--liner-return requires --eye-wall-uv")
    guided = args.section_lattice in ("guided", "field")
    head = args.source_root
    sys.path[:0] = [str(head / "face_components"), str(head)]
    from bundle import build_raw_request
    from source_layout.package import literal_writes, modular_plan
    from source_layout.transport_sources import (
        share_source_literals,
        validate_native_frame,
    )

    req = build_raw_request(
        json.loads(args.selection.read_text(encoding="utf-8-sig")),
        args.prefix,
        args.workspace,
        eye_overrides=(
            {"blink_lower_share": args.blink_lower_share}
            if args.blink_lower_share is not None
            else None
        ),
    )
    key = args.prefix + "shell.py"
    pipe_key = args.prefix + "pipeline.py"
    writes = literal_writes(req["code"])
    source, write = writes[key]
    pipe, pipe_write = writes[pipe_key]
    after_layout = "    shell_faces.extend(cheek)"
    report = '        "jaw_boundary_fairing": jaw_fairing,'
    marker = "def build_face():"
    junction = "    underside, cheek = build_chin_sweep(verts, bottom_rows, outer)"
    if args.quad_ribbon or args.section_lattice:
        module = "authored_jaw_ribbon.py"
        anchor = (
            "    outline_trace['after_final_fairing'] = [verts[i] for i in trace_ids]"
        )
        add = """    if rear_count:
        raise ValueError("Quad ribbon requires a single-layer return")
    shell_faces = shell_faces[:front_count]
    underside, cheek, jaw_junction = build_jaw_ribbon(
        verts, shell_faces, underside, cheek, bottom_rows, outer, outer[-1] + cols)
    down, cheek = orient_chin_transition(verts, cheek)
    underside.extend(down)
    underside_count, side_count = len(underside), len(cheek)
    shell_faces.extend(underside + cheek)"""
        if args.section_lattice:
            module = "authored_jaw_sections.py"
            add = f"""    if rear_count:
        raise ValueError("Section lattice requires a single-layer return")
    front, underside, cheek, jaw_junction = build_section_lattice(
        verts, shell_faces[:front_count], underside, cheek, bottom_rows, outer,
        anterior={args.section_lattice == "anterior"})
    down, cheek = orient_chin_transition(verts, cheek)
    underside.extend(down)
    front_count, underside_count, side_count = len(front), len(underside), len(cheek)
    shell_faces = front + underside + cheek"""
            if guided:
                # Plan on the sparse original, but keep the fitter's own chart
                # until all dependent components have been constructed.
                add = """    if rear_count:
        raise ValueError("Guided lattice requires a single-layer return")
    authored = verts.copy()
    _, _, _, jaw_junction = build_section_lattice(
        authored, shell_faces[:front_count], underside, cheek, bottom_rows, outer,
        anterior=True)
    jaw_junction["support"] = authored[-1]
    jaw_junction["extent"] = "guided" """
                if args.section_lattice == "field":
                    add = add.replace(
                        "anterior=True", "anterior=True, field=True"
                    ).replace('"guided"', '"field"')
        compact = "    verts, shell_faces, remap = compact_cage(verts, shell_faces)"
        if source.count(compact) != 1:
            raise ValueError("Missing cage compaction")
    elif args.support_band:
        module = "authored_jaw_band.py"
        anchor = after_layout
        add = "    jaw_junction = retime_authored_jaw_band(verts, shell_faces, bottom_rows[-1][0], len(side_path)*cols+cols-1)"
    else:
        module = "authored_jaw_junction.py"
        anchor = junction
        add = "    underside, cheek, jaw_junction = rebuild_authored_jaw_junction(verts, underside, cheek, bottom_rows, outer+[len(side_path)*cols+cols-1])"
    helper = Path(__file__).with_name(module).read_text(encoding="utf-8")
    if (
        any(source.count(m) != 1 for m in (marker, anchor, report))
        or req["code"].count(write) != 1
    ):
        raise ValueError("Authored shell insertion contract changed")
    modified = source.replace(marker, helper + "\n\n" + marker).replace(
        anchor, anchor + "\n" + add
    )
    if args.quad_ribbon or args.section_lattice:
        grid_map = "remap[i]"
        if guided:
            grid_map = "len(verts) if i == len(authored)-1 else remap[i]"
        modified = modified.replace(
            compact,
            compact
            + f'\n    jaw_junction["grid"] = [[{grid_map} for i in row] for row in jaw_junction["grid"]]',
        )
    modified = modified.replace(
        report, report + '\n        "experimental_authored_jaw_junction": jaw_junction,'
    )
    # The bundle carries both an executable module and its retained source.
    # Decode once and feed the same text to both, then require a runtime receipt.
    variable = "_authored_jaw_shell"
    registered = [
        n
        for n in ast.walk(ast.parse(req["code"]))
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name)
        and n.func.id == "compile"
        and len(n.args) >= 3
        and isinstance(n.args[1], ast.Constant)
        and n.args[1].value in ("shell", "shell.py")
    ]
    if len(registered) != 1 or req["code"].count(pipe) != 1:
        raise ValueError(
            f"Expected one executable shell and pipeline; shell={len(registered)}"
        )
    compiled = registered[0]
    if (
        not isinstance(compiled.args[0], ast.Constant)
        or compiled.args[0].value != source
    ):
        raise ValueError("Executable shell and retained source do not match")
    register = ast.get_source_segment(req["code"], compiled)
    req["code"] = req["code"].replace(
        register, f"compile({variable}, {compiled.args[1].value!r}, 'exec')", 1
    )
    if args.finished_face:
        # Share the existing dictionary with the shell rather than sending
        # a second compressed copy of its common geometry helpers.
        decode = f"{variable}={modified!r}\n"
    else:
        data = base64.b85encode(zlib.compress(modified.encode("utf-8"), 9))
        decode = (
            f"{variable}=__import__('zlib').decompress("
            f"__import__('base64').b85decode({data!r})).decode('utf-8')\n"
        )
    req["code"] = decode + req["code"].replace(
        write, f"Path(beaver_output({key!r})).write_text({variable})", 1
    )
    built = "report = build_face()"
    if pipe.count(built) != 1:
        raise ValueError("Expected single build_face call")
    new_pipe = pipe.replace(
        built,
        built
        + '\nassert "experimental_authored_jaw_junction" in report, "Experimental shell did not run"',
    )
    if guided:
        from guided_section_bundle import wire_sections

        new_pipe = wire_sections(
            new_pipe,
            field=args.section_lattice == "field",
            oral=args.oral_collar,
            speech=args.speech_support,
            crown=args.crown_fit,
            panel=args.ear_panel,
            walls=args.eye_wall_uv,
            profile=args.lip_profile,
            liner=args.liner_return,
            roll=args.lip_roll,
            span=args.return_span,
            fork=args.chin_fork,
            bands=args.surface_bands,
            sparse=args.sparse_crown,
            lid=args.lid_relief,
            lower=args.lower_relief,
            entry=args.chin_entry,
            temple=args.temple_return,
            step=args.malar_step,
            bridge=args.jaw_bridge,
            sweep=args.lid_sweep,
            course=args.cheek_course,
            spacing=args.jaw_spacing,
            finish=args.surface_finish,
            orbit=args.orbital_finish,
            temporal=args.temporal_arc,
            sole=args.chin_sole,
            fan=args.chin_fan,
            finished=args.finished_face,
        )
    req["code"] = (
        req["code"]
        .replace(
            pipe_write, f"Path(beaver_output({pipe_key!r})).write_text({new_pipe!r})", 1
        )
        .replace(pipe, new_pipe, 1)
    )
    manifest_key = args.prefix + "input-manifest.json"
    raw, expression = literal_writes(req["code"])[manifest_key]
    manifest = json.loads(raw)
    manifest["shell.py"] = hashlib.sha256(modified.encode("utf-8")).hexdigest()
    req["code"] = req["code"].replace(
        expression,
        f"Path(beaver_output({manifest_key!r})).write_text({json.dumps(manifest, indent=2)!r})",
        1,
    )
    if args.ear_panel or args.eye_wall_uv or args.lip_profile or args.chin_fork:
        # Include small repeated modules as well. Keep the emitted source,
        # executable and native frame check identical in meaning.
        req["code"] = share_source_literals(req["code"], minimum=1024)
    if args.return_span or args.liner_return or args.lip_roll:
        # A normal-length prefix exceeds the frame with the full field stack.
        # Share one decoded string for execution and source packaging.
        sources = section_sources(args, writes)
        if args.finished_face:
            sources.append(("shell.py", modified))
        req["code"] = pack_sections(req["code"], sources, joint=args.temporal_arc)
    packed = FACE_PASSES[FACE_PASSES.index("brow") :]
    runtime = FACE_PASSES[FACE_PASSES.index("weave") :]
    result = modular_plan(
        req,
        args.prefix,
        transport_stages=partial(
            pack_face_stages, runtime=args.finished_face in runtime
        )
        if args.finished_face in packed
        else None,
    )
    generation, plan = result["generation"], result["source_packaging"]
    if args.windows_compat:
        generation["code"] = WINDOWS_PREAMBLE + generation["code"]
        plan["generation_script_sha256"] = hashlib.sha256(
            generation["code"].encode()
        ).hexdigest()
    # The joint open/rest solve and split-normal calibration run after
    # the complete ribbon pass, which can already consume the old budget.
    long_fits = FACE_PASSES[FACE_PASSES.index("mentum") :]
    generation["timeoutSeconds"] = 900 if args.finished_face in long_fits else 540
    validate_native_frame(generation)
    args.output.write_text(json.dumps(generation), encoding="utf-8")
    args.output.with_suffix(".source-plan.json").write_text(
        json.dumps(plan), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
