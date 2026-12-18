"""Independently recover the two lower-eye strips and audit the exported channels."""

import numpy as np
from course_audit import normal_decay
from lid_sweep_audit import sweep_chart
from physical_turn import follow
from surface_quality import corner_check


def orbital_banks(parent, index, side):
    table, lanes, prior = sweep_chart(parent, index, side)
    posts = follow(parent.paths, table, 0, 1)
    lateral = table[:9, 2:]
    medial = table[11:, 2:]
    tail = follow(parent.paths, medial.T, 0, 2)
    np.testing.assert_array_equal(lanes, lateral[2:6, :2])
    ids = np.r_[lateral, medial].ravel()
    step = parent.source["surface_crown"]["malar_step"]["panels"]
    (junction,) = [s for s in step if s["side"] == side]
    assert len(set(ids)) == 63 and not set(ids) & parent.hard
    assert not np.isin(ids, junction["cells"]).any()
    assert not np.isin(
        ids, np.r_[table[:, :2].ravel(), table[9:11].ravel(), tail[:, -2:].ravel()]
    ).any()
    return {
        "side": side,
        "active": ids.tolist(),
        "lateral": lateral.tolist(),
        "medial": medial.tolist(),
        "lanes": lanes.tolist(),
        "inner": medial[5:11].tolist(),
        "sweep": prior.tolist(),
        "posts": np.r_[posts[:9], posts[11:]].tolist(),
        "rows": [lateral.T.tolist(), tail.tolist()],
    }


def temporal_banks(parent, index, side):
    """Reconstruct the chart from perpendicular paths, not the fitter's rays."""
    plans = parent.source["surface_bands"]["insets"]
    (orbit,) = [
        r["orbit"]
        for r in plans
        if "orbit" in r and side * parent.points[index[r["nodes"][0]], 0] > 0
    ]
    strip = index[orbit["strip"]]
    lines = follow(parent.paths, strip[:2].T, 10, 2).T
    table = follow(parent.paths, lines, 1, 2)[::-1]
    grid = table[4:11, 2:6]
    previous = index[orbit["canthus"]["active"]]
    upper = index[orbit["blink"]["upper"][0]["active"]]
    anchors = table[4:7, 6]
    crown = parent.source["surface_crown"]
    (lower,) = [r for r in crown["orbit_finish"]["panels"] if r["side"] == side]
    np.testing.assert_array_equal(previous, table[3::-1, 2:6].ravel())
    assert table.shape == (14, 7) and np.unique(table).size == table.size
    assert not np.isin(grid, lower["active"] + previous.tolist()).any()
    assert not parent.hard.intersection(grid.flat)
    assert set(anchors) <= parent.hard and len(np.intersect1d(upper, grid)) == 8
    return {
        "side": side,
        "active": grid.ravel().tolist(),
        "turn": grid[1:4].tolist(),
        "exit": grid[2:5].tolist(),
        "outer": grid[:, 2:].tolist(),
        "canthus": previous.tolist(),
        "upper": upper.tolist(),
        "anchors": anchors.tolist(),
        "rows": table[1:13, 2:6].T.tolist(),
        "posts": table[4:11].tolist(),
    }


def medial_bank(parent, index, side):
    row = orbital_banks(parent, index, side)
    grid = np.asarray(row["medial"])
    posts = follow(parent.paths, grid, 2, 2)
    # Independent trace from the old sweep (not the generated handle list).
    np.testing.assert_array_equal(posts[:, :6], row["posts"][9:])
    cross = follow(parent.paths, posts[:, 5][None], 0, 0)
    ids = np.r_[grid.ravel(), cross[0, 4:]]
    np.testing.assert_array_equal(grid.ravel(), row["active"][27:])
    assert len(set(ids)) == 44 and not parent.hard.intersection(ids)
    assert not np.isin(ids, posts[:, :2]).any() and not np.isin(ids, posts[:, 6]).any()
    return {
        "side": side,
        "active": ids.tolist(),
        "medial": grid.tolist(),
        "posts": posts.tolist(),
        "extension": cross[0, 4:].tolist(),
    }


def lateral_bank(parent, index, side):
    """Start at the fixed contact rails and trace three supports, then the exit."""
    row = orbital_banks(parent, index, side)
    contact = np.array(row["posts"])[:9, :2]
    posts = follow(parent.paths, contact, 0, 4)
    grid = posts[:, 2:5]
    rows = follow(parent.paths, grid.T, 0, 0)
    np.testing.assert_array_equal(grid, row["lateral"])
    np.testing.assert_array_equal(rows, row["rows"][0])
    return {
        "side": side,
        "active": grid.ravel().tolist(),
        "rows": rows.tolist(),
        "posts": posts.tolist(),
    }


