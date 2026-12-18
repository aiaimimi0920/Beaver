"""Blender background: -- DESKTOP_DIR FIELD_DIR OUT_JSON. Independent face scope only."""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from field_intersections import check
from verify_liner_return import sections
from verify_oral_collar import channels, mixed_area


def protected(data, attributes, normals):
    # Exclude skin, ear panels, oral cavity, tongue and the rebuilt outer
    # wings. Keep lids, eyeballs, brows, highlights AND the other lash solids.
    tags = data[3]
    keep = ~np.isin(tags, [1, 2, 10, 11, 47, 48, 147, 148, 157, 158])
    keep &= ~np.isin(tags % 1000, [25, 42])
    return tags[keep], attributes[keep], normals[keep]


def eye_channels(a, b):
    ra, ka, na = protected(*a)
    rb, kb, nb = protected(*b)
    assert np.array_equal(ra, rb) and np.array_equal(na, nb)
    assert np.array_equal(ka[:, :, :3], kb[:, :, :3])
    assert np.array_equal(ka[:, :, 5:], kb[:, :, 5:])
    old, new = (v[:, :, 3:5].astype(float) for v in [ka, kb])
    walls = abs(np.linalg.det(old[:, 1:] - old[:, :1])) < 1e-12
    assert np.array_equal(walls, (old != new).any(axis=(1, 2)))
    assert len(ra) == 4844 and walls.sum() == 860
    assert np.all(np.isin(ra[walls], [13, 30]) | (ra[walls] >= 1000))
    return {
        "protected_faces": len(ra),
        "only_main_uv_changed": int(walls.sum()),
        "bit_identical_faces": int((~walls).sum()),
    }


def crossings(data, baseline):
    result = []
    tags = data[3] % 1000
    for row in check(data, baseline):
        pairs = tags[np.asarray(row["pairs"], dtype=int).reshape(-1, 2)]
        same = pairs[pairs[:, 0] == pairs[:, 1]]
        assert not np.isin(pairs, [10, 11]).any()
        assert not len(same)
        assert not np.all(np.isin(pairs, [1, 2]), axis=1).any()
        result.append(
            {
                "weights": row["weights"],
                "total": len(pairs),
                "same_region": len(same),
                "regions": row["pairs_by_region"],
            }
        )
    return result


def main():
    old, new, out = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    a, b = channels(old), channels(new)
    eyes = eye_channels(a[:3], b[:3])
    data, keys, _, _, mouth = b
    xyz, tri, _, reg, moves, _ = data
    assert mouth["lip_vertices"] == mouth["seam_edges"] == 60
    assert mouth["unpaired_or_reversed"] == mouth["collapsed_uv"] == 0
    assert np.sum(reg == 10) - np.sum(a[0][3] == 10) == 90
    uv = keys[:, :, 3:5].astype(float)
    assert np.all((uv >= 0) & (uv <= 1))
    assert np.min(abs(np.linalg.det(uv[:, 1:] - uv[:, :1]))) > 1e-12
    floors, area = mixed_area(xyz[tri], moves[:, tri])
    assert min(floors) > 0 and min(area) > 0
    wings = sections(data)
    assert wings["triangles"] == 428
    assert all(not r["inverted"] for r in wings["projected"])
    assert all(max(r["wing"], r["leaf"]) < 0.8 for r in wings["roots_mm"])
    rows = crossings(data, a[0])
    result = {
        "eyes": eyes,
        "oral": mouth,
        "liner": wings,
        "floor": float(min(floors)),
        "contacts": rows,
    }
    out.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(
        "INDEPENDENT_FACE",
        eyes,
        mouth,
        "same-region pairs",
        [r["same_region"] for r in rows],
    )


if __name__ == "__main__":
    main()
