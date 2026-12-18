"""Blender: FORK_DIR TRACE NEW_DIR RESULT [V07 [V10 [--entry-parent DIR RECEIPT]]]."""

import json
import sys
from collections import Counter, defaultdict
from itertools import pairwise
from pathlib import Path

import bpy
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from chin_entry_audit import check_parent
from disk_audit import chin_grid, restore_disks
from sleeve_audit import check_sleeves, rail_cells, trajectories
from surface_bands import surface_network
from surface_quality import check_flanks, check_profile, check_stations, corner_check
from verify_crown_fit import assembly, hits
from verify_oral_collar import channels, mixed_area
from verify_return_span import native, windows


def base_cells(trace):
    by_id = defaultdict(set)
    for k, row in zip(trace["source"], trace["faces"], strict=True):
        by_id[k].update(row)
    result = trace["chart"] + trace["fork"]
    for k, q in enumerate(trace["base"]):
        keys = {trace["origin"][i]: i for i in by_id[k]}
        if len(by_id[k]) == 4 and set(keys) == set(q):
            result.append([keys[i] for i in q])
    return result


def turns(p, paths):
    a, b, c = np.moveaxis(p[np.array(paths)], 1, 0)
    x, y = b - a, c - b
    turn = np.degrees(
        np.arctan2(np.linalg.norm(np.cross(x, y), axis=1), (x * y).sum(1))
    )
    spread = abs(np.log(np.linalg.norm(x, axis=1) / np.linalg.norm(y, axis=1)))
    return turn, spread


def metrics(p, paths):
    b = p[np.array(paths)[:, 1]]
    turn, spread = turns(p, paths)

    def stats(mask):
        return {
            "count": int(mask.sum()),
            "p90_peak": np.percentile(turn[mask], [90, 100]).tolist(),
            "over20": int((turn[mask] > 20).sum()),
            "spacing_p90": float(np.percentile(spread[mask], 90)),
        }

    z = b[:, 2]
    region = np.select(
        [z >= 1662, z < 1546, abs(b[:, 0]) >= 49, z < 1576, abs(b[:, 0]) < 17],
        ["forehead", "chin", "side", "mouth", "nose"],
        default="orbital_cheek",
    )
    return {
        "all": stats(z > 0),
        **{str(k): stats(region == k) for k in np.unique(region)},
    }


def inspect(folder, trace=None):
    info = json.loads((folder / "generation_report.json").read_text(encoding="utf-8"))
    data, keys, _, _, mouth = channels(folder)
    xyz, tri, f, r, moves, _ = data
    v, d, skin = native(data)
    mesh = bpy.data.objects["Face"].data
    crease = mesh.attributes["crease_edge"].data
    groups = mesh.attributes["FacialCreaseGroup"].data
    # Writing split normals adds sharp flags to the saved mesh. Those are
    # not necessarily authored shape constraints. Independently reconstruct
    # the actual anchor set and check against the pre-normal solve.
    hard = {
        i
        for e in mesh.edges
        if e.use_seam or crease[e.index].value > 0 or groups[e.index].value
        for i in e.vertices
    }
    if trace is None:
        bands = info["surface_bands"]
        assert hard == set(bands["hard"])
        assert not hard.intersection(bands["free"])
        cells = bands["cells"]
    else:
        assert np.array_equal(trace["faces"], f)
        assert np.array_equal(np.array(trace["points"])[f] * 1000, v[f])
        ids = set(skin.flat)
        cells = [q for q in base_cells(trace) if set(q) <= ids]
    graph = defaultdict(list)
    for i, (a, b, c) in enumerate(skin):
        for edge in ((a, b), (b, c), (c, a)):
            graph[tuple(sorted(edge))].append(i)
    used = set()
    for q in cells:
        matches = [
            i
            for a, b in zip(q, (*q[1:], q[0]))
            for i in graph[tuple(sorted((a, b)))]
            if set(skin[i]) <= set(q)
        ]
        assert (
            len(matches) == 4
            and len(set(matches)) == 2
            and not used.intersection(matches)
        )
        used.update(matches)
    paths, pairs = surface_network(cells, hard)
    if trace is None:
        assert len(paths) == bands["paths"] and len(pairs) == bands["coupled"]
    result = {
        "cells": len(cells),
        "coupled": len(pairs),
        "neutral": metrics(v, paths),
        "open": metrics(v + d, paths),
        "mouth": mouth,
    }
    bands = info.get("surface_bands", {})
    chin = chin_grid(cells, bands)
    for plan in info["chin_fork_transfer"]:
        rows = trajectories(chin, plan, bands.get("sleeves", []), hard)
        result[str(plan["side"])] = [
            {"ids": row, **metrics(v, list(zip(row, row[1:], row[2:])))["all"]}
            for row in rows
        ]
    uv = keys[:, :, 3:5].astype(float)
    if "sleeves" in bands:
        result["sleeves"] = check_sleeves(bands, f, uv, d)
    assert np.min(abs(np.linalg.det(uv[:, 1:] - uv[:, :1]))) > 1e-12
    floor, _ = mixed_area(xyz[tri], moves[:, tri])
    assert min(floor) > 0
    result.update(floor=float(min(floor)), vertices=len(v), triangles=len(f))
    features = Counter(
        (int(r[i]), keys[i].tobytes()) for i in np.flatnonzero(~np.isin(r, [1, 2]))
    )
    # Survivor order is checked at the point of cage transfer. Check it
    # again against all actual oriented triangles outside the new fans.
    retired = set(info.get("surface_retired", []))
    ids = [i for i in range(len(v) + len(retired)) if i not in retired]
    topology = {
        (int(tag), *(ids[i] for i in row)) for row, tag in zip(f, r, strict=True)
    }
    assert len(topology) == len(f)
    common = {}
    for path in paths:
        key = tuple(ids[i] for i in path)
        common[min(key, key[::-1])] = path
    return data, features, result, common, cells, topology