def nasal_bank(parent, index, side):
    """Trace the inner bank through the fixed contact and the cheek return."""
    fan = medial_bank(parent, index, side)
    posts = follow(parent.paths, np.asarray(fan["posts"])[:, :2], 0, 5)
    np.testing.assert_array_equal(posts, fan["posts"])
    np.testing.assert_array_equal(posts[4:, 5], fan["extension"])
    return {
        "side": side,
        "active": posts[:, 2:5].ravel().tolist(),
        "posts": posts.tolist(),
    }


def relay_bank(parent, index, side):
    """Trace back from the outer corner, not from the generator's blink wedge."""
    (orbit,) = [
        r["orbit"]
        for r in parent.source["surface_bands"]["insets"]
        if "orbit" in r and side * parent.points[index[r["nodes"][0]], 0] > 0
    ]
    strip = index[orbit["strip"]]
    rails = follow(parent.paths, strip[:2].T, 26, 0).T[:17]
    posts = follow(parent.paths, rails, 0, 1)
    grid = posts[3:14, 1:4]
    prior = index[orbit["blink"]["upper"][1]["active"]]
    np.testing.assert_array_equal(
        prior, np.r_[grid[8:3:-1, :2].ravel(), grid[3:1:-1, 0]]
    )
    assert not np.isin(grid, index[orbit["locked"]]).any()
    crown = parent.source["surface_crown"]
    for panels in (
        crown["medial_fan"]["panels"],
        crown["temple_arch"],
        crown["lid_junction"]["panels"],
    ):
        (panel,) = [p for p in panels if p["side"] == side]
        assert not np.isin(grid, panel["active"]).any()
    return {
        "side": side,
        "active": grid.ravel().tolist(),
        "prior": prior.tolist(),
        "rows": rails[:, 1:4].T.tolist(),
        "posts": posts[4:12].tolist(),
    }


