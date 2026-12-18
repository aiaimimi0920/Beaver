"""Check the right-side working hypotheses against local assets, not the missing markup."""

import json
import sys
from collections import Counter
from math import degrees
from pathlib import Path

import bpy
from mathutils import Vector

here = Path(__file__).resolve().parent
sys.path[:0] = [str(here), str(here.parent)]
import itertools

from authored_jaw_ribbon import build_jaw_ribbon
from ribbon_glb import primitive

# The local reference is triangle-only. Require adjacent rows to bound
# a full two-triangle cell at each shared station, with no reused triangles.
# These are indices, not copied geometry. Do not feed these into the generator.
REFERENCE = (
    (584, 544, 543, 539, 531),
    (585, 581, 548, 546, 545),
    (582, 574, 568, 556, 549),
    (594, 583, 573, 567, 561),
    (597, 596, 580, 572, 566, 562),
    (599, 601, 598, 579, 571, 565),
)
CAGE = tuple(tuple(range(i, i + 7)) for i in (61, 48, 35, 28, 21)) + ((12, 13, 14),)


def check_reference(path):
    xyz, faces, _, _, _ = primitive(path)
    if len(xyz) != 3748 or len(faces) != 4210:
        raise ValueError("Expected the local bench reference, not a retriangulation")
    weld = {}
    ids = [weld.setdefault(tuple(p), i) for i, p in enumerate(xyz)]
    triangles = [{ids[i] for i in f} for f in faces]
    used = set()
    for row, below in itertools.pairwise(REFERENCE):
        for j in range(min(len(row), len(below)) - 1):
            corners = [ids[k] for k in (row[j], row[j + 1], below[j + 1], below[j])]
            pair = [i for i, t in enumerate(triangles) if t <= set(corners)]
            if len(pair) != 2 or used.intersection(pair):
                raise ValueError("Reference strip has no unique triangle pair")
            used.update(pair)
            shared = triangles[pair[0]] & triangles[pair[1]]
            assert shared in (set(corners[::2]), set(corners[1::2]))
    assert len(used) == 42
    for line in REFERENCE:
        for i, j in itertools.pairwise(line):
            assert xyz[i, 0] < 0 and xyz[i, 1] < xyz[j, 1]
            assert sum({ids[i], ids[j]} <= t for t in triangles) == 2
    return len(used) // 2


def cage(directory):
    bpy.ops.wm.open_mainfile(
        filepath=str(directory / "aster_head_editable.blend"),
        load_ui=False,
        use_scripts=False,
    )
    m = bpy.data.objects["Face shell editable half"].data
    p = [v.co.copy() for v in m.vertices]
    f = [tuple(q.vertices) for q in m.polygons]
    edges = Counter(e for q in m.polygons for e in q.edge_keys)
    crease = {
        e.key: m.attributes["crease_edge"].data[e.index].value
        for e in m.edges
        if m.attributes["crease_edge"].data[e.index].value
    }
    assert all(crease[k] > 0 for k in ((0, 5), (0, 347), (347, 353)))
    rails = []
    for line in CAGE:
        assert all(edges[i, j] == 2 for i, j in itertools.pairwise(line))
        d = [p[j] - p[i] for i, j in itertools.pairwise(line)]
        rails.append(
            {
                "path": line,
                "longest_mm": 1000 * max(v.length for v in d),
                "turns": [degrees(a.angle(b)) for a, b in itertools.pairwise(d)],
            }
        )
    return p, f, edges, crease, rails


def main():
    old, new, ref, out = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    cells = check_reference(ref)
    a, fa, ea, ca, ra = cage(old)
    b, fb, eb, cb, rb = cage(new)
    assert len(a) == 358 and len(b) == 359 and ca == cb
    assert all(a[i] == b[i] for i in range(len(a)) if i not in (14, 27, 351, 352))
    report = json.loads((new / "generation_report.json").read_text(encoding="utf-8"))
    grid = report["experimental_authored_jaw_junction"]["grid"]
    for top, bottom in itertools.pairwise(grid):
        for j in range(len(top) - 1):
            assert (top[j + 1], top[j], bottom[j], bottom[j + 1]) in fb
    assert ea[14, 351] == 2 and eb[14, 351] == 0
    assert eb[357, 358] == eb[34, 358] == 1 and not eb[34, 357]
    assert len(set(fb) - set(fa)) == 6 and max(eb.values()) == 2

    # Replay the construction on the measured compact cage as a second
    # fixture. Omitted stations are never used by the ribbon builder.
    rows = [
        list(range(5)),
        [None] * 5,
        list(range(347, 352)),
        [None] * 4 + [352],
        list(range(353, 358)),
    ]
    inputs = (fa[:-12], fa[-12:-4], fa[-4:], rows, [4, 9, 14, 27, 34], 41)
    p = list(map(tuple, a))
    kept, inserted, stats = build_jaw_ribbon(p, *inputs)
    assert len(kept) == len(inserted) == 6 and stats["grid"] == grid
    assert all((Vector(x) - y).length < 2e-6 for x, y in zip(p, b, strict=True))
    bad = list(map(tuple, a))
    bad[357] = bad[34]
    prior = bad.copy()
    try:
        build_jaw_ribbon(bad, *inputs)
    except ValueError as error:
        assert "compressed return" in str(error)
        assert bad == prior
    else:
        raise AssertionError("Zero-width ribbon was accepted")
    out.write_text(
        json.dumps(
            {
                "reference_cells": cells,
                "base": ra,
                "candidate": rb,
                "ribbon": grid,
                "crease_count": len(cb),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print("RIBBON_CAGE", cells, stats, flush=True)


if __name__ == "__main__":
    main()
