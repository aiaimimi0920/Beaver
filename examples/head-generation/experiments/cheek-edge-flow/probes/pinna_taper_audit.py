"""Compare the actual lower half of a capped pinna with its direct predecessor."""

import numpy as np
from field_intersections import SAMPLES
from pinna_audit import aligned_guide, extent, guide_sectors
from pinna_caps_audit import localized_change
from pinna_seat_audit import peak_turn, registered_weld
from pinna_sections import measure_sections, sections

from surface_bands import surface_network

YAWS = (0, 30, 45, 75, 90)
HEIGHTS = np.linspace(0.05, 0.45, 161)
DEPTH_HEIGHTS = np.linspace(0.10, 0.425, 45)
DEPTH_OFFSETS = np.linspace(0.008, 0.238, 41)


def taper_paths(panel):
    """Continue through the common edge, excluding the three-way pole."""
    rim, core = (np.asarray(panel[name]) for name in ("rim", "core"))
    vertical = np.vstack((rim[3:0:-1, 1:5], core[:8, 1:5])).T
    # Include the first three rim courses. Stopping at the bowl would
    # allow the old kink to simply move out one cell.
    across = np.column_stack((core[1:6], rim[1:4, 6:11].T))
    flow = set(surface_network(np.asarray(panel["cells"]))[0])
    for row in (*vertical, *across):
        for a, b, c in zip(row, row[1:], row[2:]):
            if (min(a, c), b, max(a, c)) not in flow:
                raise ValueError("Broken lower pinna course")
    return vertical, across


def course_turns(poses, vertical, across):
    rails, rows = poses[:, vertical], poses[:, across]
    if not (np.diff(rails[..., 2], axis=2) > 0).all():
        raise ValueError("Non-rising lower pinna rail")
    if not (np.diff(rows[..., 1], axis=2) > 0).all():
        raise ValueError("Reversing profile row")
    return {
        "rail_3d_deg": peak_turn(rails),
        "rail_interior_3d_deg": peak_turn(rails[:, :, 1:]),
        "rail_profile_deg": peak_turn(rails[..., 1:]),
        "row_profile_deg": peak_turn(rows[..., 1:]),
    }


def depth_error(guide, before, after):
    """Count only rays hitting all three front sheets in the shared frame."""
    valid = np.isfinite(guide) & np.isfinite(before) & np.isfinite(after)
    total = int(np.isfinite(guide).sum())
    if not total or valid.sum() < 0.98 * total:
        raise ValueError("Insufficient common lower pinna coverage")
    result = {"guide_hits": total, "common_hits": int(valid.sum())}
    for key, depth in (("old", before), ("new", after)):
        signed = depth[valid] - guide[valid]
        result[key] = {
            "surface_mae_mm": float(np.mean(abs(signed))),
            "outset_p95_mm": float(np.quantile(np.maximum(signed, 0), 0.95)),
            "outset_peak_mm": float(signed.max(initial=0)),
        }
    return result


def outline_error(profile, target, levels):
    """Detect a new shoulder even where the average outline error drops."""
    error = abs(profile - target)
    # Equal-height chords (1.5% of the guide ear, about a millimetre).
    # A positive turn means the outward slope increases before the ear
    # reaches the straight side run. Include every phase, not just vertices.
    k = 6
    dz = levels[k:] - levels[:-k]
    slope = np.arctan2(profile[k:, -1] - profile[:-k, -1], dz)
    bends = np.degrees(slope[k:] - slope[:-k])
    return {
        "mae_by_yaw_mm": error.mean(0).tolist(),
        "mean_mm": float(error.mean()),
        "profile_peak_mm": float(error[:, -1].max()),
        "profile_turn_deg": float(abs(bends).max()),
        "profile_reverse_deg": float(bends.max(initial=0)),
    }