def check_orbits(
    a,
    b,
    index,
    trace_quads,
    *,
    temporal=False,
    junction=False,
    medial=False,
    relay=False,
    lateral=False,
    nasal=False,
):
    assert a.hard == b.hard and a.oral == b.oral and a.flags == b.flags
    assert b.floor > 0 and a.sha256 != b.sha256
    assert trace_quads(a) == trace_quads(b)
    for k in ("faces", "cells", "paths", "tags"):
        np.testing.assert_array_equal(getattr(a, k), getattr(b, k))
    np.testing.assert_array_equal(a.moves[0], b.moves[0])
    bands = a.source["surface_bands"]
    assert bands == b.source["surface_bands"] and "lower_arc" in bands
    current = b.source["surface_crown"]
    stage = "temporal_arc" if temporal else "orbit_finish"
    if junction:
        assert not temporal and "temple_arch" in current
        stage = "lid_junction"
    if medial:
        assert not temporal and not junction and "brow_flow" in current
        stage = "medial_fan"
    if relay:
        assert not (temporal or junction or medial) and "wing_turn" in current
        stage = "upper_relay"
    if lateral:
        assert not (temporal or junction or medial or relay)
        assert "malar_crossing" in current
        stage = "lateral_blink"
    if nasal:
        assert not (temporal or junction or medial or relay or lateral)
        assert "lateral_blink" in current
        stage = "nasal_blink"
    assert {k: v for k, v in current.items() if k != stage} == a.source["surface_crown"]
    plan = current[stage]
    bank, n, triangles, moving, count, boundary = (
        (temporal_banks, 28, 77, 11, 160, 46)
        if temporal
        else (medial_bank, 44, 120, 21, 244, 68)
        if medial
        else (relay_bank, 33, 95, 21, 192, 62)
        if relay
        else (lateral_bank, 27, 79, 27, 160, 54)
        if lateral
        else (nasal_bank, 36, 102, 21, 208, 64)
        if nasal
        else (orbital_banks, 63, 181, 48, 368, 118)
    )
    assert plan["shading"]["fans"] == 2 * n
    assert [r["side"] for r in plan["panels"]] == [-1, 1]
    result, controls = [], []
    for key, record in enumerate(plan["panels"], 1):
        side = record["side"]
        row = bank(a, index, side)
        ids = np.asarray(row["active"])
        assert len(set(ids)) == n
        np.testing.assert_array_equal(ids, record["active"])
        mask = np.isin(a.faces, ids).any(1)
        ring = a.faces[mask]
        assert len(ring) == triangles and (a.tags[mask] == 1).all()
        assert (side * b.points[ring, 0] > 0).all()
        if medial:
            assert not b.moves[0, ids[:36]].any()
            assert np.linalg.norm(b.moves[0, ids[36:]], axis=1).max() < 0.00025
        else:
            assert not b.moves[0, ids].any()
        delta = b.moves[key] - a.moves[key]
        live = ids[np.linalg.norm(a.moves[key, ids], axis=-1) > 0.001]
        np.testing.assert_array_equal(np.flatnonzero(delta.any(1)), np.sort(live))
        assert len(live) == moving
        direction = -1 if temporal or relay else 1
        assert (
            not b.moves[3 - key, ids].any()
            and (direction * b.moves[key, live, 2] > 0).all()
        )
        shift = b.points[ids] - a.points[ids]
        motion = delta[ids]
        controls.append(np.stack((shift, motion)) * [-side, 1, 1])
        peaks = [
            float(np.linalg.norm(x, axis=-1).max())
            for x in (shift, motion, shift + motion)
        ]
        assert max(peaks) < 0.85 and peaks[1] < 0.32
        if temporal:
            assert max(peaks) < 0.60 and peaks[1] < 0.20
        if lateral or nasal:
            assert max(peaks) < 0.25 and peaks[1] < 0.15
            junction_ids = current["lid_junction"]["panels"][key - 1]["active"]
            grid = ids.reshape(-1, 3)
            if nasal:
                np.testing.assert_array_equal(ids, junction_ids[27:])
                old = current["medial_fan"]["panels"][key - 1]["active"]
                np.testing.assert_array_equal(ids, old[:36])
                assert (np.diff(b.moves[key, grid, 2], axis=1) <= 0).all()
            else:
                np.testing.assert_array_equal(ids, junction_ids[:27])
                assert (np.diff(b.moves[key, grid, 2], axis=1) < 0).all()
            locked = np.delete(np.asarray(row["posts"]), [2, 3, 4], axis=1)
            np.testing.assert_array_equal(a.points[locked], b.points[locked])
            np.testing.assert_array_equal(a.moves[:, locked], b.moves[:, locked])
        if relay:
            assert max(peaks) < 0.25 and peaks[1] < 0.15
            assert not b.moves[key, np.setdiff1d(ids, live)].any()
            np.testing.assert_array_equal(
                a.moves[:, np.asarray(row["posts"])[:, [0, -1]]],
                b.moves[:, np.asarray(row["posts"])[:, [0, -1]]],
            )
        if medial:
            lower = current["lid_junction"]["panels"][key - 1]
            np.testing.assert_array_equal(ids[:36], lower["active"][27:])
            assert max(peaks) < 0.25 and peaks[1] < 0.15
            assert not b.moves[key, ids[36:]].any()
        if junction:
            assert max(peaks) < 0.25 and peaks[1] < 0.15
            original = current["orbit_finish"]["panels"][key - 1]
            arch = current["temple_arch"][key - 1]
            assert original["side"] == arch["side"] == side
            np.testing.assert_array_equal(ids, original["active"])
            assert not np.isin(ids, arch["active"]).any()
        np.testing.assert_allclose(peaks[0], record["max_rest_mm"], rtol=0, atol=1e-8)
        np.testing.assert_allclose(motion, record["key_delta_mm"], rtol=0, atol=1e-8)
        local = b.cells[np.isin(b.cells, ids).any(1)]
        corners = corner_check(b.points, b.moves[key], local)
        assert corners["count"] == count and not corners["uncertified"]
        result.append(
            dict(row, max_mm=peaks, blink_controls=len(live), corners=corners["count"])
        )

    np.testing.assert_allclose(*controls, rtol=0, atol=0.00026)
    free = np.concatenate([r["active"] for r in result])
    perimeter = np.setdiff1d(a.faces[np.isin(a.faces, free).any(1)], free)
    rim = plan["rim"]
    anchors = {i for r in result for i in r.get("anchors", [])}
    assert rim["fans"] == len(perimeter) == boundary
    assert a.hard.intersection(perimeter) == anchors
    assert 0 < rim["adjusted"] <= len(perimeter)
    prior, calibrated = rim["peak_chord"]
    assert 0 <= calibrated < min(prior, 0.00027)
    np.testing.assert_array_equal(
        np.flatnonzero((a.points != b.points).any(1)), np.sort(free)
    )
    fixed = ~np.isin(a.faces, free)
    np.testing.assert_array_equal(a.keys[fixed], b.keys[fixed])
    change = a.light - b.light
    # Changing a vertex changes the local frame used by Blender on the
    # adjacent fan. Beyond that first ring there is no such justification.
    degrees, depth, angles = normal_decay(
        b, free, b.faces, change, {0: 8, 1: 5, 2: 1e-9}
    )
    locked = (
        np.isin(a.faces, list(a.hard - anchors)) | (a.tags != 1)[:, None] | (depth >= 2)
    )
    assert not change[locked].any()
    base = np.linalg.norm(change[:, :, :3], axis=-1)
    assert base.max() < 0.04 and base[fixed].max() < 0.0006
    changed_frame = np.isin(a.faces, list(anchors))
    if temporal:
        assert len(anchors) == 6 and (depth[changed_frame] == 1).all()
        assert base[changed_frame].max() < 0.00027
        assert degrees[changed_frame].max() < 0.1
    return {
        "parent_sha256": a.sha256,
        "rim": rim,
        "panels": result,
        "marked_edges": len(a.flags),
        "fixed_corners": int(fixed.sum()),
        "unchanged_normal_corners": int(locked.sum()),
        "normal_degrees_by_min_ring": angles,
        "max_normal_chord": float(base.max()),
        "fixed_normal_chord": float(base[fixed].max()),
        **(
            {"temple_anchor_deg": float(degrees[changed_frame].max())}
            if temporal
            else {}
        ),
    }


