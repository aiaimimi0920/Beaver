"""Direct vault-to-lobe checks on exported triangles, including cheek occlusion."""

import numpy as np
from field_intersections import SAMPLES
from pinna_audit import aligned_guide, evaluate_guide, extent
from pinna_seat_audit import peak_turn, rear_heel_turn
from pinna_sections import measure_sections, rear_sweep

ANGLES = [115, 123, 130, 135, 140, 150]
HEIGHTS = np.arange(-1, 15.001, 0.125)
CHORDS = (0.5, 1.0, 2.0)


def contour(points, triangles, origin, side):
    """Section the ipsilateral cheek and ear together, not the free border alone."""
    local = points - origin
    z = local[triangles, 2]
    use = (z.min(1) <= HEIGHTS[-1]) & (z.max(1) >= HEIGHTS[0])
    return extent(local, triangles[use], side, HEIGHTS, ANGLES)


def turns(x):
    # Use every sub-step of the height grid as a potential centre. Decimating
    # to just one phase of a long chord can entirely miss a short reversal.
    peaks = []
    for chord in CHORDS:
        step = round(chord / (HEIGHTS[1] - HEIGHTS[0]))
        angle = np.degrees(np.arctan2(x[step:] - x[:-step], chord))
        peaks.append(abs(angle[step:] - angle[:-step]).max(0))
    return np.array(peaks)


def lobe_metrics(d, panel, target):
    side, base = panel["side"], panel["root"][0]
    rim, rear = (np.asarray(panel[k]) for k in ("rim", "rear"))
    heel = np.r_[rim[3:, 0], rear[1:4, 0]]
    hem = d.points[heel] + np.tensordot(SAMPLES, d.moves[:, heel], axes=1)
    assert (np.diff(hem[..., 2], axis=1) > 0).all()
    ear = d.faces[panel["slots"]]
    skin = d.faces[d.tags == 1]
    cheek = skin[(d.points[skin, 0] * side > 45).all(1)]
    edge = contour(d.points, np.vstack([cheek, ear]), d.points[base], side)
    profile = turns(edge)
    view = ANGLES.index(135)
    start = (HEIGHTS >= 0) & (HEIGHTS <= 1)
    return {
        "free_3d_deg": peak_turn(hem),
        "free_135_deg": rear_heel_turn(hem, side),
        "visible_135_deg": profile[:, view].tolist(),
        "visible_peak_deg": profile.max(1).tolist(),
        "visible_mean_error_mm": abs(edge - target).mean(0).tolist(),
        "first_mm_outset_135_mm": float(edge[start, view].max()),
        "rear_projection": rear_sweep(d.points, ear, rear, side),
    }


def check_support(a, b, panels):
    assert a.flags == b.flags and a.hard == b.hard and a.oral == b.oral
    for key in ("faces", "cells", "moves", "tags"):
        np.testing.assert_array_equal(getattr(a, key), getattr(b, key))
    expected = []
    for p in panels:
        rim, rear = (np.asarray(p[k]) for k in ("rim", "rear"))
        pad = np.r_[
            rim[:4, 1:3].ravel(), rim[4, :5], rear[:3, 0], rear[:2, 1:4].ravel()
        ]
        assert not np.isin(pad, p["root"]).any()
        expected.extend(pad)
    changed = np.flatnonzero((a.points != b.points).any(1))
    np.testing.assert_array_equal(changed, sorted(expected))
    assert len(changed) == 44
    # The exported split corners can only change position or UV on a moved
    # vertex. Directions may also change at the weld and its neighbouring fan.
    fixed = ~np.isin(a.faces, changed)
    np.testing.assert_array_equal(a.keys[fixed], b.keys[fixed])
    ring = np.unique(a.faces[~fixed.all(1)])
    weld = np.array([p["root"] for p in panels])
    outside = ~np.isin(a.faces, np.union1d(ring, weld))
    np.testing.assert_array_equal(a.light[outside], b.light[outside])
    return changed


def verify_lobe(a, b, vertices, triangles):
    old, new = (d.source["surface_crown"]["pinna"] for d in (a, b))
    assert old["vault"] and new["vault"]
    for field in ("free", "seat", "skin_partitions", "panels"):
        assert old[field] == new[field], field
    changed = check_support(a, b, new["panels"])
    guide = aligned_guide(a.points, vertices)
    sides = []
    for p in new["panels"]:
        side = p["side"]
        region = triangles[(guide[triangles, 0] * side > 45).all(1)]
        target = contour(guide, region, a.points[p["root"][0]], side)
        prior, now = [lobe_metrics(d, p, target) for d in (a, b)]
        for name in (
            "free_3d_deg",
            "free_135_deg",
            "visible_135_deg",
            "visible_peak_deg",
        ):
            assert np.all(np.array(now[name]) < prior[name]), (side, name, now, prior)
        assert max(now["visible_135_deg"]) < 15 and now["free_135_deg"] < 15
        assert now["first_mm_outset_135_mm"] <= 1e-6 < prior["first_mm_outset_135_mm"]
        assert np.mean(now["visible_mean_error_mm"]) < np.mean(
            prior["visible_mean_error_mm"]
        )
        for key in ("peak_mm", "at_123_minus5_mm"):
            assert now["rear_projection"][key] <= prior["rear_projection"][key] + 0.001
        sides.append({"side": side, "old": prior, "new": now})
    sections = measure_sections(a, b, vertices, triangles)
    for row in sections["sides"]:
        for area in ("lobe", "all"):
            thickness = row["regions"][area]["thickness"]
            assert thickness["new_mae_mm"] < thickness["old_mae_mm"]
    return {
        "sha256": [a.sha256, b.sha256],
        "ribbon_review": {
            "focus": "pinna",
            "support": changed.tolist(),
            "unchanged_vertices": len(a.points) - len(changed),
            "unchanged_motion_vertices": len(a.points),
            "max_shift_mm": float(np.linalg.norm(b.points - a.points, axis=1).max()),
        },
        "sections": sections,
        "silhouette": evaluate_guide(a, b, vertices, triangles),
        "yaw_deg": ANGLES,
        "height_chords_mm": CHORDS,
        "sides": sides,
    }