def check_fans(info, ca, cb, fa, fb, old_count, bv, bd, recycled):
    retired = set(info["surface_retired"])
    count = 2 * len(info["surface_cage"])
    assert len(retired) == 2 * count
    ids = [i for i in range(old_count) if i not in retired]
    neighbors = defaultdict(set)
    for q in ca:
        for i, j in pairwise([*q, q[0]]):
            neighbors[i].add(j)
            neighbors[j].add(i)
    # Each old pair has two trivalent face points and one midpoint.
    # The new center reuses one of those three indices; a triangle can
    # consequently keep its indices despite belonging to a replaced cell.
    inner = retired | {
        j for i in retired for j in neighbors[i] if len(neighbors[j]) == 3
    }
    inner.update(i for i, adj in neighbors.items() if len(adj & retired) == 2)
    assert len(inner) == 3 * count
    before = [q for q in ca if inner.intersection(q)]
    local = [q for q in cb if inner.intersection(ids[i] for i in q)]
    after = [[ids[i] for i in q] for q in local]
    assert (len(before), len(after)) == (6 * count, 4 * count)
    assert set(np.ravel(before)) - retired == set(np.ravel(after))
    for diff, cells in ((fa - fb, before), (fb - fa, after)):
        assert all(
            face[0] == 1 and any(set(face[1:]) <= set(q) for q in cells)
            for face in diff
        )
    # A recycled slot has a new geometric identity. The real replacement
    # corners, like all surviving corners, are certified by corner_check.
    local = [q for q in local if not recycled.intersection(q)]
    for t in np.linspace(0, 1, 17):
        points = (bv + t * bd)[np.asarray(local)]
        edges = np.roll(points, -1, axis=1) - points
        corners = np.cross(edges, np.roll(edges, -1, axis=1))
        assert np.min((corners * corners.mean(axis=1, keepdims=True)).sum(-1)) > 0
    return inner, ids


def rail_peaks(paths, old, new, native_paths):
    """Compare uninterrupted, matched runs; a branch never chooses a new direction."""
    incident = defaultdict(set)
    for k, (a, b, c) in enumerate(paths):
        for side in (a, c):
            incident[tuple(sorted((b, side)))].add(k)
    links = defaultdict(set)
    for nodes in incident.values():
        assert len(nodes) <= 2
        for i in nodes:
            links[i].update(nodes - {i})
    seen = set()
    peaks = []
    runs = []
    for k in range(len(paths)):
        if k in seen:
            continue
        stack = [k]
        component = []
        while stack:
            i = stack.pop()
            if i not in seen:
                seen.add(i)
                component.append(i)
                stack.extend(links[i])
        if len(component) >= 3:
            peaks.append(max(new[component]) - max(old[component]))
            runs.append(
                {
                    "stations": [native_paths[paths[i]] for i in sorted(component)],
                    "old_peak": float(max(old[component])),
                    "new_peak": float(max(new[component])),
                }
            )
    diff = np.array(peaks)
    return {
        "runs": len(peaks),
        "better_1deg": int((diff < -1).sum()),
        "worse_1deg": int((diff > 1).sum()),
    }, runs


def corner_range(points, cells):
    p = points[cells]
    edges = np.roll(p, -1, axis=1) - p
    corners = np.cross(edges, np.roll(edges, -1, axis=1))
    assert np.min((corners * corners.mean(axis=1, keepdims=True)).sum(-1)) > 0
    unit = edges / np.linalg.norm(edges, axis=2, keepdims=True)
    angles = np.degrees(np.arccos((-unit * np.roll(unit, 1, axis=1)).sum(-1)))
    return [float(angles.min()), float(angles.max())]