def verify_orbital_records(crown, receipt, prior, moves):
    """Reconcile the sparse GLB's live blink masks with every retained chart."""
    for stage, count, expected in (
        ("orbit_finish", 63, 48),
        ("temporal_arc", 28, 11),
        ("lid_junction", 63, 48),
        ("medial_fan", 44, 21),
        ("upper_relay", 33, 21),
        ("lateral_blink", 27, 27),
        ("nasal_blink", 36, 21),
    ):
        assert (stage in crown) == (stage in receipt)
        if stage not in crown:
            continue
        assert "lower_arc" in receipt and "lid_sweep" in receipt
        if stage == "temporal_arc":
            assert "orbit_finish" in receipt
        if stage == "lid_junction":
            assert "temple_arch" in receipt
            for lower, updated in zip(
                crown["orbit_finish"]["panels"], crown[stage]["panels"], strict=True
            ):
                assert lower["active"] == updated["active"]
        panels = receipt[stage]["panels"]
        assert [r["side"] for r in panels] == [-1, 1]
        for key, (plan, row) in enumerate(
            zip(crown[stage]["panels"], panels, strict=True), 1
        ):
            ids = plan["active"]
            assert plan["side"] == row["side"]
            # The junction runs after the sole retirement. Only the two
            # earlier orbital receipts use the pre-retirement numbering.
            recorded = prior[ids] if stage in ("orbit_finish", "temporal_arc") else ids
            np.testing.assert_array_equal(recorded, row["active"])
            if stage == "lateral_blink":
                assert "malar_crossing" in receipt
                assert ids == crown["lid_junction"]["panels"][key - 1]["active"][:27]
                assert not set(ids).intersection(crown["hard"])
                grid = np.asarray(ids).reshape(9, 3)
                np.testing.assert_array_equal(grid, np.asarray(row["posts"])[:, 2:5])
                assert (moves[key, grid, 2] > 0).all()
                assert (np.diff(moves[key, grid, 2], axis=1) < 0).all()
            if stage == "nasal_blink":
                assert "lateral_blink" in receipt
                assert ids == crown["medial_fan"]["panels"][key - 1]["active"][:36]
                assert not set(ids).intersection(crown["hard"])
                grid = np.asarray(ids).reshape(12, 3)
                np.testing.assert_array_equal(grid, np.asarray(row["posts"])[:, 2:5])
                width = np.repeat([3, 2, 1], [3, 3, 6])
                live = np.arange(3) < width[:, None]
                np.testing.assert_array_equal(
                    np.linalg.norm(moves[key, grid], axis=2) > 0.001, live
                )
                assert (moves[key, grid[live], 2] > 0).all()
                assert (np.diff(moves[key, grid, 2], axis=1) <= 0).all()
            if stage == "upper_relay":
                assert "wing_turn" in receipt and "medial_fan" in receipt
                assert not set(ids).intersection(crown["hard"])
                grid = np.asarray(ids).reshape(11, 3)
                np.testing.assert_array_equal(grid.T, np.asarray(row["rows"])[:, 3:14])
                width = np.repeat([0, 1, 2, 3], [2, 2, 2, 5])
                live = np.arange(3) < width[:, None]
                assert (moves[key, grid[live], 2] < 0).all()
                assert not moves[key, grid[~live]].any()
            assert len(ids) == len(set(ids)) == count and not moves[3 - key, ids].any()
            if stage == "medial_fan":
                assert "brow_flow" in receipt and "lid_junction" in receipt
                assert (
                    ids[:36] == crown["lid_junction"]["panels"][key - 1]["active"][27:]
                )
                assert ids[36:] == row["extension"] and not moves[key, ids[36:]].any()
                assert np.linalg.norm(moves[0, ids[36:]], axis=1).max() < 0.00025
                assert not moves[0, ids[:36]].any()
            else:
                assert not moves[0, ids].any()
            assert (
                np.count_nonzero(np.linalg.norm(moves[key, ids], axis=1) > 0.001)
                == row["blink_controls"]
                == expected
            )
