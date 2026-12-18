"""Measure four chin columns, crossing rails and the actual speech silhouette."""

import json

import numpy as np
from chin_roll_audit import roll_layout
from compare_surface_finish import measures
from jaw_contours import connections, projected, summarize, survey
from plot_finished_face import detail
from plot_return_flow import plot
from quad_projection import sheet
from surface_overlay import edges, track_bound
from verify_cheek_course import COLUMNS, inspect, speech_clearance
from verify_jaw_envelope import STEPS, inputs, paired
from verify_jaw_polish import polish_regions
from verify_lower_relief import compare_channels
from verify_temple_arch import compare_lines


def drift(a, b, tri, side):
    """Overlay the entire curved bank, including both sides of the region seam."""
    ids = np.unique(tri)
    assert not b.moves[1:, ids].any()
    local = np.searchsorted(ids, tri)
    lines, rim = edges(local)
    u = np.array([1.0, 0.25 * side, 0.0])
    ray = np.array([0.25 * side, -1.0, -1.0])
    u /= np.linalg.norm(u)
    ray /= np.linalg.norm(ray)
    frame = np.stack([u, np.cross(ray, u), ray])
    bound = track_bound(
        a.points[ids],
        b.points[ids],
        a.moves[0, ids],
        b.moves[0, ids],
        [local] * 2,
        [lines] * 2,
        rim,
        frame,
        256,
    )
    assert bound["continuous_upper_mm"] < 0.08
    return bound


def silhouettes(a, b, side):
    left, right = [survey(d, side) for d in (a, b)]
    assert left.shape == right.shape == (305, 11)
    summary = summarize(left, right)
    loss = (left[:, 3::2] - right[:, 3::2]).max(0)
    # 2 mm is sensitive to a segment switch. Keep a separate sub-millidegree
    # budget there, not a general allowance for the 3/4/6 mm profiles.
    assert loss[0] < 0.001 and loss[1:].max() < 1e-8, loss
    assert summary["rms_reversal_deg"][1] <= summary["rms_reversal_deg"][0]
    edges = connections(b.faces)
    diff = []
    for k, pitch, yaw in left[:, :3]:
        p, q = [d.points + k / 64 * d.moves[0] for d in (a, b)]
        assert p[:, 2].min() == q[:, 2].min()
        u, v = [projected(x, edges, side, pitch, yaw) for x in (p, q)]
        diff.append(float(np.max(abs(u - v))))
    front = (left[:, 1:3] == 0).all(1)
    assert front.sum() == 65
    height = [float(np.max(np.asarray(diff)[mask])) for mask in (front, ~front)]
    assert height[0] < 0.035 and height[1] < 0.06
    return dict(
        summary, largest_loss_2_3_4_6_deg=loss.tolist(), front_oblique_mm=height
    )


def compare(a, b, k):
    crown = b.source["surface_crown"]
    side = 2 * k - 1
    cols, ids = roll_layout(crown, b.paths, b.rows[k], k)
    shoulder = np.asarray(crown["chin_shoulder"][k]["active"])
    fan = crown["chin_fan"][k]["inside"]
    groups = {
        "front": (cols[:, 1:3], (15, 26, 30, 53)),
        "roll": (ids, (32, 51, 64, 109)),
        "columns": (cols, (36, 56, 72, 121)),
        "shoulder": (shoulder, (25, 39, 50, 85)),
        "landing": (shoulder[:4], (8, 10, 16, 29)),
        "inside": (shoulder[:9], (16, 21, 32, 56)),
        "perimeter": (shoulder[9:], (17, 29, 34, 62)),
        "fan": (fan, (47, 72, 94, 156)),
        "incident": (shoulder, (25, 39, 47, 79), inspect),
        "prior_landing": (shoulder[:4], (8, 10, 14, 25), inspect),
        "prior_fan": (fan, (47, 72, 92, 152), inspect),
    }
    regions = {name: paired(a, b, *group) for name, group in groups.items()}
    previous = polish_regions(
        a, b, crown["jaw_polish"][k], crown["chin_sole"][k], b.plans["jaw_spacing"][k]
    )
    assert regions["front"]["worst_change"][1] < -1.5
    assert regions["front"]["worst_change"][13] < -0.15
    spans = list(range(2, 9))
    columns = compare_lines(a, b, cols, spans)
    rows = compare_lines(a, b, b.rows[k, :, ::-1], spans)
    assert np.max(columns["max_change_deg"]) < -0.1
    assert np.max(columns["max_station_change_deg"]) < -0.7
    tri = b.faces[np.isin(b.faces, ids).any(1)]
    assert len(tri) == 62
    paths = b.paths[np.isin(b.paths, ids).any(1)]
    turns = [
        np.array([measures(d.points + t * d.moves[0], paths)[0] for t in STEPS])
        for d in (a, b)
    ]
    # Do not confuse the reduction of each line's peak with a reduction at
    # every vertex. Track the worst individual redistribution independently.
    rise = float((turns[1] - turns[0]).max())
    assert rise < 2.1
    return {
        "side": side,
        "columns": columns,
        "rows": rows,
        "largest_station_increase_deg": rise,
        "regions": regions,
        "prior_regions": {key: data["worst_change"] for key, data in previous.items()},
        "surface": drift(a, b, tri, side),
        "clearance": speech_clearance(b, tri, 0.6),
        "silhouette": silhouettes(a, b, side),
    }


def plate(a, b, sides, dest):
    panels = []
    for label, t, yaw, pitch, width in (
        ("正面", 0, 0, -12, 0.194),
        ("底面", 0, 0, -51, 0.188),
        ("张嘴", 1, -43, -39, 0.140),
    ):
        banks = sides if not yaw else sides[1:]
        posts = np.vstack([s["columns"]["lines"] for s in banks])
        rails = np.vstack([s["rows"]["lines"] for s in banks])
        spec = detail(a.points + t * a.moves[0], posts, yaw, pitch, width)
        for i, d in enumerate((a, b)):
            peak = max(max(s["columns"]["native_deg"][i][64 * t]) for s in banks)
            pic = plot(d, spec, 560, rails, posts, posts[::4, 2], weight=t)
            panels.append(
                (f"{label}　/　{('原版', '精修')[i]}　纵向峰值 {peak:.2f}°", pic)
            )
    sheet(
        panels,
        2,
        "下巴前缘　/　让转角分散到下巴底面",
        "红色为横排，黄色为纵列，圆点标出靠近中线的折转处。左右同机位，角度按三维原边计算。",
    ).save(dest)


def main():
    a, b, output = inputs("chin_roll")
    panels = b.source["surface_crown"]["chin_roll"]
    ids = np.concatenate([row["active"] for row in panels])
    proof = compare_channels(a, b, ids, [])
    assert proof["moved"] == 40 and proof["projected_corners"] == 244
    assert proof["max_rest_mm"] < 0.24
    sides = [compare(a, b, k) for k in (0, 1)]
    plate(a, b, sides, output.with_suffix(".png"))
    result = {
        "sha256": [a.sha256, b.sha256],
        "columns": COLUMNS,
        "channels": proof,
        "sides": sides,
    }
    with output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    for s in sides:
        print(
            "CHIN_ROLL",
            s["side"],
            s["columns"]["max_station_change_deg"],
            s["surface"],
            s["silhouette"]["front_oblique_mm"],
        )


if __name__ == "__main__":
    main()