def sweep_rows(av, ad, bv, bd, ids, runs, candidate, previous, cells, stations, last):
    """Keep the same station membership as peaks migrate during speech."""
    segments = [r["stations"] for r in runs]
    starts = np.cumsum([0] + [len(row) for row in segments[:-1]])
    indices = np.concatenate(segments)
    original = np.asarray(ids)[indices]
    source_stations = np.asarray(ids)[stations]
    rows = np.array([[r["ids"] for r in candidate[s]] for s in ("-1", "1")])
    triples = np.lib.stride_tricks.sliding_window_view(rows, 3, axis=2)
    tips, ribbon = rail_cells(cells, rows)

    def peaks(p, paths):
        return np.maximum.reduceat(turns(p, paths)[0], starts)

    samples = []
    for t in np.linspace(0, 1, 17):
        p = bv + t * bd
        base = peaks(av + t * ad, original)
        current = peaks(p, indices)
        angles = turns(p, triples.reshape(-1, 3))[0].reshape(triples.shape[:-1])
        before = turns(av + t * ad, source_stations)[0]
        after = turns(p, stations)[0]
        entry = {
            "open": float(t),
            "max_increase": float(max(current - base)),
            "row_peaks": angles.max(axis=-1).tolist(),
            "junction_angles": corner_range(p, tips),
            "ribbon_angles": corner_range(p, ribbon),
            "worst_station_delta": float(max(after - before)),
        }
        if last is not None:
            lv, ld = last
            prior = lv + t * ld
            old_angles = turns(prior, stations)[0]
            entry["vs_last"] = {
                "worst_station_delta": float(max(after - old_angles)),
                "worst_run_delta": float(max(current - peaks(prior, indices))),
                "old_spikes": int(sum(old_angles > before + 1)),
                "reduced_spikes": int(
                    sum((old_angles > before + 1) & (after < old_angles))
                ),
            }
        if previous is not None:
            pv, pd = previous
            prior = peaks(pv + t * pd, indices)
            entry["vs_previous"] = {
                "max_increase": float(max(current - prior)),
                "better_1deg": int(sum(current < prior - 1)),
                "worse_1deg": int(sum(current > prior + 1)),
                "prior_regressions": [
                    [float(base[i]), float(prior[i]), float(current[i])]
                    for i in np.flatnonzero(prior > base + 1)
                ],
            }
        samples.append(entry)
    return samples


