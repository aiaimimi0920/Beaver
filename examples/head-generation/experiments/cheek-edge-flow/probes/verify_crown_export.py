"""Compare the dense, compact and optional successive lateral rebuilds in Blender."""

import argparse
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

import bpy
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from arch_audit import check_arch, check_glide
from brow_audit import check_brow
from chin_roll_audit import check_roll
from course_audit import check_course
from crossing_audit import check_crossing
from diagonal_audit import check_diagonal
from disk_audit import oriented_disk_mask
from envelope_audit import check_envelope, check_shoulder
from fan_audit import check_fan
from finish_audit import check_finish
from jaw_bridge_audit import check_bridge
from jaw_spacing_audit import check_spacing
from lid_sweep_audit import check_lid_sweep
from malar_step_audit import check_step
from malar_weave_audit import check_weave
from orbital_audit import check_orbits
from sole_audit import check_sole
from surface_bands import surface_network
from surface_quality import corner_check
from temple_audit import check_temple
from verify_crown_fit import assembly, hits
from verify_oral_collar import channels, mixed_area
from verify_return_span import native
from verify_surface_bands import metrics
from wing_turn_audit import check_wing_turn


def read(folder):
    source = json.loads((folder / "generation_report.json").read_bytes())
    data, stream, light, _, oral = channels(folder)
    xyz, tri, faces, tags, keys, _ = data
    p, _, skin = native(data)
    mesh = bpy.data.objects["Face"].data
    assert len(mesh.vertices) == len(p) == len(np.unique(faces))
    crest = mesh.attributes["FacialCreaseGroup"].data
    sharp = mesh.attributes["crease_edge"].data
    flags = {
        tuple(sorted(e.vertices)): (
            e.use_seam,
            e.use_edge_sharp,
            sharp[e.index].value,
            crest[e.index].value,
        )
        for e in mesh.edges
        if e.use_seam
        or e.use_edge_sharp
        or sharp[e.index].value
        or crest[e.index].value
    }
    hard = {
        i
        for e in mesh.edges
        if e.use_seam or sharp[e.index].value or crest[e.index].value
        for i in e.vertices
    }
    bands = source.get("surface_crown", source["surface_bands"])
    assert hard == set(bands["hard"])
    paths, coupled = surface_network(bands["cells"], hard)
    assert len(paths) == bands["paths"] and len(coupled) == bands["coupled"]
    moves = np.zeros((3, len(p), 3))
    moves[:, faces] = keys[:, tri] * 1000
    np.testing.assert_array_equal(moves[:, faces], keys[:, tri] * 1000)
    floor, _ = mixed_area(xyz[tri], keys[:, tri])
    assert np.min(floor) > 0
    return SimpleNamespace(
        source=source,
        points=p,
        faces=faces,
        skin=skin,
        tags=tags,
        keys=stream,
        light=light,
        moves=moves,
        oral=oral,
        hard=hard,
        flags=flags,
        paths=np.asarray(paths),
        cells=np.asarray(bands["cells"]),
        floor=float(floor.min()),
        sha256=hashlib.sha256(
            (folder / "semantic_face_export.glb").read_bytes()
        ).hexdigest(),
    )


def trace_quads(d):
    # Prove both triangles exist and share the interior diagonal, independently
    # of the panel layout and without claiming a triangle for two cells.
    links = defaultdict(set)
    for k, row in enumerate(d.skin):
        for i, j in zip(row, (*row[1:], row[0])):
            links[frozenset((i, j))].add(k)
    used = set()
    for cell in d.cells:
        pairs = []
        vertices = set(cell)
        for i, j in zip(cell, (*cell[1:], cell[0])):
            (k,) = [f for f in links[frozenset((i, j))] if set(d.skin[f]) <= vertices]
            pairs.append(k)
        assert len(set(pairs)) == 2 and all(pairs.count(k) == 2 for k in pairs)
        assert used.isdisjoint(pairs)
        used.update(pairs)
    rest = [frozenset(d.skin[i]) for i in range(len(d.skin)) if i not in used]
    assert len(rest) == len(set(rest))
    return set(rest)


