"""Measure the moving surface and lighting, without equating a recycled slot to a point."""

import numpy as np
from mouth_audit import check_uv, norm
from ribbon_glb import primitive
from surface_overlay import crossings, edges, track_bound
from swept_clearance import skin_clearance
from verify_lid_sweep import skin_pairs


def directions(data, mask):
    _, triangles, normals, poses, _ = primitive(
        data.folder / "semantic_face_export.glb"
    )
    values = np.stack(
        [normals, *(poses[k][1] for k in ("MouthOpen", "blink.L", "blink.R"))]
    )
    faces = data.faces[mask]
    vectors = np.zeros((4, len(data.points), 3))
    vectors[:, faces] = values[:, triangles[mask]]
    np.testing.assert_array_equal(vectors[:, faces], values[:, triangles[mask]])
    return vectors


def samples(xy, faces, values, queries):
    """Spatial interpolation in each original triangle, never a nearest-vertex lookup."""
    tri = xy[faces]
    uv = (queries - tri[:, :1]) @ np.linalg.inv(tri[:, 1:] - tri[:, :1])
    weights = np.concatenate([1 - uv.sum(2, keepdims=True), uv], axis=2)
    hit = weights.min(2).argmax(0)
    w = weights[hit, np.arange(len(queries))]
    assert w.min() > -1e-7
    return np.einsum("ij,ijk->ik", w, values[faces[hit]])


def lighting(points, faces, lines, normals, plane, ids):
    # Intersections of the two triangulations include corners inside a
    # triangle AND edge crossings. Compare the normal at the same screen point.
    xy = [p @ plane.T for p in points]
    a, b = [v[e] for v, e in zip(xy, lines, strict=True)]
    i, _, t, _ = crossings(a, b)
    cuts = a[i, 0] + t[:, None] * (a[i, 1] - a[i, 0])
    q = np.unique(np.vstack([xy[0][ids], xy[1][ids], cuts]), axis=0)
    left, right = [
        samples(v, f, n, q) for v, f, n in zip(xy, faces, normals, strict=True)
    ]
    assert np.minimum(norm(left), norm(right)).min() > 0.9
    chord = norm(left / norm(left)[:, None] - right / norm(right)[:, None])
    return np.degrees(2 * np.arcsin(chord / 2))


def compare_surface(a, b, panel):
    side, ids = panel["side"], panel["active"]
    key = 1 if side < 0 else 2
    masks = [np.isin(d.faces, ids).any(1) for d in (a, b)]
    tri = [d.faces[m] for d, m in zip((a, b), masks, strict=True)]
    assert [len(t) for t in tri] == [78, 78]
    (old, rim), (new, other) = map(edges, tri)
    np.testing.assert_array_equal(rim, other)
    nodes = np.unique(tri)
    boundary = np.unique(rim)
    np.testing.assert_array_equal(np.setdiff1d(nodes, boundary), np.sort(ids))
    chart = {"side": side, "inside": ids, "rim": boundary.tolist()}
    # The tangent frame looks along the sloping malar wall; its third
    # axis is unit length, so the depth bound is in millimetres.
    u = np.array([side * 0.58, np.sqrt(1 - 0.58**2), 0])
    v = np.array([0, 0, 1])
    frame = np.stack([u, v, np.cross(u, v)])
    report = track_bound(
        a.points[nodes],
        b.points[nodes],
        a.moves[key, nodes],
        b.moves[key, nodes],
        [np.searchsorted(nodes, t) for t in tri],
        [np.searchsorted(nodes, t) for t in (old, new)],
        np.searchsorted(nodes, rim),
        frame,
        2560,
    )
    report["closed_mm"] = report.pop("open_mm")
    reserve = sum(
        float(norm(d.moves[[0, 3 - key]][:, nodes]).sum(0).max()) for d in (a, b)
    )
    report["other_keys_mm"] = reserve
    report["mixed_upper_mm"] = report["continuous_upper_mm"] + reserve
    assert report["mixed_upper_mm"] < 0.15, report

    fields = [directions(d, m) for d, m in zip((a, b), masks, strict=True)]
    poses = []
    for t, speech in ((0, 0), (0.5, 0), (1, 0), (1, 1)):
        points = [d.points + t * d.moves[key] + speech * d.moves[0] for d in (a, b)]
        normals = [f[0] + t * f[1 + key] + speech * f[1] for f in fields]
        degrees = lighting(points, tri, (old, new), normals, frame[:2], nodes)
        limits = np.percentile(degrees, [90, 100])
        assert (limits < [0.6, 2.0]).all(), (side, t, speech, limits)
        poses.append(
            {
                "blink": t,
                "speech": speech,
                "samples": len(degrees),
                "p90_peak_deg": limits.tolist(),
            }
        )
    return {
        "drift": report,
        "lighting": poses,
        "material": check_uv(a, b, chart, ear_masks=masks),
        "clearance": skin_clearance(b, tri[1], side, 0.02),
        "nonadjacent": skin_pairs(b, tri[1], side, 0.4, patch_slack=0.00025),
    }
