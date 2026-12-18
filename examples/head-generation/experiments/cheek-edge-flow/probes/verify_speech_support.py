"""Blender background: -- ORAL_DIR SPEECH_DIR LOCAL_JSON. Compare actual GLB corners."""

import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from field_intersections import check
from verify_oral_collar import channels, mixed_area


def hinges(f, region, ids, xyz):
    # Include the interface with the fixed surface. Omit only the intentional
    # centre crease, and do not compare a skin normal to an oral bag normal.
    by_edge = defaultdict(list)
    for i in np.flatnonzero(region == 1):
        for a, b in zip(f[i], np.roll(f[i], -1)):
            by_edge[tuple(sorted((a, b)))].append(i)
    inside = set(ids)
    pairs = []
    for (a, b), rows in by_edge.items():
        if len(rows) != 2 or max(abs(xyz[a, 0]), abs(xyz[b, 0])) < 1e-7:
            continue
        if inside.intersection(rows):
            pairs.append(rows)
    return np.array(pairs)


def profile(data, pairs, affected):
    xyz, tri, _, _, moves, _ = data
    floor, _ = mixed_area(xyz[tri[affected]], moves[:, tri[affected]])
    result = []
    for t in np.linspace(0, 1, 17):
        a, b, c = np.moveaxis((xyz + t * moves[0])[tri], 1, 0)
        normal = np.cross(b - a, c - a)
        normal /= np.linalg.norm(normal, axis=1)[:, None]
        left, right = normal[pairs].transpose(1, 0, 2)
        angles = np.degrees(np.arccos(np.clip((left * right).sum(axis=1), -1, 1)))
        result.append([float(t), float(np.percentile(angles, 90)), float(max(angles))])
    return {"mixed_floor": float(floor.min()), "weight_p90_peak": result}


def rotations(data, affected):
    xyz, tri, _, _, moves, _ = data

    def normal(t):
        a, b, c = np.moveaxis((xyz + t * moves[0])[tri[affected]], 1, 0)
        n = np.cross(b - a, c - a)
        return n / np.linalg.norm(n, axis=1)[:, None]

    base = normal(0)
    rows = []
    for t in np.linspace(0, 1, 17):
        dot = (base * normal(t)).sum(axis=1)
        degrees = np.degrees(np.arccos(np.clip(dot, -1, 1)))
        rows.append([float(t), float(np.percentile(degrees, 90)), float(degrees.max())])
    return rows


def main():
    args = sys.argv[sys.argv.index("--") + 1 :]
    roll = args[-1:] == ["--roll"]
    old, new, out = map(Path, args[:-1] if roll else args)
    a, ka, na, la, before = channels(old)
    b, kb, nb, lb, after = channels(new)
    _, _, fa, ra, _, _ = a
    _, _, f, r, _, _ = b
    assert np.array_equal(fa, f) and np.array_equal(ra, r) and la == lb
    assert after["lip_vertices"] == after["seam_edges"] == 60
    assert after["unpaired_or_reversed"] == 0 and after["mixed_floor"] > 0
    assert after["collapsed_uv"] == 0
    # Every corner: neutral geometry, mapping channels 1+2, X movement,
    # and both blink offsets are frozen.
    for sl in (slice(3), slice(5, 10), slice(12, None)):
        assert np.array_equal(ka[:, :, sl], kb[:, :, sl])
    uv0, uv1 = ka[:, :, 3:5], kb[:, :, 3:5]
    caps = (uv0 != uv1).any(axis=(1, 2))
    if roll:
        from verify_crown_fit import assembly

        assert assembly(old)[:2] == assembly(new)[:2]
        assert not caps.any() and before == after
        assert np.array_equal(na[:, :, :3], nb[:, :, :3])
        assert np.array_equal(na[:, :, 6:], nb[:, :, 6:])
        assert min(abs(np.linalg.det(uv1[:, 1:] - uv1[:, :1]))) > 1e-12
    else:
        assert before["collapsed_uv"] == 28
        assert caps.sum() == 28 and np.all(r[caps] == 11)
        assert np.all(np.ptp(ka[caps, :, 2], axis=1) == 0)
        assert np.all(np.linalg.det(uv1[caps, 1:] - uv1[caps, :1]) < -1e-12)
        assert np.all(uv1[caps] >= uv0[r == 11].min(axis=(0, 1)))
        assert np.all(uv1[caps] <= uv0[r == 11].max(axis=(0, 1)))
    mask = (ka[:, :, 10:12] != kb[:, :, 10:12]).any(axis=2)
    moved = np.unique(f[mask])
    affected = np.flatnonzero(mask.any(axis=1))
    assert len(moved) > 0 and np.all(r[affected] == 1)
    assert set(moved).isdisjoint(lb)
    xyz = np.zeros((f.max() + 1, 3))
    xyz[f] = ka[:, :, :3]
    center = moved[abs(xyz[moved, 0]) <= 1e-7]
    if roll:
        assert len(center) == 5 and min(xyz[center, 2]) > 1.549
    else:
        assert len(center) == 0
    lip = xyz[list(lb)]
    assert np.max(xyz[moved, 2]) < min(lip[:, 2])
    assert np.max(abs(xyz[moved, 0])) < 1.5 * max(abs(lip[:, 0]))
    assert np.min(xyz[moved, 2]) > min(lip[:, 2]) - 1.5 * max(abs(lip[:, 0]))
    # Normals can change at the shared lip and at first neighbours of
    # MouthOpen motion. All remaining corner channels must be identical.
    exterior = ~np.isin(f, list(lb))
    assert np.array_equal(na[exterior, :3], nb[exterior, :3])
    fixed = exterior & (~np.isin(f, f[affected]))
    assert np.array_equal(na[fixed], nb[fixed])
    pairs = hinges(f, r, affected, xyz)
    base, candidate = [profile(data, pairs, affected) for data in (a, b)]
    assert candidate["mixed_floor"] > base["mixed_floor"] > 0
    assert base["weight_p90_peak"][0] == candidate["weight_p90_peak"][0]
    for previous, current in zip(
        base["weight_p90_peak"][1:], candidate["weight_p90_peak"][1:], strict=True
    ):
        assert current[1] < previous[1] and current[2] < previous[2], (
            previous,
            current,
        )
    rows = []
    for old_hits, new_hits in zip(check(a, b), check(b, a), strict=True):
        assert old_hits["pairs"] == new_hits["pairs"]
        assert not any({r[i], r[j]} & {10, 11} for i, j in new_hits["pairs"])
        assert not set(affected).intersection(np.ravel(new_hits["pairs"]))
        rows.append({"weights": new_hits["weights"], "unrelated": new_hits["total"]})
    result = {
        "before": base,
        "after": candidate,
        "seam": after,
        "changed_vertices": len(moved),
        "support_faces": len(affected),
        "hinges": len(pairs),
        "crossings": rows,
        "max_change_mm": float(
            np.max(np.linalg.norm(ka[:, :, 9:12] - kb[:, :, 9:12], axis=2)) * 1000
        ),
    }
    if roll:
        assert result["max_change_mm"] < 1 and len(pairs) == 550
        result["face_rotation"] = [rotations(data, affected) for data in (a, b)]
    out.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(
        "SPEECH", len(moved), len(pairs), base["mixed_floor"], candidate["mixed_floor"]
    )


if __name__ == "__main__":
    main()
