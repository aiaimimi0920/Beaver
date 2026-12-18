"""Lossless transport of the shared source literals for the authored-jaw recipe."""

import base64
import lzma
import zlib


def section_sources(args, writes):
    """Transport only the shared literals needed to fit this recipe in a native frame."""
    modules = ["ear_silhouette.py"]
    if args.surface_bands:
        # The frozen preflight snapshot is much larger than most modules.
        # Encode its one output literal, not the manifest or stage runner.
        # This also leaves more of the smaller source modules readable.
        if args.prefix + "facial_surface_preflight.json" in writes:
            modules.append("facial_surface_preflight.json")
        if args.lid_relief and args.sparse_crown:
            # Leave room for full project prefixes in the joint request.
            modules.append("facial_surface_bundle.py")
        if args.chin_entry:
            modules.append("facial_surface_interval_bounds.py")
        if args.temple_return:
            modules.append("ears.py")
        if args.malar_step:
            modules.append("textures.py")
        if args.jaw_bridge:
            modules.extend(("accent_attachment.py", "eye_socket.py"))
        if args.cheek_course:
            modules.append("face_style.json")
        if args.jaw_spacing:
            modules.extend(
                (
                    "ear_surface.py",
                    "ear_shoulder.py",
                    "ear_fold.py",
                    "ear_return.py",
                    "coherent_dependency_diagnostics.py",
                )
            )
        if args.surface_finish:
            modules.extend(
                (
                    "facial_surface_study.py",
                    "facial_surface_preflight.py",
                    "coherent_dependency_fit.py",
                    "ear_fair.py",
                    "ear_topology.py",
                    "ear_width.py",
                )
            )
        if args.orbital_finish:
            modules.extend(
                (
                    "side_leaf.py",
                    "main_curve.py",
                    "nose_fair.py",
                    "nose_refine.py",
                    "coherent_dependency_curve_profile.py",
                    "facial_surface_hypothesis.py",
                    "tuft_fit.py",
                )
            )
        if args.surface_finish == "full":
            modules.extend(
                (
                    "eye-structure-plan.md",
                    "mouth.py",
                    "thin_ribbon.py",
                    "crease_rules.py",
                    "glb_merge.py",
                    "facial_surface_runtime_field.py",
                    "facial_surface_transverse_fit.py",
                    "facial_surface_ocular_fit.py",
                )
            )
        if args.finished_face:
            # Keep the expanded field controls readable in the retained
            # pipeline. Pack the two long planning texts and shared leaves
            # instead; the host still checks the entire serialized frame.
            modules.extend(
                (
                    "planner-mapping.md",
                    "authoring-brief.md",
                    "bridge_pairs.py",
                    "main_flank.py",
                )
            )
        modules.extend(
            (
                "ear_boundary.py",
                "semantic_eye_runtime.py",
                "semantic_bundle.py",
                "eye_accents.py",
                "lateral_fit.py",
                "face.py",
            )
        )
    return [(name, writes[args.prefix + name][0]) for name in modules]


def compressed_text(raw, joint=False):
    codec = lzma if joint else zlib
    data = raw.encode("utf-8")
    payload = base64.b85encode(lzma.compress(data) if joint else zlib.compress(data, 9))
    return f"__import__({codec.__name__!r}).decompress(__import__('base64').b85decode({payload!r})).decode('utf-8')"


def pack_face_stages(runner, stages, *, runtime=False):
    """Pack only the wire copy. Retain ordinary Python files in the source plan."""
    expected = ["pipeline_geometry.py", "pipeline_assembly.py"]
    if runtime:
        expected.append("pipeline_runtime.py")
    earlier = stages[: len(expected)]
    if [name for name, _ in earlier] != expected:
        raise ValueError("Unexpected face assembly order")
    return pack_sections(runner, earlier, joint=False)


def pack_sections(code, sources, *, joint):
    """Keep the original literal order, entry modules and emitted UTF-8 bytes."""
    literals = []
    for name, source in sources:
        literal = repr(source)
        if not source or "\x00" in source or code.count(literal) != 1:
            raise ValueError(f"Expected one shared {name}")
        literals.append((code.index(literal), literal, source))
    if not joint:
        for _, literal, source in literals:
            code = code.replace(literal, compressed_text(source), 1)
        return code

    # Share a long dictionary across all neighbouring modules. The two
    # modular-layout inputs must remain ordinary literals for modular_plan.
    group = "_authored_sections"
    if group in code:
        raise ValueError("Section transport name already in use")
    ordered = sorted(literals)
    block = compressed_text("\x00".join(source for _, _, source in ordered), joint=True)
    parts = [f"{group} = {block}.split(chr(0))\n"]
    start = 0
    for i, (at, literal, _) in enumerate(ordered):
        if at < start:
            raise ValueError("Overlapping shared source literals")
        parts.extend((code[start:at], f"{group}[{i}]"))
        start = at + len(literal)
    parts.append(code[start:])
    return "".join(parts)
