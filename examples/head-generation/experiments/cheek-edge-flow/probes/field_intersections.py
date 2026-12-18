"""Read-only Blender background screen for proper, non-adjacent GLB crossings."""

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ribbon_glb import primitive

SAMPLES = (
    (0, 0, 0),
    *(
        tuple(t if k == j else 0 for k in range(3))
        for t in (0.25, 0.5, 0.75, 1)
        for j in range(3)
    ),
    *((t, t, t) for t in (0.25, 0.5, 0.75, 1)),
    (1, 0.35, 0.85),
    (1, 0.85, 0.35),
)


def penetrates(a, b):
    # A strict segment through the triangle's interior. Ignore contact within
    # 1 micron of the plane; no claims about coplanar overlap or edge contacts.
    x, y, z = np.moveaxis(b, 1, 0)
    n = np.cross(y - x, z - x)
    n /= np.linalg.norm(n, axis=1)[:, None]
    d = np.sum((a - x[:, None]) * n[:, None], axis=-1)
    near = np.roll(d, -1, axis=1)
    crosses = (d * near < 0) & (np.minimum(abs(d), abs(near)) > 0.001)
    fraction = np.divide(d, d - near, out=np.zeros_like(d), where=crosses)
    p = a + (np.roll(a, -1, axis=1) - a) * fraction[:, :, None]
    for i, j in [(x, y), (y, z), (z, x)]:
        edge = (j - i) / np.linalg.norm(j - i, axis=1)[:, None]
        crosses &= (
            np.sum((p - i[:, None]) * np.cross(n, edge)[:, None], axis=-1) > 0.001
        )
    return crosses.any(axis=1)


def model(directory):
    import bpy

    xyz, tri, _, poses, _ = primitive(directory / "semantic_face_export.glb")
    bpy.ops.wm.open_mainfile(
        filepath=str(directory / "aster_head_runtime_morph.blend"),
        load_ui=False,
        use_scripts=False,
    )
    m = bpy.data.objects["Face"].data
    f = np.array([tuple(t.vertices) for t in m.polygons])
    p = np.array([tuple(v.co) for v in m.vertices])
    if not np.array_equal(p[f], xyz[tri]):
        raise ValueError("Region assignment does not match this GLB")
    reg = np.array([r.value for r in m.attributes["NormalRegion"].data])
    moves = np.array([poses[k][0] for k in ("MouthOpen", "blink.L", "blink.R")])
    identities = [tuple(sorted(tuple(xyz[i]) for i in t)) for t in tri]
    return xyz, tri, f, reg, moves, identities


def check(data, other):
    from mathutils.bvhtree import BVHTree

    xyz, tri, f, reg, moves, keys = data
    shared = set(other[-1])
    patch = np.array([key not in shared for key in keys])
    rows = []
    for weights in SAMPLES:
        v = (xyz + np.tensordot(weights, moves, axes=1)) * 1000
        v[:, 2] -= 1500
        tree = BVHTree.FromPolygons(v.tolist(), tri.tolist(), all_triangles=True)
        pairs = np.array(
            sorted({(i, j) for i, j in tree.overlap(tree) if i < j}), dtype=int
        ).reshape(-1, 2)
        i, j = pairs.T
        adjacent = np.any(f[i, :, None] == f[j, None, :], axis=(1, 2))
        i, j = pairs[~adjacent].T
        a, b = v[tri[i]], v[tri[j]]
        strict = penetrates(a, b) | penetrates(b, a)
        i, j = i[strict], j[strict]
        groups = Counter(
            tuple(sorted((int(reg[l]), int(reg[r])))) for l, r in zip(i, j)
        )
        rows.append(
            {
                "weights": weights,
                "total": len(i),
                "field": int(np.sum(patch[i] | patch[j])),
                "pairs_by_region": {
                    str(key): value for key, value in groups.most_common()
                },
                "pairs": np.column_stack([i, j]).tolist(),
            }
        )
    return rows


def fingerprints(*folders):
    return [
        hashlib.sha256((folder / "semantic_face_export.glb").read_bytes()).hexdigest()
        for folder in folders
    ]


if __name__ == "__main__":
    base, trial, out = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    sha = fingerprints(base, trial)
    a, b = model(base), model(trial)
    results = {"base": check(a, b), "trial": check(b, a), "sha256": sha}
    if fingerprints(base, trial) != sha:
        raise ValueError("GLB changed during crossing scan")
    with out.open("x", encoding="utf-8") as file:
        json.dump(results, file, allow_nan=False)
    print("CROSSINGS", [(r["total"], r["field"]) for r in results["trial"]])
    for old, new in zip(results["base"], results["trial"], strict=True):
        if new["field"] or old["pairs_by_region"] != new["pairs_by_region"]:
            raise ValueError("Review altered intersection set")