def main():
    old, trace, new, dst, *extra = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    a, ka, sa, pa, ca, fa = inspect(old, json.loads(trace.read_text(encoding="utf-8")))
    b, kb, sb, pb, cb, fb = inspect(new)
    info = json.loads((new / "generation_report.json").read_text(encoding="utf-8"))
    av, ad, _ = native(a)
    bv, bd, _ = native(b)
    faces, tags, topology, grid, recycled = restore_disks(info, b, fb, cb)
    restored, prior_cells = check_flanks(info, faces, tags, topology, grid)
    bands = info["surface_bands"]
    prior_paths = set(surface_network(grid, set(bands["hard"]))[0])
    count = len(av) - len(info["surface_retired"])
    kept = np.array([i for i in range(count) if i not in recycled])
    frozen, entry = bd, None
    if "chin_entry" in bands:
        assert len(extra) == 5 and extra[2] == Path("--entry-parent")
        frozen, entry = check_parent(
            *extra[3:], b, bands, np.array(list(pb.values())), kept, inspect, native
        )
        extra = extra[:2]
    references = []
    prior_mesh = {}
    for directory in extra:
        prior, _, _, pp, pc, fp = inspect(directory)
        pv, pd, _ = native(prior)
        assert len(pv) == count and fp == restored and pc == prior_cells
        check_stations(set(pp.values()), prior_paths, bands)
        if not references:
            prior_mesh = {"prior_faces": prior[2], "prior_cells": pc}
        # Float32 morph-minus-base at head height may differ by one ULP.
        # Compare the full unretargeted field. check_parent proves the exact
        # support of the new key; every geometric sweep below still uses bd.
        np.testing.assert_allclose(pd[kept], frozen[kept], atol=0.00012, rtol=0)
        references.append((pv, pd))
    assert len(references) <= 2
    previous, last = (references + [None, None])[:2]
    inner, ids = check_fans(
        info, ca, prior_cells, fa, restored, len(av), bv, bd, recycled
    )
    protected = [j for j in info["surface_bands"]["hard"] if ids[j] not in inner]
    assert np.array_equal(av[np.asarray(ids)[protected]], bv[protected])
    shared = sorted(
        key
        for key in pa.keys() & pb.keys()
        if not inner.intersection(key) and not recycled.intersection(pb[key])
    )
    assert len(shared) > 0.9 * len(pa)
    delta = {}
    runs = {}
    for mode, t in (("neutral", 0), ("open", 1)):
        ta, sa0 = turns(av + t * ad, [pa[key] for key in shared])
        tb, sb0 = turns(bv + t * bd, [pb[key] for key in shared])
        peaks, runs[mode] = rail_peaks(shared, ta, tb, pb)
        delta[mode] = {
            "shared": len(shared),
            "rail_peaks": peaks,
            "better_1deg": int((tb < ta - 1).sum()),
            "worse_1deg": int((tb > ta + 1).sum()),
            "max_increase": float(max(tb - ta)),
            "spacing_p90": [float(np.percentile(z, 90)) for z in (sa0, sb0)],
            "worst_increase_path": list(pb[shared[int(np.argmax(tb - ta))]]),
        }
    x, y = assembly(old), assembly(new)
    assert x[:2] == y[:2]
    hair = hits(b[0] * 1000, b[1], y[2])
    arc = windows(a, b)
    drift = max(
        abs(v)
        for row in arc
        for name in ("4", "8")
        for pair in row[name]["changes"].values()
        for v in pair
    )
    report = {
        "baseline": sa,
        "candidate": sb,
        "hair": hair,
        "jaw_max_delta": drift,
        "changed_features": sum((kb - ka).values()),
        "windows": arc,
        "same_stations": delta,
        "matched_runs": runs,
        "speech_sweep": sweep_rows(
            av,
            ad,
            bv,
            bd,
            ids,
            runs["neutral"],
            sb,
            previous,
            chin_grid(cb, bands),
            np.asarray([pb[key] for key in shared]),
            last,
        ),
        "quad_corners": corner_check(bv, bd, cb),
        "common_triangles": len(fa & fb),
    }
    if entry is not None:
        report["chin_entry"] = entry
    if last is not None:
        report["last_corners"] = corner_check(*last, prior_cells)
    profile = info["surface_bands"].get("profile")
    if profile:
        report["profile"] = check_profile(info, arc, native(a), native(b), ids)
    with dst.open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2, allow_nan=False)
    print(
        "BANDS",
        sa["neutral"]["all"],
        sb["neutral"]["all"],
        drift,
        hair,
        report["changed_features"],
    )
    assert sb["mouth"] == sa["mouth"] and kb == ka
    if not profile:
        assert drift < 1e-4
    assert not hair["crossed"]
    assert report["quad_corners"]["uncertified"] == 0
    for row in report["speech_sweep"]:
        assert row["max_increase"] <= 1, row
        assert row["worst_station_delta"] <= 1, row
        if last is not None:
            assert row["vs_last"]["worst_run_delta"] <= 1, row
            assert row["vs_last"]["worst_station_delta"] <= 1, row
            assert row["vs_last"]["old_spikes"] == row["vs_last"]["reduced_spikes"], row
        assert np.max(row["row_peaks"]) < 11, row
        for key, lower, upper in (
            ("junction_angles", 30, 155),
            ("ribbon_angles", 25, 158),
        ):
            lo, hi = row[key]
            assert lower < lo <= hi < upper, row
        if previous is not None:
            comparison = row["vs_previous"]
            assert not comparison["worse_1deg"], row
            assert all(c < a for a, _, c in comparison["prior_regressions"]), row
    for side in ("-1", "1"):
        for before, after in zip(sa[side], sb[side], strict=True):
            assert after["p90_peak"][1] < before["p90_peak"][1]
    for mode in ("neutral", "open"):
        assert delta[mode]["rail_peaks"]["worse_1deg"] == 0
        assert delta[mode]["worse_1deg"] == 0
        assert delta[mode]["better_1deg"] > delta[mode]["worse_1deg"]
        assert delta[mode]["spacing_p90"][1] < delta[mode]["spacing_p90"][0]
        for key, before in sa[mode].items():
            after = sb[mode][key]
            assert after["p90_peak"][0] <= before["p90_peak"][0], (
                mode,
                key,
                before,
                after,
            )
    with dst.with_suffix(".npz").open("xb") as file:
        detail = {}
        if previous is not None:
            pv, pd = previous
            detail = {"previous": pv, "previous_open": pv + pd, "new_open": bv + bd}
        if last is not None:
            lv, ld = last
            detail.update(
                last=lv,
                last_open=lv + ld,
                stations=np.asarray([pb[key] for key in shared]),
                source_stations=np.asarray([pa[key] for key in shared]),
                old_open=av + ad,
            )
        np.savez_compressed(
            file,
            old=av,
            old_faces=a[2],
            old_cells=ca,
            new=bv,
            new_faces=b[2],
            new_regions=b[3],
            new_cells=cb,
            **prior_mesh,
            **detail,
        )


if __name__ == "__main__":
    main()
