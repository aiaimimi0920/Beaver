"""Paired, read-only GLB validation: -- FIELD_DIR ORAL_DIR LOCAL_JSON."""

import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from field_intersections import check, model
from ribbon_glb import primitive
from verify_ribbon_export import mixed_area


def channels(directory):
    data = model(directory)
    xyz, tri, f, r, moves, _ = data
    _, _, normals, poses, uv = primitive(directory / "semantic_face_export.glb")
    by_vertex = defaultdict(set)
    edges = defaultdict(list)
    for i, face in enumerate(f):
        for a, b in zip(face, np.roll(face, -1)):
            edges[tuple(sorted((a, b)))].append((int(r[i]), int(a < b)))
            by_vertex[a].add(int(r[i]))
    lip = {v for v, tags in by_vertex.items() if tags == {1, 10}}
    oral_edges = [pair for pair in edges.values() if any(t == 10 for t, d in pair)]
    seam = sum({t for t, d in pair} == {1, 10} for pair in oral_edges)
    directed_errors = sum(
        len(pair) != 2 or sum(d for t, d in pair) != 1 for pair in oral_edges
    )
    relevant = np.isin(r, [10, 11])
    floor, area = mixed_area(xyz[tri[relevant]], moves[:, tri[relevant]])
    layer = uv[0][tri[relevant]].astype(float)
    uv_area = np.linalg.det(layer[:, 1:] - layer[:, :1])
    keys = np.column_stack([xyz, *uv, *(d for d, n in poses.values())])
    light = np.column_stack([normals, *(n for d, n in poses.values())])
    return (
        data,
        keys[tri],
        light[tri],
        lip,
        {
            "lip_vertices": len(lip),
            "seam_edges": seam,
            "unpaired_or_reversed": directed_errors,
            "min_area_mm2": float(min(area)),
            "mixed_floor": float(min(floor)),
            "collapsed_uv": int(np.sum(abs(uv_area) < 1e-12)),
        },
    )


def main():
    old, new, out = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    a, ka, na, _, before = channels(old)
    b, kb, nb, lip, after = channels(new)
    _, _, fa, ra, _, _ = a
    _, _, fb, rb, _, _ = b
    # Compare in native triangle order; skip only the interior and tongue.
    # A lip corner's normal can change as a result of the new physical join.
    ma, mb = [~np.isin(r, [10, 11]) for r in (ra, rb)]
    assert np.array_equal(fa[ma], fb[mb]) and np.array_equal(ra[ma], rb[mb])
    assert np.array_equal(ka[ma], kb[mb]), "Unrelated export channel changed"
    # Blender encodes normals relative to the local fan. A new fan boundary
    # can change quantization at the immediately adjoining corners only.
    touching = np.isin(fb[mb], list(lip))
    ring = np.unique(fb[mb][touching.any(axis=1)])
    fixed = ~np.isin(fb[mb], ring)
    assert np.array_equal(na[ma][fixed], nb[mb][fixed]), "Unexpected shading change"
    adjacent = (~fixed) & (~touching)
    normal_error = float(abs(na[ma][adjacent] - nb[mb][adjacent]).max())
    assert normal_error < 2 * 6.26e-5
    # Tongue has only a new open displacement and shape normal; neutral,
    # UV and both blink displacements stay fixed.
    assert np.array_equal(ka[ra == 11][:, :, :9], kb[rb == 11][:, :, :9])
    assert np.array_equal(ka[ra == 11][:, :, 12:], kb[rb == 11][:, :, 12:])
    assert np.array_equal(na[ra == 11][:, :, :3], nb[rb == 11][:, :, :3])
    assert np.array_equal(na[ra == 11][:, :, 6:], nb[rb == 11][:, :, 6:])
    assert before["seam_edges"] == 0 and before["unpaired_or_reversed"] == 30
    assert after["lip_vertices"] == after["seam_edges"] == 60
    assert after["unpaired_or_reversed"] == 0 and after["mixed_floor"] > 0
    assert after["collapsed_uv"] <= before["collapsed_uv"]
    assert np.sum(rb == 10) - np.sum(ra == 10) == 90
    rows = []
    for base, candidate in zip(check(a, b), check(b, a), strict=True):
        expected = base["pairs_by_region"].copy()
        n = expected.pop("(1, 10)")
        assert expected == candidate["pairs_by_region"]
        assert not candidate["field"]
        assert not any({rb[i], rb[j]} & {10, 11} for i, j in candidate["pairs"])
        rows.append(
            {
                "weights": base["weights"],
                "before": n,
                "after": 0,
                "unrelated": candidate["total"],
            }
        )
    result = {
        "before": before,
        "after": after,
        "outside_triangles": int(sum(ma)),
        "outside_normal_corners": int(fixed.sum()),
        "one_ring_normal_error": normal_error,
        "crossings": rows,
    }
    out.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print("ORAL_COLLAR", before, after, len(rows))


if __name__ == "__main__":
    main()
