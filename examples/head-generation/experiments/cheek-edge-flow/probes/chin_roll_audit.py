"""Find the chin columns from the dense sleeve and audit their exported endpoints."""

import numpy as np
from envelope_audit import check_speech_edit
from physical_turn import follow


def roll_layout(crown, paths, rails, k):
    """Start on the original front, not the new rest handles or their positions."""
    side = 2 * k - 1
    jaw, fan, panel = (crown[key][k] for key in ("jaw_polish", "chin_fan", "chin_roll"))
    assert jaw["side"] == fan["side"] == panel["side"] == side
    assert rails.shape == (3, 11) and rails.min() >= 0
    assert set(rails[:, -1]) <= set(crown["hard"])
    cols = follow(paths, rails[:, -2:-6:-1].T, 0, 3)
    assert cols.shape == (4, 6) and len(set(cols.flat)) == 24
    follow(paths, cols.T, 0, 0)
    np.testing.assert_array_equal(cols[:, 0], fan["rim"][2:6])
    np.testing.assert_array_equal(cols[:, 2:].T, jaw["grid"])
    active = np.r_[cols[:3, 1], cols[:, 2:].T.ravel(), cols[0, 0]]
    np.testing.assert_array_equal(panel["active"], active)
    blocked = set(crown["hard"]).union(*(r["active"] for r in crown["chin_shoulder"]))
    assert blocked.isdisjoint(active) and 0 < panel["max_mm"] < 0.24
    return cols, active


def verify_roll_record(crown, receipt, paths, rows, points, moves):
    assert ("chin_roll" in crown) == ("chin_roll" in receipt)
    if "chin_roll" not in crown:
        return
    proof = receipt["chin_roll"]
    assert "malar_weave" in receipt and "malar_weave" in crown
    assert proof["parent_sha256"] not in (
        receipt["sha256"][1],
        receipt["malar_weave"]["parent_sha256"],
    )
    assert len(crown["chin_roll"]) == len(rows) == 2
    controls = []
    for k, rails in enumerate(rows):
        _, ids = roll_layout(crown, paths, rails, k)
        assert (points[ids, 0] * (2 * k - 1) > 0).all()
        assert not moves[1:, ids].any()
        controls.extend(ids)
    assert len(set(controls)) == 40
    np.testing.assert_array_equal(np.sort(controls), proof["moved"])
    assert proof["triangles"] == 124 and proof["projected_corners"] == 244
    np.testing.assert_allclose(
        proof["max_mm"],
        max(row["max_mm"] for row in crown["chin_roll"]),
        rtol=0,
        atol=1e-8,
    )


def check_roll(a, b, index):
    crown = b.source["surface_crown"]
    assert "malar_weave" in a.source["surface_crown"]
    sleeves = a.source["surface_bands"]["sleeves"]
    assert len(sleeves) == len(crown["chin_roll"]) == 2
    controls = []
    for k, sleeve in enumerate(sleeves):
        assert sleeve["side"] == 2 * k - 1
        cols, ids = roll_layout(crown, a.paths, index[sleeve["rails"]], k)
        pins = np.r_[cols[1:, 0], cols[-1, 1]]
        np.testing.assert_array_equal(a.points[pins], b.points[pins])
        peak = np.linalg.norm(b.points[ids] - a.points[ids], axis=1).max()
        np.testing.assert_allclose(
            peak, crown["chin_roll"][k]["max_mm"], rtol=0, atol=1e-8
        )
        assert (b.points[ids, 0] * sleeve["side"] > 0).all()
        tags = b.tags[np.isin(b.faces, ids).any(1)]
        np.testing.assert_array_equal(np.sort(tags), np.repeat([1, 2], 31))
        controls.append(ids)
    proof = check_speech_edit(a, b, "chin_roll", controls, 124)
    assert proof["projected_corners"] == 244
    mask = np.isin(b.faces, controls).any(1)
    for start in (3, 5, 7):
        uv = [d.keys[mask, :, start : start + 2].astype(float) for d in (a, b)]
        det = [np.linalg.det(w[:, 1:] - w[:, :1]) for w in uv]
        np.testing.assert_array_equal(*map(np.sign, det))
        if start == 5:
            assert (det[0] != 0).all()
            ratio = det[1] / det[0]
            assert ratio.min() > 0.8
            proof["projected_area_ratio"] = [float(ratio.min()), float(ratio.max())]
    return proof
