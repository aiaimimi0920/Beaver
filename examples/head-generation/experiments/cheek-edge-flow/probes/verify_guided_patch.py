"""Compare both generated GLBs by physical triangle identity, not face order."""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from ribbon_glb import primitive


def read(directory):
    xyz, tri, normals, poses, uv = primitive(directory / "semantic_face_export.glb")
    positions = [tuple(v) for v in xyz]
    keys = [tuple(sorted(positions[i] for i in t)) for t in tri]
    return xyz, tri, normals, poses, uv, keys


def isolate(model, other, field=False):
    xyz, tri, normals, poses, uv, keys = model
    fixed = Counter(other[-1])
    patch = []
    for i, k in enumerate(keys):
        if not fixed[k]:
            patch.append(i)
        else:
            fixed[k] -= 1
    # Compare attributes on all common faces including eyes, mouth and ears.
    # Shared perimeter vertices may have updated smooth normals, but no
    # changed position, pose or UV channel.
    adjacent = defaultdict(list)
    for i, k in enumerate(keys):
        a, b, c = k
        for edge in ((a, b), (b, c), (a, c)):
            adjacent[edge].append(i)
    inside = set(patch)
    touched = {
        edge: pair for edge, pair in adjacent.items() if inside.intersection(pair)
    }
    rim = {e for e, pair in touched.items() if len(pair) == 1}
    assert len(rim) == (12 if field else 0)
    touched = {e: pair for e, pair in touched.items() if e not in rim}
    assert all(len(pair) == 2 for pair in touched.values())
    border = {edge for edge, pair in touched.items() if not set(pair) <= inside}
    # One unchanged corner triangle on each side still belongs to the
    # twelve-edge construction chart, but not to its geometric difference.
    assert len(border) == (66 if field else 22)
    ring = {p for e in border for p in e}
    assert len(ring) == (68 if field else 22)
    if field:
        # Also compare the open return including each vertex's texture and
        # morph channels; geometry identity alone would miss sliding UVs.
        open_pts = {p for e in rim for p in e}
        rim_payload = {
            tuple(
                np.concatenate(
                    [
                        xyz[i],
                        *(layer[i] for layer in uv),
                        *(d[i] for d, _ in poses.values()),
                    ]
                )
            )
            for i in np.unique(tri[patch])
            if tuple(xyz[i]) in open_pts
        }
    immutable = np.column_stack((xyz, *uv, *(d for d, n in poses.values())))
    lighting = np.column_stack((normals, *(n for d, n in poses.values())))
    common = Counter()
    for i, t in enumerate(tri):
        if i not in inside:
            f = tuple(
                immutable[v].tobytes()
                + (b"" if tuple(xyz[v]) in ring else lighting[v].tobytes())
                for v in t
            )
            common[min(f[j:] + f[:j] for j in range(3))] += 1
    stats = {}
    for name, p in (("neutral", xyz), ("open", xyz + poses["MouthOpen"][0])):
        a, b, c = np.moveaxis(p[tri], 1, 0)
        n = np.cross(b - a, c - a)
        n /= np.linalg.norm(n, axis=1)[:, None]
        for side in (-1, 1):
            values = []
            for (u, v), (i, j) in touched.items():
                if side * u[0] <= 0:
                    continue
                deg = np.degrees(
                    np.arctan2(np.linalg.norm(np.cross(n[i], n[j])), n[i] @ n[j])
                )
                values.append(float(deg))
            stats[f"{name}_{side}"] = {
                "edges": len(values),
                "p90": float(np.percentile(values, 90)),
                "peak": max(values),
            }
    signs = []
    projected = np.column_stack(
        (0.5 + xyz[:, 0] / 0.235, 1 - (xyz[:, 2] + 0.021 - 1.5) / 0.31)
    )
    projection_error = float(np.max(np.abs(np.clip(projected, 0, 1) - uv[1])))
    assert projection_error < 1e-6
    for channel, layer in enumerate(uv):
        a, b, c = np.moveaxis(layer[tri[patch]].astype(float), 1, 0)
        det = (b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0]
        if channel == 0:
            # The skin texture is mirrored; no fold or zero footprint
            # within either cheek. UV2 is a planar projection, not an atlas.
            side = np.sign(xyz[tri[patch, 0], 0])
            assert abs(det).min() > 1e-12
            if field:
                # The return is a second UV island with opposite handedness.
                # Its 55 triangles per side keep their original UVs.
                for sign in (-1, 1):
                    assert sum((side == sign) & (np.sign(det) * side < 0)) == 55
            else:
                assert len(set(np.sign(det) * side)) == 1
        signs.append(
            [int(sum(det < -1e-12)), int(sum(abs(det) <= 1e-12)), int(sum(det > 1e-12))]
        )
    return (
        {
            "faces": len(inside),
            "hinges": stats,
            "uv_signs": signs,
            "projection_error": projection_error,
        },
        (border, rim, rim_payload) if field else border,
        common,
    )


def main():
    old, new, out = map(Path, sys.argv[1:])
    a, b = read(old), read(new)
    report = json.loads((new / "generation_report.json").read_text(encoding="utf-8"))
    field = report["experimental_authored_jaw_junction"]["extent"] == "field"
    before, collar, common = isolate(a, b, field)
    after, border, stable = isolate(b, a, field)
    assert (before["faces"], after["faces"]) == ((342, 350) if field else (30, 46))
    assert collar == border
    result = {
        "before": before,
        "after": after,
        "outside_faces": sum(common.values()),
        "unmatched_outside_faces": sum((common - stable).values()),
    }
    out.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print("GUIDED_PATCH", result)
    assert common == stable
    for name, metrics in after["hinges"].items():
        assert all(metrics[k] <= before["hinges"][name][k] for k in ("peak", "p90")), (
            name
        )


if __name__ == "__main__":
    main()
