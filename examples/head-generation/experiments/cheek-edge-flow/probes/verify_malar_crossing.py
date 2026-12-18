"""Audit both exported lateral crossings. Separate added stations from the common set."""

import json

import numpy as np
from check_malar_buffer import check_mixed_keys
from compare_orbital_turn import hinges
from compare_surface_finish import clearance, measures
from compare_surface_insets import neighborhood
from crossing_audit import crossing_layout
from physical_turn import arc_turns
from plot_finished_face import detail
from quad_projection import draw_surface, sheet
from temple_audit import norm
from verify_cheek_course import speech_clearance
from verify_jaw_envelope import inputs
from verify_malar_step import triangle_angles

SPANS = (2, 4, 6, 8, 10)


def compare_turns(values, budget):
    rms = np.sqrt((values**2).mean(1))
    peak = values.max(1)
    rise = (values[1] - values[0]).max()
    assert rms[0] > rms[1] and peak[0] > peak[1] and rise < budget, (rms, peak, rise)
    return {
        "count": values.shape[1],
        "rms_deg": rms.tolist(),
        "peak_deg": peak.tolist(),
        "largest_change_deg": float(rise),
    }


def corners(a, b, cells, extra, tri):
    def sample(p):
        length = norm(p[cells] - p[np.roll(cells, 1, 1)])
        angles = triangle_angles(p, tri)
        return [
            clearance(p, cells).min(),
            clearance(p, extra).min(),
            angles.min(),
            angles.max(),
            length.min(),
            (length.max(1) / length.min(1)).max(),
        ]

    first, last = np.array([sample(d.points) for d in (a, b)])
    assert ((last - first) * [1, 1, 1, -1, 1, -1] > 0).all(), (first, last)
    assert last[1] > 0.89 and last[2] > 22
    return {
        "columns": [
            "old_sine",
            "direct_sine",
            "min_deg",
            "max_deg",
            "edge_mm",
            "aspect",
        ],
        "before": first.tolist(),
        "after": last.tolist(),
    }


def inspect(a, b, k, fresh):
    ids, rows, posts = crossing_layout(b.source["surface_crown"], b.paths, b.faces, k)
    cells, paths, tri, added = [
        group[np.isin(group, ids).any(1)]
        for group in (a.cells, a.paths, a.faces, fresh)
    ]
    adjacent = neighborhood(a.faces, np.unique(tri), set())
    folds = adjacent[np.isin(adjacent, ids).any((1, 2))]
    assert tuple(map(len, (cells, paths, tri, added, folds))) == (20, 29, 39, 4, 67)
    # The whole stencil is static, even the outside tip of each rim hinge.
    # Checking its actual three deltas covers arbitrary independent weights.
    support = np.unique(
        np.concatenate([v.ravel() for v in (cells, paths, folds, added)])
    )
    assert not a.moves[:, support].any() and not b.moves[:, support].any()
    delta = np.abs(a.points[paths[:, 0]] - a.points[paths[:, -1]])
    transverse = delta[:, 1] > delta[:, 2]
    assert transverse.sum() == 15
    turn, spacing = np.array([measures(d.points, paths) for d in (a, b)]).swapaxes(0, 1)
    assert spacing[1].max() < spacing[0].max()
    extension = np.array([measures(d.points, added)[0] for d in (a, b)])
    assert extension[1].max() < 1.0
    result = {
        "side": 2 * k - 1,
        "common": compare_turns(turn, 0.85),
        "horizontal": compare_turns(turn[:, transverse], 0.85),
        "vertical": compare_turns(turn[:, ~transverse], 0.85),
        "spacing_peak": spacing.max(1).tolist(),
        "direct_vs_fitted": compare_turns(extension, 0.0),
        "new_stations": added.tolist(),
        "new_turns_deg": extension.tolist(),
        "hinges": compare_turns(
            np.array([hinges(d.points, folds) for d in (a, b)]), 0.25
        ),
        "corners": corners(a, b, cells, b.cells[[k - 2]], tri),
        "separation": speech_clearance(b, tri, 1.5),
    }
    for name, lines in (("rows", rows), ("posts", posts)):
        pair = np.array(
            [arc_turns(d.points, lines, SPANS, 513, knots=True) for d in (a, b)]
        )
        assert (pair[1] < pair[0]).all(), pair
        result[name] = {"lines": lines.tolist(), "peaks_deg": pair.tolist()}
    return result


def plate(a, b, side, output):
    rows, posts = [side[key]["lines"] for key in ("rows", "posts")]
    center = np.r_[np.ravel(rows), np.ravel(posts)]
    peak = side["direct_vs_fitted"]["peak_deg"]
    photos = []
    skin = a.faces[np.isin(a.tags, (1, 2))]
    for yaw, pitch, span, title in ((-58, -4, 0.49, "斜侧"), (-85, 0, 0.196, "局部")):
        view = detail(a.points, center, yaw, pitch, span)
        for d, cells, label, highlight in (
            (a, a.cells, "原三角扇", False),
            (a, b.cells, f"仅配格　{peak[0]:.2f}°", True),
            (b, b.cells, f"重新布点　{peak[1]:.2f}°", True),
        ):
            image = draw_surface(
                d.points,
                skin,
                cells,
                view,
                512,
                rows if highlight else (),
                posts if highlight else (),
                unpaired=True,
            )
            photos.append((f"{title}　/　{label}", image))
    sheet(
        photos,
        3,
        "颧骨外侧至耳前　/　横排与纵列交汇",
        "红线为横排，金线为纵列。中列只合并原三角面，右列按新脚本生成；角度是四处新增贯通点中最大的三维转角。",
    ).save(output)


def main():
    a, b, output = inputs("malar_crossing")
    for field in ("moves", "faces", "tags", "index"):
        np.testing.assert_array_equal(getattr(a, field), getattr(b, field))
    np.testing.assert_array_equal(a.cells, b.cells[:-2])
    old, new = [set(map(tuple, d.paths)) for d in (a, b)]
    assert a.hard == b.hard and old < new and len(new - old) == 8
    fresh = np.array(sorted(new - old))
    sides = [inspect(a, b, k, fresh) for k in range(2)]
    result = {
        "sha256": [a.sha256, b.sha256],
        "mixed_keys": check_mixed_keys(b.points, b.moves, b.cells),
        "spans_mm": SPANS,
        "sides": sides,
    }
    plate(a, b, sides[1], output.with_suffix(".png"))
    with output.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2, allow_nan=False)
    for s in sides:
        print("MALAR_CROSSING", s["side"], s["direct_vs_fitted"], s["common"])


if __name__ == "__main__":
    main()
