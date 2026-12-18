"""Direct seated-lobe to cap comparison, on the actual exported vertex streams."""

import numpy as np
from field_intersections import SAMPLES
from pinna_audit import (
    aligned_guide,
    ear_projection,
    end_profile,
    evaluate_guide,
    extent,
    guide_sectors,
    hinge_angles,
    hinge_pairs,
)
from pinna_lobe_audit import ANGLES, CHORDS, contour, turns
from pinna_seat_audit import peak_turn
from pinna_sections import measure_sections

ARCH_YAWS = (45, 70, 90, 105)
CREST_TILTS = ((88, -12), (92, -18), (96, 12), (100, 12))
LOBE_TILTS = ((38, 15), (42, 18), (44, 18), (48, 12), (52, 18))
LOBE_HEIGHTS = np.linspace(0.025, 0.20, 71)
LOBE_YAWS = tuple(range(0, 91, 5))


def cap_support(a, b, taper):
    old, new = (d.source["surface_crown"]["pinna"] for d in (a, b))
    assert old["vault"] and "caps" not in old
    for key in ("free", "seat", "skin_partitions", "panels"):
        assert old[key] == new[key], key
    allowed = []
    for panel, cap in zip(new["panels"], new["caps"], strict=True):
        rim, root = (np.asarray(panel[k]) for k in ("rim", "root"))
        upper = rim[:, -1:-6:-1].ravel()
        rear = np.asarray(panel["rear"])
        lower = np.r_[rim[:5, :5].ravel()[1:], rear[:3, 0], rim[1:5, 5], rear[:2, 1]]
        weld = root[np.r_[0:3, 14:18]]
        assert cap["side"] == panel["side"]
        np.testing.assert_array_equal(cap["upper"], upper)
        np.testing.assert_array_equal(cap["lower"], lower)
        np.testing.assert_array_equal(cap["weld"], weld)
        np.testing.assert_array_equal(
            np.intersect1d(root, np.r_[upper, lower]), np.sort(weld)
        )
        allowed.extend(np.r_[upper, lower])
    assert len(np.unique(allowed)) == 126
    # A later lower-bowl pass shares several stations with the caps. Only
    # admit the independently verified, direct predecessor difference.
    assert ("taper" in new) == (taper is not None)
    if taper is not None:
        assert taper["sha256"][1] == b.sha256
        allowed = np.union1d(allowed, taper["ribbon_review"]["support"])
    return localized_change(a, b, allowed)


def localized_change(a, b, allowed):
    """Prove the two exports differ only within the named control patch."""
    assert a.flags == b.flags and a.hard == b.hard and a.oral == b.oral
    for key in ("faces", "cells", "moves", "tags"):
        np.testing.assert_array_equal(getattr(a, key), getattr(b, key))
    changed = np.flatnonzero((a.points != b.points).any(1))
    np.testing.assert_array_equal(changed, sorted(allowed))
    # UVMap, DetailUV and all ancillary attributes survive even at moving
    # corners. UV2 is the only projection that must move with the geometry.
    fixed = ~np.isin(a.faces, changed)
    np.testing.assert_array_equal(a.keys[fixed], b.keys[fixed])
    for channel in (slice(3, 5), slice(7, None)):
        np.testing.assert_array_equal(a.keys[..., channel], b.keys[..., channel])
    ring = np.unique(a.faces[~fixed.all(1)])
    panels = b.source["surface_crown"]["pinna"]["panels"]
    welds = np.array([p["root"] for p in panels])
    outside = ~np.isin(a.faces, np.union1d(ring, welds))
    np.testing.assert_array_equal(a.light[outside], b.light[outside])
    return changed


def arch(points, faces, side, origin):
    """Slice from a single reference origin, never from each ear's moving tip."""
    x, y, z = (points - origin).T
    heights = []
    for angle in np.radians(ARCH_YAWS):
        u = side * x * np.cos(angle) + y * np.sin(angle)
        profile = np.column_stack((z, np.zeros_like(u), u))
        heights.append(
            extent(profile, faces, 1, np.arange(0.5, 10.01, 0.25), [0])[:, 0]
        )
    return np.stack(heights)


def lobe_span(points, faces, side, levels, target):
    """Compare the real envelope at fixed reference heights, including the underside."""
    heights = points[faces, 2]
    strip = faces[(heights.min(1) <= levels[-1]) & (heights.max(1) >= levels[0])]
    width = extent(points, strip, side, levels, LOBE_YAWS)
    error = width - target
    front = error[:, 0]
    return {
        # Negative means that the lobe tucks in. Keep the 5% section from
        # the whole-ear probe separate: a mean can hide a single pinched row.
        "front_5pct_signed_mm": float(np.interp(0.05, LOBE_HEIGHTS, front)),
        "front_mae_mm": float(abs(front).mean()),
        "by_yaw_mae_mm": abs(error).mean(0).tolist(),
        "mean_mm": float(abs(error).mean()),
    }