def profile_comparison(a, b, panel, guide, triangles):
    side = panel["side"]
    reference = triangles[guide_sectors(guide, triangles, side)]
    z = guide[reference, 2]
    base, height = z.min(), np.ptp(z)
    levels = base + HEIGHTS * height
    target = extent(guide, reference, side, levels, YAWS)
    heights = base + DEPTH_HEIGHTS * height
    y0 = a.points[panel["root"][0], 1]
    offsets = np.broadcast_to(
        y0 + height * DEPTH_OFFSETS, (len(heights), len(DEPTH_OFFSETS))
    )

    def near(points, faces):
        return sections(points, faces, side, heights, offsets, profile=True)[0]

    # The neutral guide has the opposite winding. No alignment by ear tips.
    rays = [near(guide, reference[:, ::-1])]
    tracks = taper_paths(panel)
    result = {"side": side}
    for name, d in (("old", a), ("new", b)):
        ear = d.faces[panel["slots"]]
        poses = d.points + np.tensordot(SAMPLES, d.moves, axes=1)
        shape = extent(d.points, ear, side, levels, YAWS)
        result[name] = {
            **course_turns(poses, *tracks),
            **outline_error(shape, target, levels),
        }
        rays.append(near(d.points, ear))
    result["depth"] = depth_error(*rays)
    return result


def taper_support(a, b):
    """Prove the previous weld, upper shell and every non-ear position are fixed."""
    old, new = (d.source["surface_crown"]["pinna"] for d in (a, b))
    assert "caps" in old and "taper" not in old
    for key in (
        "source_vertices",
        "free",
        "seat",
        "vault",
        "skin_partitions",
        "panels",
        "caps",
    ):
        assert old[key] == new[key], key
    allowed = []
    for panel, taper in zip(new["panels"], new["taper"], strict=True):
        assert taper["side"] == panel["side"]
        rim, core, rear = (np.asarray(panel[k]) for k in ("rim", "core", "rear"))
        sites = np.r_[rim[:5, 1:11].ravel(), core[1:6, 1:5].ravel(), rear[0, 4:6]]
        np.testing.assert_array_equal(np.sort(taper["support"]), np.sort(sites))
        assert not np.isin(sites, panel["root"]).any()
        assert np.isin(sites, new["free"]).all()
        before, after = (registered_weld(d, panel) for d in (a, b))
        np.testing.assert_array_equal(before, after)
        # Use the old height frame. Moving the tip must not redefine "lower".
        full = a.points[a.faces[panel["slots"]], 2]
        limit = full.min() + 0.45 * np.ptp(full)
        for d in (a, b):
            assert d.points[sites, 2].max() < limit
        allowed.extend(sites)
    return localized_change(a, b, allowed)


def verify_taper(a, b, vertices, triangles):
    changed = taper_support(a, b)
    guide = aligned_guide(a.points, vertices)
    rows = []
    for panel in b.source["surface_crown"]["pinna"]["panels"]:
        row = profile_comparison(a, b, panel, guide, triangles)
        before, after = row["old"], row["new"]
        for key, limit in (
            ("rail_3d_deg", 48),
            ("rail_interior_3d_deg", 21),
            ("row_profile_deg", 17),
            ("profile_peak_mm", 0.65),
            ("mean_mm", 0.18),
        ):
            assert after[key] < min(limit, before[key]), (row["side"], key, row)
        assert after["rail_profile_deg"] < 43
        assert after["profile_reverse_deg"] < 2
        assert after["profile_turn_deg"] < 16
        for i in (0, -1):
            assert after["mae_by_yaw_mm"][i] < before["mae_by_yaw_mm"][i]
        depth = row["depth"]
        for key in ("surface_mae_mm", "outset_p95_mm", "outset_peak_mm"):
            assert depth["new"][key] < depth["old"][key], (row["side"], key, depth)
        assert depth["new"]["outset_p95_mm"] < 0.7
        rows.append(row)
    samples = measure_sections(a, b, vertices, triangles)
    for row in samples["sides"]:
        regions = row["regions"]
        for key in ("front", "thickness"):
            for name in ("lobe", "bowl", "all"):
                metric = regions[name][key]
                assert metric["new_mae_mm"] < metric["old_mae_mm"], (name, key, metric)
    return {
        "sha256": [a.sha256, b.sha256],
        "ribbon_review": {
            "focus": "pinna",
            "support": changed.tolist(),
            "unchanged_vertices": len(a.points) - len(changed),
            "unchanged_motion_vertices": len(a.points),
            "max_shift_mm": float(np.linalg.norm(b.points - a.points, axis=1).max()),
        },
        "poses": len(SAMPLES),
        "yaws_deg": YAWS,
        "height_fractions": HEIGHTS.tolist(),
        "profile_ray_grid": [len(DEPTH_HEIGHTS), len(DEPTH_OFFSETS)],
        "sides": rows,
        "sections": samples,
    }