def compare(dense, slim, parent):
    report = slim.source["surface_crown"]
    assert dense.source["surface_bands"] == slim.source["surface_bands"]
    assert dense.oral == slim.oral and dense.floor == slim.floor
    assert len(dense.points) == report["source_vertices"] == len(slim.points) + 138
    assert len(slim.faces) == len(dense.faces) - 276
    assert len(report["retired"]) == len(set(report["retired"])) == 138
    inv = np.delete(np.arange(len(dense.points)), report["retired"])
    index = np.full(len(dense.points), -1)
    index[inv] = np.arange(len(inv))
    assert slim.hard == set(index[list(dense.hard)])
    np.testing.assert_array_equal(dense.moves[:, inv], slim.moves)
    panels = report["panels"]
    assert [r["side"] for r in panels] == [-1, 1]
    old = np.zeros(len(dense.faces), dtype=bool)
    new = np.zeros(len(slim.faces), dtype=bool)
    inside, remove, rims = [], [], []
    unmatched = trace_quads(slim)
    for row in panels:
        active = np.asarray(row["rails"])[:, 1:-1].ravel()
        body, rim = row["source_inside"], row["rim"]
        assert set(inv[active]) <= set(body)
        removed = np.flatnonzero(np.isin(dense.cells, body).any(1))
        np.testing.assert_array_equal(removed, row["removed_cells"])
        assert len(removed) == 201
        remove.extend(removed)
        inside.extend(body)
        rims.extend(rim)
        old |= oriented_disk_mask(dense.faces, inv[rim], body, row["side"])
        panel = oriented_disk_mask(slim.faces, rim, active, row["side"])
        new |= panel
        tips = {frozenset(t) for t in row["tips"]}
        assert len(tips) == 16 and tips == unmatched.intersection(
            map(frozenset, slim.faces[panel])
        )
    assert set(report["retired"]) <= set(inside)
    assert old.sum() == 868 and new.sum() == 592
    assert (dense.tags[old] == 1).all() and (slim.tags[new] == 1).all()
    assert not dense.moves[:, inside].any() and not dense.hard.intersection(inside)
    keep = np.setdiff1d(np.arange(len(index)), inside)
    np.testing.assert_array_equal(dense.points[keep], slim.points[index[keep]])
    np.testing.assert_array_equal(index[dense.faces[~old]], slim.faces[~new])
    np.testing.assert_array_equal(dense.tags[~old], slim.tags[~new])
    np.testing.assert_array_equal(dense.keys[~old], slim.keys[~new])
    cells = index[np.delete(dense.cells, remove, axis=0)]
    np.testing.assert_array_equal(
        np.vstack([cells, *(r["cells"] for r in panels)]), slim.cells
    )
    ring = np.isin(slim.faces[~new], rims)
    error = abs(dense.light[~old] - slim.light[~new])
    assert error[~ring].max() == 0, error[~ring].max()
    assert error[ring].max() < 0.0003, error[ring].max()
    # The original whole-face comparison has stronger fixed-ID contracts.
    # Prove this is that exact passing parent, then prove equal lower paths.
    with np.load(parent.with_suffix(".npz")) as snapshot:
        for name, value in (
            ("new", dense.points),
            ("new_faces", dense.faces),
            ("new_cells", dense.cells),
            ("new_open", dense.points + dense.moves[0]),
            ("new_regions", dense.tags),
        ):
            np.testing.assert_array_equal(snapshot[name], value)
    old_runs = dense.paths[(dense.points[dense.paths, 2] < 1660).all(1)]
    new_runs = slim.paths[(slim.points[slim.paths, 2] < 1660).all(1)]
    np.testing.assert_array_equal(index[old_runs], new_runs)
    return index, {
        "outside_triangles": int((~old).sum()),
        "fixed_positions": len(keep),
        "unchanged_vectors_per_key": len(inv),
        "unchanged_stations_below_1660": len(old_runs),
        "outside_normal_error": float(error[~ring].max()),
        "rim_normal_error": float(error[ring].max()),
        "unpaired_skin_triangles": len(unmatched),
        "skin_triangles": len(slim.skin),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("before", "parent", "after", "out", "--temple-parent", "--step-parent"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--bridge-parent", type=Path)
    parser.add_argument("--sweep-parent", type=Path)
    parser.add_argument("--course-parent", type=Path)
    parser.add_argument("--spacing-parent", type=Path)
    parser.add_argument("--finish-parent", type=Path, action="append", default=[])
    parser.add_argument("--orbit-parent", type=Path)
    parser.add_argument("--temporal-parent", type=Path)
    parser.add_argument("--sole-parent", type=Path)
    parser.add_argument("--fan-parent", type=Path)
    parser.add_argument("--envelope-parent", type=Path)
    parser.add_argument("--diagonal-parent", type=Path)
    parser.add_argument("--polish-parent", type=Path)
    parser.add_argument("--arch-parent", type=Path)
    parser.add_argument("--junction-parent", type=Path)
    parser.add_argument("--glide-parent", type=Path)
    parser.add_argument("--shoulder-parent", type=Path)
    parser.add_argument("--brow-parent", type=Path)
    parser.add_argument("--medial-parent", type=Path)
    parser.add_argument("--wing-turn-parent", type=Path)
    parser.add_argument("--relay-parent", type=Path)
    parser.add_argument("--weave-parent", type=Path)
    parser.add_argument("--roll-parent", type=Path)
    parser.add_argument("--crossing-parent", type=Path)
    parser.add_argument("--lateral-parent", type=Path)
    parser.add_argument("--nasal-parent", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    if args.step_parent and not args.temple_parent:
        parser.error("--step-parent requires --temple-parent")
    if args.bridge_parent and not args.step_parent:
        parser.error("--bridge-parent requires --step-parent")
    if args.sweep_parent and not args.bridge_parent:
        parser.error("--sweep-parent requires --bridge-parent")
    if args.course_parent and not args.sweep_parent:
        parser.error("--course-parent requires --sweep-parent")
    if args.spacing_parent and not args.course_parent:
        parser.error("--spacing-parent requires --course-parent")
    if args.finish_parent and not args.spacing_parent:
        parser.error("--finish-parent requires --spacing-parent")
    if args.orbit_parent and len(args.finish_parent) != 2:
        parser.error("--orbit-parent requires both --finish-parent stages")
    if args.temporal_parent and not args.orbit_parent:
        parser.error("--temporal-parent requires --orbit-parent")
    if args.sole_parent and not args.temporal_parent:
        parser.error("--sole-parent requires --temporal-parent")
    if args.fan_parent and not args.sole_parent:
        parser.error("--fan-parent requires --sole-parent")
    if args.envelope_parent and not args.fan_parent:
        parser.error("--envelope-parent requires --fan-parent")
    if args.diagonal_parent and not args.envelope_parent:
        parser.error("--diagonal-parent requires --envelope-parent")
    if args.polish_parent and not args.diagonal_parent:
        parser.error("--polish-parent requires --diagonal-parent")
    if args.arch_parent and not args.polish_parent:
        parser.error("--arch-parent requires --polish-parent")
    if args.junction_parent and not args.arch_parent:
        parser.error("--junction-parent requires --arch-parent")
    if args.glide_parent and not args.junction_parent:
        parser.error("--glide-parent requires --junction-parent")
    if args.shoulder_parent and not args.glide_parent:
        parser.error("--shoulder-parent requires --glide-parent")
    if args.brow_parent and not args.shoulder_parent:
        parser.error("--brow-parent requires --shoulder-parent")
    if args.medial_parent and not args.brow_parent:
        parser.error("--medial-parent requires --brow-parent")
    if args.wing_turn_parent and not args.medial_parent:
        parser.error("--wing-turn-parent requires --medial-parent")
    if args.relay_parent and not args.wing_turn_parent:
        parser.error("--relay-parent requires --wing-turn-parent")
    if args.weave_parent and not args.relay_parent:
        parser.error("--weave-parent requires --relay-parent")
    if args.roll_parent and not args.weave_parent:
        parser.error("--roll-parent requires --weave-parent")
    if args.crossing_parent and not args.roll_parent:
        parser.error("--crossing-parent requires --roll-parent")
    if args.lateral_parent and not args.crossing_parent:
        parser.error("--lateral-parent requires --crossing-parent")
    if args.nasal_parent and not args.lateral_parent:
        parser.error("--nasal-parent requires --lateral-parent")
    before, parent, after, out = args.before, args.parent, args.after, args.out
    a = read(before)
    compact = read(args.temple_parent or after)
    index, detail = compare(a, compact, parent)
    lateral = read(args.step_parent or after) if args.temple_parent else compact
    temple = check_temple(compact, lateral, trace_quads) if args.temple_parent else None
    b = read(args.bridge_parent or after) if args.step_parent else lateral
    step = check_step(lateral, b, index, trace_quads) if args.step_parent else None
    bridge = None
    if args.bridge_parent:
        previous, b = b, read(args.sweep_parent or after)
        index, bridge = check_bridge(previous, b, index, trace_quads)
    sweep = None
    if args.sweep_parent:
        previous, b = b, read(args.course_parent or after)
        sweep = check_lid_sweep(previous, b, index)
    course = None
    if args.course_parent:
        previous, b = b, read(args.spacing_parent or after)
        course = check_course(previous, b, index, trace_quads)
    spacing = None
    if args.spacing_parent:
        previous, b = b, read(args.finish_parent[0] if args.finish_parent else after)
        spacing = check_spacing(previous, b, index, trace_quads)
    finish = {}
    for i in range(len(args.finish_parent)):
        previous, b = (
            b,
            read((args.finish_parent + [args.orbit_parent or after])[i + 1]),
        )
        name, proof = check_finish(previous, b, index, trace_quads)
        assert name not in finish
        finish[name] = proof
    if args.orbit_parent:
        previous, b = b, read(args.temporal_parent or after)
        finish["orbit_finish"] = check_orbits(previous, b, index, trace_quads)
    if args.temporal_parent:
        previous, b = b, read(args.sole_parent or after)
        finish["temporal_arc"] = check_orbits(
            previous, b, index, trace_quads, temporal=True
        )
    if args.sole_parent:
        previous, b = b, read(args.fan_parent or after)
        index, finish["chin_sole"] = check_sole(previous, b, index, trace_quads)
    if args.fan_parent:
        previous, b = b, read(args.envelope_parent or after)
        finish["chin_fan"] = check_fan(previous, b, index, trace_quads)
    if args.envelope_parent:
        previous, b = b, read(args.diagonal_parent or after)
        finish["jaw_envelope"] = check_envelope(previous, b, index)
    if args.diagonal_parent:
        previous, b = b, read(args.polish_parent or after)
        finish["jaw_diagonal"] = check_diagonal(previous, b, trace_quads)
    if args.polish_parent:
        previous, b = b, read(args.arch_parent or after)
        finish["jaw_polish"] = check_envelope(previous, b, index, polish=True)
    if args.arch_parent:
        previous, b = b, read(args.junction_parent or after)
        finish["temple_arch"] = check_arch(previous, b, index)
    if args.junction_parent:
        previous, b = b, read(args.glide_parent or after)
        finish["lid_junction"] = check_orbits(
            previous, b, index, trace_quads, junction=True
        )
    if args.glide_parent:
        previous, b = b, read(args.shoulder_parent or after)
        finish["upper_glide"] = check_glide(previous, b, index)
    if args.shoulder_parent:
        previous, b = b, read(args.brow_parent or after)
        finish["chin_shoulder"] = check_shoulder(previous, b)
    if args.brow_parent:
        previous, b = b, read(args.medial_parent or after)
        finish["brow_flow"] = check_brow(previous, b, trace_quads)
    if args.medial_parent:
        previous, b = b, read(args.wing_turn_parent or after)
        finish["medial_fan"] = check_orbits(
            previous, b, index, trace_quads, medial=True
        )
    if args.wing_turn_parent:
        previous, b = b, read(args.relay_parent or after)
        finish["wing_turn"] = check_wing_turn(previous, b, index, trace_quads)
    if args.relay_parent:
        previous, b = b, read(args.weave_parent or after)
        finish["upper_relay"] = check_orbits(
            previous, b, index, trace_quads, relay=True
        )
    if args.weave_parent:
        previous, b = b, read(args.roll_parent or after)
        finish["malar_weave"] = check_weave(previous, b, index, trace_quads)
    if args.roll_parent:
        previous, b = b, read(args.crossing_parent or after)
        finish["chin_roll"] = check_roll(previous, b, index)
    if args.crossing_parent:
        previous, b = b, read(args.lateral_parent or after)
        finish["malar_crossing"] = check_crossing(
            previous, b, trace_quads, finish["chin_roll"]
        )
    if args.lateral_parent:
        previous, b = b, read(args.nasal_parent or after)
        finish["lateral_blink"] = check_orbits(
            previous, b, index, trace_quads, lateral=True
        )
    if args.nasal_parent:
        previous, b = b, read(after)
        finish["nasal_blink"] = check_orbits(
            previous, b, index, trace_quads, nasal=True
        )
    frozen, current = assembly(before), assembly(after)
    assert frozen[:2] == current[:2]
    hair = hits(b.points, b.faces, current[2])
    assert not hair["crossed"]
    corners = corner_check(b.points, b.moves[0], b.cells)
    assert not corners["uncertified"]
    candidate = {
        "vertices": len(b.points),
        "triangles": len(b.faces),
        "cells": len(b.cells),
        "neutral": metrics(b.points, b.paths),
        "open": metrics(b.points + b.moves[0], b.paths),
        "coupled": b.source["surface_crown"]["coupled"],
        "floor": b.floor,
        "mouth": b.oral,
    }
    receipt = json.loads(parent.read_bytes())
    for side in ("-1", "1"):
        assert min(index[r["ids"]].min() for r in receipt["candidate"][side]) >= 0
        candidate[side] = [
            {"ids": index[r["ids"]].tolist()} for r in receipt["candidate"][side]
        ]
    result = {
        "sha256": [a.sha256, b.sha256],
        "candidate": candidate,
        "compact": detail,
        **({"temple_return": temple} if temple else {}),
        **({"malar_step": step} if step else {}),
        **({"jaw_bridge": bridge} if bridge else {}),
        **({"lid_sweep": sweep} if sweep else {}),
        **({"cheek_course": course} if course else {}),
        **({"jaw_spacing": spacing} if spacing else {}),
        **finish,
        "quad_corners": corners,
        "hair": hair,
        "parent": parent.name,
    }
    with out.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    with out.with_suffix(".npz").open("xb") as file:
        np.savez_compressed(
            file,
            new=b.points,
            new_open=b.points + b.moves[0],
            new_faces=b.faces,
            new_cells=b.cells,
            new_regions=b.tags,
            source_to_final=index,
        )
    print("CROWN_EXPORT", b.sha256, detail, hair)


if __name__ == "__main__":
    main()