def return_area(points, faces, grid, side):
    """Profile-facing projected area, not a count of potentially occluded pixels."""
    tri = faces[np.isin(faces, grid).all(1)]
    assert len(tri) == 2 * (grid.shape[0] - 1) * (grid.shape[1] - 1)
    a, b, c = np.moveaxis(points[tri], 1, 0)
    area = np.cross(b - a, c - a) / 2
    weighted = area.sum(0)
    return float(np.maximum(side * area[:, 0], 0).sum()), float(
        weighted[2] / np.linalg.norm(weighted)
    )


def entry_angle(segment, reference):
    """3D direction of the first shared edge, independent of edge length."""
    a, b = (s[1] - s[0] for s in (segment, reference))
    if not (a[2] > 0 and b[2] > 0):
        raise ValueError("Non-rising lower ear insertion")
    return float(np.degrees(np.arctan2(np.linalg.norm(np.cross(a, b)), a @ b)))


def pad_turns(curves, side):
    """Peak over the front courses, not the silhouette of the rolled border."""
    u, v = ear_projection(curves, side, 48, -9)
    if not ((np.diff(curves[..., 1]) > 0).all() and (np.diff(u) > 0).all()):
        raise ValueError("Non-advancing lobe course in the review camera")
    return peak_turn(curves[..., 1:]), peak_turn(np.stack((u, v), axis=-1))


def pad_gradient(poses, faces, patch):
    """Spatial rate of change of the clay normal field in profile, per mm."""
    # The viewer shares area-weighted normals across the cheek weld. Include
    # every incident face there, but take derivatives only on the front pad.
    ids, local = np.unique(patch, return_inverse=True)
    nearby = faces[np.isin(faces, ids).any(1)]
    incident = (ids[:, None, None] == nearby).any(-1).astype(float)
    a, b, c = np.moveaxis(poses[:, nearby], 2, 0)
    fans = incident @ np.cross(b - a, c - a)
    length = np.linalg.norm(fans, axis=-1, keepdims=True)
    if not (length > 0).all():
        raise ValueError("Cancelling lobe fan")
    normals = (fans / length)[:, local.reshape(patch.shape)]
    profile = poses[:, patch, 1:]
    edges = profile[:, :, 1:] - profile[:, :, :1]
    delta = normals[:, :, 1:] - normals[:, :, :1]
    slope = np.linalg.solve(edges, delta)
    return np.linalg.norm(slope, axis=(-2, -1)).max(1)


def pad_reveal(poses, faces, rail, side=1, view=(90, 0)):
    """Projected clearance above the ear silhouette, not the length of a spoke."""
    ids, local = np.unique(faces, return_inverse=True)
    triangles = local.reshape(-1, 3)
    track = np.searchsorted(ids, rail)
    heights = []
    for p in poses:
        # A steep tilt can switch the silhouette to a neighbouring diagonal.
        u, v = ear_projection(p[ids] - p[rail[0]], side, *view)
        plane = np.column_stack((-v, np.zeros_like(u), u))
        lower = extent(plane, triangles, 1, u[track], [0])[:, 0]
        heights.append(v[track] + lower)
    return np.min(heights, axis=0)


def pad_exit(curves, side):
    """Include the first fixed turn, so a kink cannot just move up one station."""
    u, v = ear_projection(curves, side, 48, -9)
    if not (np.diff(u, axis=-1) > 0).all():
        raise ValueError("Reversing lobe handoff")
    projected = np.stack((u, v), axis=-1)
    return {
        key: [peak_turn(row) for row in np.moveaxis(points, 1, 0)]
        for key, points in (("spatial_deg", curves), ("oblique_deg", projected))
    }


def underside_folds(poses, faces, strip):
    """Measure each quad's actual export diagonal, even across a UV split."""
    pairs = []
    for i in range(strip.shape[1] - 1):
        cell = strip[:, i : i + 2]
        pair = faces[np.isin(faces, cell).all(1)]
        if len(pair) != 2 or np.unique(pair).size != 4:
            raise ValueError("Missing underside triangle pair")
        pairs.append(pair)
    return hinge_angles(poses, np.array(pairs))


def return_neighborhood(poses, faces, strip):
    """Include the next triangle beyond every side of the rolling strip."""
    # A locally flatter diagonal can merely export its crease across a cell
    # edge. Check the incident ear triangles and their outside neighbours.
    incident = np.isin(faces, strip).any(1)
    pairs = hinge_pairs(faces, incident)
    return hinge_angles(poses, faces[pairs]).max(axis=-1)


