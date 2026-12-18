"""Blender background: -- BEFORE_DIR AFTER_DIR OUT_JSON; check the three-role export."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from mathutils.bvhtree import BVHTree

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
from field_intersections import check, penetrates
from glb_merge import read_glb
from verify_oral_collar import channels


def assembly(directory):
    raw = (directory / "aster_head.glb").read_bytes()
    face = (directory / "semantic_face_export.glb").read_bytes()
    doc, binary = read_glb(raw)
    standalone, payload = read_glb(face)
    report = json.loads(
        (directory / "generation_report.json").read_text(encoding="utf-8")
    )
    assert report["new_glb_sha256"] == hashlib.sha256(raw).hexdigest()
    assert report["original_binary_prefix_preserved"] and all(
        report["frozen_primitives"].values()
    )
    nodes = {n["name"]: n for n in doc["nodes"]}
    assert set(nodes) == {"Face", "Hair", "Body"}
    assert all(
        not set(n).intersection(
            {"matrix", "translation", "rotation", "scale", "skin", "children"}
        )
        for n in nodes.values()
    )

    def mesh(name):
        return doc["meshes"][nodes[name]["mesh"]]

    # The merge appends the entire generated buffer, then rebases accessors.
    # Check every referenced attribute including the sparse shape normal streams.
    merged = mesh("Face")
    (source,) = standalone["meshes"]
    assert merged["extras"] == source["extras"]
    (p,) = merged["primitives"]
    (s,) = source["primitives"]
    assert len(p["targets"]) == len(s["targets"]) == 3
    assert binary.endswith(payload)
    offset = len(doc["accessors"]) - len(standalone["accessors"])
    vo = len(doc["bufferViews"]) - len(standalone["bufferViews"])
    for a, b in zip(
        [p["attributes"], *p["targets"], {"indices": p["indices"]}],
        [s["attributes"], *s["targets"], {"indices": s["indices"]}],
        strict=True,
    ):
        assert a == {k: v + offset for k, v in b.items()}
    for v in standalone["bufferViews"]:
        v["byteOffset"] = v.get("byteOffset", 0) + len(binary) - len(payload)
    for a in standalone["accessors"]:
        if "bufferView" in a:
            a["bufferView"] += vo
        if "sparse" in a:
            for tag in ("indices", "values"):
                a["sparse"][tag]["bufferView"] += vo
    assert doc["accessors"][offset:] == standalone["accessors"]
    assert doc["bufferViews"][vo:] == standalone["bufferViews"]

    def read(index, width):
        a = doc["accessors"][index]
        view = doc["bufferViews"][a["bufferView"]]
        assert "byteStride" not in view and "sparse" not in a
        start = view.get("byteOffset", 0) + a.get("byteOffset", 0)
        dtype = {5123: "<u2", 5125: "<u4", 5126: "<f4"}[a["componentType"]]
        return np.frombuffer(binary, dtype, a["count"] * width, start)

    def geometry(name):
        (m,) = mesh(name)["primitives"]
        pos = read(m["attributes"]["POSITION"], 3).reshape(-1, 3)
        return pos[:, [0, 2, 1]] * [1000, -1000, 1000], read(m["indices"], 1).reshape(
            -1, 3
        )

    body, _ = geometry("Body")
    frozen = hashlib.sha256(binary[: -len(payload)]).hexdigest()
    return (
        frozen,
        [mesh(k) for k in ("Body", "Hair")],
        geometry("Hair"),
        float(body[:, 2].max()),
    )


def hits(points, faces, hair):
    hp, hf = hair

    def tree(p, f):
        return BVHTree.FromPolygons(
            (p - [0, 0, 1500]).tolist(), f.tolist(), all_triangles=True
        )

    overlap = tree(points, faces).overlap(tree(hp, hf))
    i, j = np.array(overlap, dtype=int).reshape(-1, 2).T
    a, b = points[faces[i]], hp[hf[j]]
    crossed = penetrates(a, b) | penetrates(b, a)
    return {"overlap": len(i), "crossed": int(crossed.sum())}


def main():
    old, new, out = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    x, y = assembly(old), assembly(new)
    assert x[:2] == y[:2], "Frozen mesh or binary changed"
    a, ka, na, la, sa = channels(old)
    b, kb, nb, lb, sb = channels(new)
    v, _, f, r, _, _ = b
    assert la == lb and sa == sb and np.array_equal(a[2], f) and np.array_equal(a[3], r)
    moved = (ka[:, :, :3] != kb[:, :, :3]).any(axis=2)
    assert np.all(r[moved.any(axis=1)] == 1)
    assert np.array_equal(ka[:, :, 2:5], kb[:, :, 2:5])  # heights and original UVs
    assert np.array_equal(ka[:, :, 7:], kb[:, :, 7:])  # detail and shape keys
    fixed = ~np.isin(f, np.unique(f[moved.any(axis=1)]))
    assert np.array_equal(na[fixed], nb[fixed])
    assert ka[moved, 2].min() > 1.640
    result = []
    for data, asm in [(a, x), (b, y)]:
        points, faces, _, _, d, _ = data
        # The complete hair contact zone is static under all three channels.
        # Prove this from extrema, not a few expression samples.
        high = (points + np.maximum(d, 0).sum(axis=0))[:, 2] > 1.661
        assert not d[:, high].any()
        result.append(
            [
                hits((points + np.tensordot(w, d, axes=1)) * 1000, faces, asm[2])
                for w in [(0, 0, 0), (1, 1, 1), (1, 0.35, 0.85), (0.5, 0.5, 0.5)]
            ]
        )
    assert result[0][0]["crossed"] > 0
    assert all(row["overlap"] == 0 for row in result[1]), result
    for before, after in zip(check(a, b), check(b, a), strict=True):
        assert before["pairs"] == after["pairs"] and not after["field"]
    summary = {
        "frozen_sha256": x[0],
        "before_after": result,
        "changed": len(np.unique(f[moved])),
        "low_mm": float(kb[moved, 2].min() * 1000),
        "max_mm": float(np.linalg.norm((ka - kb)[:, :, :3], axis=2).max() * 1000),
        "neck_gap_lower_bound_mm": float(v[:, 2].min() * 1000 - y[-1]),
    }
    out.write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    print("CROWN", summary)


if __name__ == "__main__":
    main()
