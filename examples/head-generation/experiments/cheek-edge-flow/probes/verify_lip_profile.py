"""Blender background -- WALL_DIR PROFILE_DIR OUT_JSON; paired volume check."""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from field_intersections import check
from verify_crown_fit import assembly
from verify_oral_collar import channels, mixed_area
from verify_speech_support import hinges, profile


def main():
    old, new, out = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    a, ka, na, la, sa = channels(old)
    b, kb, nb, lb, sb = channels(new)
    x, y = assembly(old), assembly(new)
    assert x[:2] == y[:2] and sa == sb and la == lb and len(lb) == 60
    _, _, f, r, _, _ = b
    assert np.array_equal(a[2], f) and np.array_equal(a[3], r)
    assert np.array_equal(ka[:, :, 0], kb[:, :, 0]) and np.array_equal(
        ka[:, :, 2:9], kb[:, :, 2:9]
    )
    # Blender stores the posed coordinates in float32; subtracting the new
    # rest positions on export can change a Y displacement by one ULP.
    err = np.max(abs(ka[:, :, 9:] - kb[:, :, 9:]))
    assert np.array_equal(ka[:, :, 9], kb[:, :, 9]) and np.array_equal(
        ka[:, :, 11:], kb[:, :, 11:]
    )
    assert err <= np.spacing(np.float32(0.1))
    moved = ka[:, :, 1] != kb[:, :, 1]
    ids = np.unique(f[moved])
    xyz = np.zeros((f.max() + 1, 3))
    xyz[f] = ka[:, :, :3]
    bottom, top = np.min(xyz[list(lb), 2]), np.max(xyz[list(lb), 2])
    affected = moved.any(axis=1)
    assert set(ids).isdisjoint(lb) and np.all(r[affected] == 1)
    assert not np.isin(f[~affected], ids).any()
    assert np.all(abs(xyz[ids, 0]) < 0.025)
    assert np.all((xyz[ids, 2] > 1.548) & (xyz[ids, 2] < 1.575))
    assert np.all(abs(xyz[ids[xyz[ids, 2] < bottom], 0]) > 1e-7)
    outside = ~np.isin(f, f[affected])
    assert np.array_equal(na[outside], nb[outside])
    assert np.array_equal(ka[~affected], kb[~affected])
    before, after = [
        float(mixed_area(v[t[affected]], d[:, t[affected]])[0].min())
        for v, t, _, _, d, _ in (a, b)
    ]
    print("AREA", before, after, len(ids), err, flush=True)
    stats = {}
    for name, group in [
        ("lower", ids[xyz[ids, 2] < bottom]),
        ("upper", ids[xyz[ids, 2] > top]),
    ]:
        mask = np.flatnonzero(np.isin(f, group).any(axis=1))
        pairs = hinges(f, r, mask, xyz)
        prior, current = [profile(data, pairs, mask) for data in (a, b)]
        stats[name] = {
            "stations": len(group),
            "hinges": len(pairs),
            "before": prior,
            "after": current,
        }
        print(
            name,
            len(group),
            len(pairs),
            prior["weight_p90_peak"][::8],
            current["weight_p90_peak"][::8],
            flush=True,
        )
    checks = []
    for first, last in zip(check(a, b), check(b, a), strict=True):
        assert first["pairs"] == last["pairs"] and not last["field"]
        assert not any({r[i], r[j]} & {10, 11} for i, j in last["pairs"])
        checks.append(last["total"])
    result = {
        "support": stats,
        "floor": [before, after],
        "offset_mm": float(np.max(abs(ka[:, :, 1] - kb[:, :, 1])) * 1000),
        "outside_triangles": int((~affected).sum()),
        "shape_error": float(err),
        "same_crossings": checks,
        "neck_gap_lower_bound_mm": float(b[0][:, 2].min() * 1000 - y[-1]),
    }
    out.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    assert after >= before > 0 and result["offset_mm"] < 3
    assert sum(s["stations"] for s in stats.values()) == len(ids)
    for s in stats.values():
        u, v = [np.array(s[k]["weight_p90_peak"]) for k in ("before", "after")]
        assert np.all(v[:, 1:] < u[:, 1:]), (u, v)
    print("LIP_PROFILE_PASS")


if __name__ == "__main__":
    main()