def tilted_dips(poses, faces, rail, side, sign, views):
    """Keep the peak across poses when a diagonal takes over the silhouette."""
    ids, local = np.unique(faces, return_inverse=True)
    triangles = local.reshape(-1, 3)
    track = np.searchsorted(ids, rail)
    samples = poses[:, ids]
    return [
        max(end_profile(p, triangles, track, side, sign, *view)[1] for p in samples)
        for view in views
    ]


def sample(d, panel, joint, reference_arch, pivot, reference_edge):
    side = panel["side"]
    rim = np.asarray(panel["rim"])
    ear = d.faces[panel["slots"]]
    skin = d.faces[d.tags == 1]
    cheek = skin[(side * d.points[skin, 0] > 45).all(1)]
    edge = contour(d.points, np.vstack((cheek, ear)), pivot, side)
    angles = turns(edge)
    profile = arch(d.points, ear, side, joint[-1])
    tip = d.points[panel["root"][-1]]
    upper, _ = return_area(d.points, ear, rim[3:5, -3:], side)
    lower, _ = return_area(d.points, ear, rim[3:5, :4], side)
    _, down = return_area(d.points, ear, rim[2:4, :4], side)
    # Keep the original six-station pad measurement. Inspect the handoff
    # separately on the four regular courses (row zero ends at a pole).
    poses = d.points + np.tensordot(SAMPLES, d.moves, axes=1)
    lateral, oblique = pad_turns(poses[:, rim[:3, :6]], side)
    pad = ear[np.isin(ear, rim[:4, :4]).all(1)]
    assert len(pad) == 18
    gradient = pad_gradient(poses, d.faces, pad)
    folds = underside_folds(poses, ear, rim[3:5, :5])
    neighbors = return_neighborhood(poses, ear, rim[3:5, :6])
    reverse = underside_folds(poses, ear, np.asarray(panel["rear"])[:2])
    return {
        "rise_mm": float(d.points[ear, 2].max() - tip[2]),
        "lower_entry_error_deg": entry_angle(d.points[panel["root"][:2]], joint),
        "arch_mae_mm": abs(profile - reference_arch).mean(1).tolist(),
        "upper_return_profile_mm2": upper,
        "lower_return_profile_mm2": lower,
        "lobe_downward_cosine": -down,
        "pad_profile_peak_deg": lateral,
        "pad_oblique_peak_deg": oblique,
        "pad_normal_gradient_per_mm": float(gradient.max()),
        "return_reveal_mm": pad_reveal(poses, ear, rim[3, 1:5]).tolist(),
        "oblique_reveal_mm": pad_reveal(
            poses, ear, rim[3, 1:5], side, (48, -9)
        ).tolist(),
        "pad_exit": pad_exit(poses[:, rim[1:5, 2:8]], side),
        "return_profile_peak_deg": peak_turn(poses[:, rim[3, :6], 1:]),
        "underside_diagonal_peaks_deg": folds.max(0).tolist(),
        "return_neighborhood_peak_deg": float(neighbors.max()),
        "rear_first_row_diagonals_deg": reverse.max(0).tolist(),
        "crest_dips_mm": tilted_dips(
            poses, ear, rim[3, -1:-6:-1], side, 1, CREST_TILTS
        ),
        "lobe_dips_mm": tilted_dips(poses, ear, rim[3, :5], side, -1, LOBE_TILTS),
        "visible_135_deg": angles[:, ANGLES.index(135)].tolist(),
        "visible_peak_deg": angles.max(1).tolist(),
        "visible_mae_mm": abs(edge - reference_edge).mean(0).tolist(),
    }


