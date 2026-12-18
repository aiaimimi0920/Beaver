"""Independent export audit of the cheek-to-chin reweave. No layout imports."""

from collections import Counter, defaultdict
from itertools import pairwise

import numpy as np
from disk_audit import chin_grid, prior_grid

from surface_bands import surface_network


def trajectories(cells, plan, sleeves, hard):
    """Trace from unchanged entry edges. Only opposite sides of real fans count."""
    old = prior_grid(cells, sleeves)
    r = plan["ring"]
    neighbors = defaultdict(set)
    for q in old:
        for i, j in pairwise([*q, q[0]]):
            neighbors[i].add(j)
            neighbors[j].add(i)
    (top,) = (neighbors[r[7]] & neighbors[r[9]]) - {r[8]}
    paths, _ = surface_network(old)
    follow = {(i, j): k for a, j, b in paths for i, k in ((a, b), (b, a))}
    rows = []
    for a, b in [(r[9], top), (r[8], r[7]), (plan["free"][3], plan["free"][5])]:
        path = [a, b]
        while len(path) < 7:
            path.append(follow[tuple(path[-2:])])
        rows.append(path[::-1])
    if sleeves:
        (patch,) = [p for p in sleeves if p["side"] == plan["side"]]
        paths, _ = surface_network(cells, hard)
        next_edge = {(i, j): k for a, j, b in paths for i, k in ((a, b), (b, a))}
        for row in rows:
            del row[2:]
            while row[-1] not in hard:
                nxt = next_edge[tuple(row[-2:])]
                assert nxt not in row and len(row) < 11
                row.append(nxt)
            assert len(row) == 11
        assert rows == patch["rails"] and len(set(np.ravel(rows))) == 33
    keys = {frozenset(q) for q in cells}
    for a, b in pairwise(rows):
        for i in range(len(a) - 1):
            assert frozenset(a[i : i + 2] + b[i : i + 2]) in keys
    return rows


def harmonic_residual(grid, inside, data):
    # Independent one-ring residual, not the generating inverse Laplacian.
    neighbors = defaultdict(set)
    for q in grid:
        for a, b in pairwise([*q, q[0]]):
            neighbors[a].add(b)
            neighbors[b].add(a)
    err = [data[i] - data[sorted(neighbors[i])].mean(0) for i in inside]
    return float(np.max(np.abs(err)))


def check_sleeves(bands, faces, uv, motion):
    """Check values on exported corners, not the pre-export interpolation matrix."""
    report = []
    plans = bands.get("sleeves", [])
    for plan in plans:
        grid, inside, rim = plan["cells"], plan["inside"], plan["rim"]
        domain = set(inside + rim)
        active = set(plan["active"])
        assert len(domain) == 49 and len(set(inside)) == 25 and len(set(rim)) == 24
        assert set(inside) <= active and not active.intersection(bands["hard"])
        assert active - set(inside) <= set(bands["free"])
        assert len(grid) == 36 and set(np.ravel(grid)) == domain
        assert {i for _, q in plan["removed"] for i in q} == set(inside[:18] + rim)
        local = np.isin(faces, list(domain)).all(1)
        assert np.all(local[np.isin(faces, inside).any(1)])
        tris, maps = faces[local], uv[local]
        assert len(tris) == 72
        signed = np.linalg.det(maps[:, 1:] - maps[:, :1])
        assert (signed * np.sign(signed[0]) > 1e-10).all()
        coords = np.zeros((len(motion), 2))
        coords[tris] = maps
        np.testing.assert_array_equal(coords[tris], maps)
        duv = harmonic_residual(grid, inside, coords)
        dpose = harmonic_residual(grid, inside, motion)
        assert duv < 2e-7 and dpose < 0.00024, (duv, dpose)
        report.append(
            {
                "side": plan["side"],
                "uv_residual": duv,
                "speech_residual_mm": dpose,
                "min_abs_uv_det": float(abs(signed).min()),
            }
        )
    return report


def rail_cells(cells, rows):
    ribbon = [q for q in cells if set(q) <= set(rows.flat)]
    if rows.shape[-1] == 7:
        poles = set(rows[:, 1, -1])
        tips = [q for q in cells if poles.intersection(q)]
        assert len(tips) == 6 and len(ribbon) == 24
    else:
        # Measure all the replacement cells touching a pole, not a fictional
        # continuation across a trivalent endpoint of the old fork.
        valence = Counter(np.ravel(cells))
        tips = [q for q in cells[-72:] if any(valence[i] != 4 for i in q)]
        assert len(tips) >= 16 and len(ribbon) == 40
    return tips, ribbon


def new_station_check(after, measure):
    """Include every changed triplet and independently measure the stop at the seam."""
    bands = after.bands
    plans = bands.get("sleeves", [])
    if not plans:
        return []
    inside = {i for plan in plans for i in plan["inside"]}
    mouth = bands.get("mouth_ribbons", [])
    chin = chin_grid(bands["cells"], bands)
    old = prior_grid(chin, plans)
    survived = {t for t in surface_network(old, after.hard)[0] if inside.isdisjoint(t)}
    new = np.array(
        [t for t in surface_network(chin, after.hard)[0] if t not in survived]
    )
    assert len(new) == 100 and set(map(tuple, new)) <= set(map(tuple, after.paths))
    left, right = after.rows
    np.testing.assert_array_equal(left[:, -1], right[:, -1])
    middle = left[:, -1]
    assert set(middle) <= after.hard and np.max(np.abs(after.points[middle, 0])) < 0.01
    # This is NOT a claimed station through a hard edge. Check how the
    # one-sided tangents meet, independently of longitudinal peak reports.
    stops = np.stack((left[:, -2], middle, right[:, -2]), axis=1)
    assert not np.isin(after.paths[:, 1], middle).any()
    if "surround" in bands:
        protected = after.hard | set(after.rows.flat)
        for row in bands["profile"]:
            protected.update(row["arc"] + row["bridge"])
        for row in bands["commissures"]:
            protected.update(row["nodes"][i] for i in (0, 1, 5))
        a, b = [row["active"] for row in bands["surround"]]
        assert len(a) == len(b) and len(set(a + b)) == 2 * len(a)
        assert not protected.intersection(a + b)
        assert (after.points[a, 0] < 0).all() and (after.points[b, 0] > 0).all()
        assert not after.moves[1:, a + b].any()
        if mouth:
            mask = ~np.isin(a, mouth[0]["inside"])
            np.testing.assert_array_equal(mask, ~np.isin(b, mouth[1]["inside"]))
            a, b = np.array(a)[mask], np.array(b)[mask]
        distance = np.linalg.norm(
            after.points[a] * [-1, 1, 1] - after.points[b], axis=1
        )
        assert distance.max() < 0.05
        assert all(r["peak_mm"] < 1.5 for r in bands["surround"])
    results = []
    for t in np.linspace(0, 1, 17):
        p = after.points + t * after.moves[0]
        turn, ratio = measure(p, new)
        angle, length = measure(p, stops)
        assert turn.max() < 45 and ratio.max() < 3
        assert max(angle) < 22 and max(length) < 1.01
        results.append(
            {
                "open": float(t),
                "stations": len(new),
                "peak_deg": float(turn.max()),
                "max_ratio": float(ratio.max()),
                "seam_turn_deg": angle.tolist(),
                "seam_ratio": length.tolist(),
            }
        )
    return results