def verify_caps(a, b, vertices, triangles, *, taper=None):
    changed = cap_support(a, b, taper)
    guide = aligned_guide(a.points, vertices)
    xyz, ids = np.unique(guide, axis=0, return_inverse=True)
    welded = ids.reshape(-1)[triangles]
    sides = []
    for panel in b.source["surface_crown"]["pinna"]["panels"]:
        side = panel["side"]
        mask = guide_sectors(guide, triangles, side)
        ear = triangles[mask]
        shared = np.intersect1d(welded[mask], welded[~mask])
        # A split corner occurs more than once in the GLB. Use distinct
        # welded endpoints and verify the lower pair really forms an edge.
        joint_ids = shared[np.argsort(xyz[shared, 2])]
        for faces in (welded[mask], welded[~mask]):
            assert (np.isin(faces, joint_ids[:2]).sum(1) == 2).sum() == 1
        joint = xyz[joint_ids]
        tip = joint[-1]
        rise = float(guide[ear, 2].max() - tip[2])
        target = arch(guide, ear, side, tip)
        region = triangles[(side * guide[triangles, 0] > 45).all(1)]
        pivot = a.points[panel["root"][0]]
        edge = contour(guide, region, pivot, side)
        old, new = [sample(d, panel, joint, target, pivot, edge) for d in (a, b)]
        height = guide[ear, 2]
        levels = height.min() + LOBE_HEIGHTS * np.ptp(height)
        widths = extent(guide, ear, side, levels, LOBE_YAWS)
        for model, report in ((a, old), (b, new)):
            report["span"] = lobe_span(
                model.points, model.faces[panel["slots"]], side, levels, widths
            )
        for key in ("front_mae_mm", "mean_mm"):
            assert new["span"][key] < old["span"][key], (side, key, new["span"])
        key = "front_5pct_signed_mm"
        assert abs(new["span"][key]) < min(1.25, abs(old["span"][key])), (
            side,
            key,
            new["span"],
        )
        assert abs(new["rise_mm"] - rise) < min(0.3, abs(old["rise_mm"] - rise))
        assert new["lower_entry_error_deg"] < min(3, old["lower_entry_error_deg"])
        assert new["pad_profile_peak_deg"] < min(20, old["pad_profile_peak_deg"])
        assert new["pad_oblique_peak_deg"] < min(12, old["pad_oblique_peak_deg"])
        key = "pad_normal_gradient_per_mm"
        assert new[key] < min(0.62, old[key]), (side, key, old[key], new[key])
        # A lower fan gradient alone can hide a rolled lip edge-on. Check
        # the height of each station above the actual silhouette as well.
        key = "return_reveal_mm"
        minimum = np.maximum(old[key], [0.22, 0.85, 1.35, 1.58])
        assert np.all(new[key] > minimum), (side, key, new[key], minimum)
        key = "oblique_reveal_mm"
        minimum = np.maximum(old[key], [0.10, 0.70, 1.18, 1.10])
        assert np.all(new[key] > minimum), (side, key, new[key], minimum)
        for key in ("spatial_deg", "oblique_deg"):
            before, after = (m["pad_exit"][key] for m in (old, new))
            assert max(after) < max(before), (side, key, before, after)
        key = "return_profile_peak_deg"
        assert new[key] < min(14, old[key]), (side, key, old[key], new[key])
        key = "underside_diagonal_peaks_deg"
        assert max(new[key]) < min(60, max(old[key])), (side, key, new[key])
        assert max(new[key][1:]) < 18, (side, key, new)
        key = "return_neighborhood_peak_deg"
        assert new[key] < min(61, old[key]), (side, key, new[key])
        key = "rear_first_row_diagonals_deg"
        assert max(new[key]) < 3, (side, key, new[key])
        for key in ("crest_dips_mm", "lobe_dips_mm"):
            assert max(new[key]) < 0.03, (side, key, new[key])
        for key in (
            "arch_mae_mm",
            "visible_135_deg",
            "visible_peak_deg",
            "visible_mae_mm",
        ):
            assert np.all(np.array(new[key]) < old[key]), (side, key, old, new)
        for key in (
            "upper_return_profile_mm2",
            "lower_return_profile_mm2",
            "lobe_downward_cosine",
        ):
            assert new[key] > old[key], (side, key, old, new)
        assert max(new["arch_mae_mm"]) < 0.4
        assert max(new["visible_135_deg"]) < 9
        sides.append({"side": side, "guide_rise_mm": rise, "old": old, "new": new})
    sections = measure_sections(a, b, vertices, triangles)
    for row in sections["sides"]:
        for area in ("lobe", "crest", "all"):
            part = row["regions"][area]
            for metric in ("front", "thickness"):
                assert part[metric]["new_mae_mm"] < part[metric]["old_mae_mm"], part
    # The upper roll can improve the front arch while protruding at 150°.
    # Keep each rear view better than the immediate predecessor as well.
    silhouette = evaluate_guide(a, b, vertices, triangles)
    for row in silhouette["sides"]:
        key = "rear_mean_by_yaw_mm"
        assert np.all(np.array(row["new"][key]) < row["old"][key]), (row["side"], key)
        for key in ("lobe_mean_mm", "maximum_mm"):
            assert row["new"][key] < row["old"][key], (row["side"], key)
    return {
        "sha256": [a.sha256, b.sha256],
        "ribbon_review": {
            "focus": "pinna",
            "support": changed.tolist(),
            "unchanged_vertices": len(a.points) - len(changed),
            "unchanged_motion_vertices": len(a.points),
            "max_shift_mm": float(np.linalg.norm(b.points - a.points, axis=1).max()),
        },
        "arch_yaws_deg": ARCH_YAWS,
        "crest_tilts_deg": CREST_TILTS,
        "lobe_tilts_deg": LOBE_TILTS,
        "lobe_height_fractions": LOBE_HEIGHTS.tolist(),
        "lobe_yaws_deg": LOBE_YAWS,
        "pad_poses": len(SAMPLES),
        "rear_yaws_deg": ANGLES,
        "height_chords_mm": CHORDS,
        "sides": sides,
        "sections": sections,
        "silhouette": silhouette,
    }
