"""Verify orbital geometry and skin motion using each export's GLB vectors."""

import argparse
import json
from pathlib import Path

import numpy as np

from compare_malar_coupling import check_coupling, vertical_stations
from compare_surface_finish import clearance, compare, measures
from compare_surface_insets import neighborhood, surface_network
from quad_projection import camera, draw_surface, sheet
from ribbon_glb import primitive
from surface_quality import corner_check


def read_motion(data, folder):
    xyz, tri, _, moves, _ = primitive(folder / "semantic_face_export.glb")
    faces = data["new_faces"]
    np.testing.assert_array_equal(xyz[tri] * 1000, data["new"][faces])
    assert list(moves) == ["MouthOpen", "blink.L", "blink.R"]
    out = []
    for delta, _ in moves.values():
        native = np.zeros_like(data["new"])
        native[faces] = delta[tri] * 1000
        np.testing.assert_array_equal(native[faces], delta[tri] * 1000)
        out.append(native)
    return np.array(out)


def hinges(p, pairs):
    a, b, c = np.moveaxis(p[pairs], 2, 0)
    n = np.cross(b - a, c - a)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return np.degrees(np.arccos(np.clip(n.prod(1).sum(-1), -1, 1)))


def patch_nodes(patch):
    return np.append(patch["strip"], np.asarray(patch.get("bridge", []), dtype=int))


def exit_stations(patch):
    strip = np.asarray(patch["strip"])
    bridge = np.asarray(patch["bridge"])
    assert bridge.shape == (2,)
    crossing = np.vstack((strip[-2:, 2:], bridge)).T
    return np.vstack((strip[-1, 1:], crossing))


def blink_stations(patch):
    lanes = np.asarray(patch["blink"]["lanes"])
    assert lanes.shape == (4, 2)
    np.testing.assert_array_equal(lanes[:3], np.asarray(patch["strip"])[-3:, 1:3])
    return np.vstack((lanes[:3].T, lanes[1:].T))


def check_motion(motion, patches, points, coupled_only=False):
    change = motion[1] - motion[0]
    allowed = np.zeros_like(change, dtype=bool)
    for patch in patches:
        if "blink" not in patch:
            continue
        lanes = np.asarray(patch["blink"]["lanes"])
        side = 1 if points[lanes[0, 0], 0] < 0 else 2
        assert len(np.unique(lanes)) == 8
        assert (points[lanes, 0] * (-1 if side == 1 else 1) > 0).all()
        fit = patch["blink"]
        if "coupled_mm" in fit:
            allowed[side, lanes] = True
            expected = np.array(fit["coupled_mm"])
            assert np.linalg.norm(expected, axis=-1).max() < 0.06
            if not coupled_only:
                expected[:, :, 2] += fit["lift_mm"]
            np.testing.assert_allclose(
                change[side, lanes], expected, atol=0.00013, rtol=0
            )
            continue
        assert not coupled_only
        allowed[side, lanes, 2] = True
        dz = change[side, lanes, 2]
        assert (dz > 0).all() and dz.max() < 0.101
        np.testing.assert_allclose(dz, patch["blink"]["lift_mm"], atol=0.00013, rtol=0)
    assert not change[~allowed].any()


def inspect_patch(a, b, motion, patch, paths, hard, suffix):
    strip = np.asarray(patch["strip"])
    rows = np.asarray(patch["rows"])
    assert strip.shape == (11, 4) and rows.shape == (9, 3)
    inner = strip[7:, :3]
    assert all((min(l, r), m, max(l, r)) in paths for l, m, r in inner)
    nodes = patch_nodes(patch)
    if "blink" in patch:
        cross = blink_stations(patch)
        assert all((min(l, r), m, max(l, r)) in paths for l, m, r in cross)
        nodes = np.union1d(nodes, cross)
    assert not hard.intersection(nodes) and len(set(nodes)) == len(nodes)
    exits = exit_stations(patch) if suffix == ".bridge" else None
    if exits is not None:
        assert all((min(l, r), m, max(l, r)) in paths for l, m, r in exits)
    fixed = np.concatenate((strip[:, 0], strip[4:6, 1]))
    np.testing.assert_array_equal(a["new"][fixed], b["new"][fixed])
    assert all((min(l, r), m, max(l, r)) in paths for l, m, r in rows)
    cells = a["new_cells"]
    touched = cells[np.isin(cells, nodes).any(1)]
    network = np.asarray(sorted(paths))
    rails = network[np.isin(network, nodes).any(1)]
    faces = a["new_faces"]
    links = neighborhood(faces, nodes, hard)
    assert not motion[:, 0, touched].any()
    # Check each half independently; only its own blink may reach the patch.
    side = 1 if a["new"][strip[0, 0], 0] < 0 else 2
    assert not motion[:, 3 - side, touched].any()
    blink = motion[:, side]
    check = corner_check(b["new"], blink[1], touched)
    assert check["uncertified"] == 0
    samples = []
    for t in np.linspace(0, 1, 17):
        states = [data["new"] + t * delta for data, delta in zip((a, b), blink)]
        turns = np.array([measures(p, rows)[0] for p in states])
        returns = np.array([measures(p, inner)[0] for p in states])
        angles, ratios = zip(*(measures(p, rails) for p in states))
        rms = [float(np.sqrt(np.mean(v**2))) for v in angles]
        folds = [hinges(p, links) for p in states]
        margins = [float(clearance(p, touched).min()) for p in states]
        if suffix in (".blink", ".coupled"):
            horizontal = np.array([measures(p, cross)[0] for p in states])
            if t:
                assert (horizontal[1] < horizontal[0]).all() and rms[1] < rms[0]
        elif exits is not None:
            junction = np.array([measures(p, exits)[0] for p in states])
            assert (junction[1] < junction[0]).all()
            assert max(turns[1] - turns[0]) < 0.05
            assert max(returns[1] - returns[0]) < 0.05
            assert rms[1] < rms[0]
        else:
            assert (turns[1] < turns[0]).all()
        if suffix == ".inner":
            assert (returns[1] < returns[0]).all() and rms[1] < rms[0]
        assert max(angles[1] - angles[0]) < 1 and max(folds[1] - folds[0]) < 1
        assert max(ratios[1] / ratios[0]) < 1.04
        assert margins[1] > 0.25
        samples.append(
            {
                "blink": float(t),
                "turns": turns.tolist(),
                "inner": returns.tolist(),
                "rail_rms": rms,
                "peak_fold": [float(f.max()) for f in folds],
                "clearance": margins,
                "max_turn_increase": float(max(angles[1] - angles[0])),
                "max_fold_increase": float(max(folds[1] - folds[0])),
                "spacing_factor": float(max(ratios[1] / ratios[0])),
            }
        )
        if exits is not None:
            samples[-1]["junction"] = junction.tolist()
        if suffix in (".blink", ".coupled"):
            samples[-1]["horizontal"] = horizontal.tolist()
    if suffix == ".coupled":
        check_coupling(a["new"], blink, patch, network, cells, samples)
    print(
        "side",
        side,
        "checks",
        check["count"],
        "neutral",
        turns.shape,
        "turn increase",
        max(s["max_turn_increase"] for s in samples),
    )
    return {"side": side, "corners": check["count"], "samples": samples}


def plot(a, b, blink, patch, new, suffix):
    panels = []
    rows = np.asarray(patch["rows"])
    views = [
        ("外眼角", 0, rows[1, 1], 0.125, rows[:3]),
        ("颧骨上缘", 0, rows[5, 1], 0.165, rows[3:]),
        ("颧骨上缘 · 闭眼", 1, rows[5, 1], 0.165, rows[3:]),
    ]
    if suffix == ".inner":
        inner = np.asarray(patch["strip"])[7:, :3]
        views.insert(0, ("下睑邻排", 0, inner[1, 1], 0.115, inner))
    if suffix == ".bridge":
        exits = exit_stations(patch)
        pin = exits[0, 1]
        views = [
            ("下端缓冲排", 0, pin, 0.105, exits[:1]),
            ("转入侧脸", 0, pin, 0.105, exits[1:]),
            ("转入侧脸 · 闭眼", 1, pin, 0.105, exits[1:]),
        ]
    if suffix == ".blink":
        cross = blink_stations(patch)
        views = [
            ("横向面带 · 半闭", 0.5, cross[1, 1], 0.11, cross),
            ("靠下睑 · 闭眼", 1, cross[1, 1], 0.11, cross[::2]),
            ("靠颧骨 · 闭眼", 1, cross[1, 1], 0.11, cross[1::2]),
        ]
    if suffix == ".coupled":
        cross = blink_stations(patch)
        vertical = vertical_stations(patch, a["stations"])
        views = [
            ("纵横交汇 · 半闭", 0.5, cross[1, 1], 0.095, np.vstack((cross, vertical))),
            ("横向 · 闭眼", 1, cross[1, 1], 0.095, cross),
            ("纵向 · 闭眼", 1, cross[1, 1], 0.095, vertical),
        ]
    for title, t, pin, scale, focus in views:
        yaw = 59
        u, v, _ = camera(a["new"], (yaw, 0, 1, 0, 0), 1)[pin]
        view = (yaw, 0, scale, u - 0.5, 0.5 - v)
        for label, data, delta in zip(("前", "后"), (a, b), blink):
            p = data["new"] + t * delta
            turns = measures(p, focus)[0]
            peak = turns.argmax()
            frame = draw_surface(
                p,
                data["new_faces"],
                data["new_cells"].tolist(),
                view,
                490,
                focus[[peak]],
                np.delete(focus, peak, axis=0),
            )
            panels.append((f"{title} · {label}   {turns.max():.2f}°", frame))
    sheet(
        panels,
        2,
        ("颧骨下端至侧脸" if suffix == ".bridge" else "外眼角至颧骨上缘")
        + "   /   同机位四边格",
        "红线标出各组最大三维转角，黄线为同组其余面带。下两排使用相同机位。",
    ).save(new.with_suffix(suffix + ".png"))


def main(old, new, prior, folder, suffix=".orbit"):
    report = json.loads(new.read_text(encoding="utf-8"))
    bands = json.loads((folder / "generation_report.json").read_text(encoding="utf-8"))[
        "surface_bands"
    ]
    hard = set(bands["hard"])
    paths = set(surface_network(bands["cells"], hard)[0])
    patches = [plan["orbit"] for plan in bands["insets"] if "orbit" in plan]
    assert len(patches) == 2
    with np.load(old.with_suffix(".npz")) as a, np.load(new.with_suffix(".npz")) as b:
        stats = compare(a, b, report["matched_runs"]["neutral"])
        assert max(s["max_run_increase"] for s in stats["samples"]) < 1
        np.testing.assert_array_equal(a["new"][:, [0, 2]], b["new"][:, [0, 2]])
        moved = np.flatnonzero(a["new"][:, 1] != b["new"][:, 1])
        assert set(moved) <= set(np.concatenate([patch_nodes(p) for p in patches]))
        assert stats["max_mm"] <= 0.35
        motion = np.stack((read_motion(a, prior), read_motion(b, folder)))
        check_motion(motion, patches, b["new"], suffix == ".coupled")
        if suffix in (".blink", ".coupled"):
            assert not len(moved) and all("blink" in p for p in patches)
            np.testing.assert_array_equal(a["new_open"], b["new_open"])
        stats.update(
            moved=len(moved),
            patches=[
                inspect_patch(a, b, motion, p, paths, hard, suffix) for p in patches
            ],
        )
        print("moved", len(moved), "max mm", stats["max_mm"])
        (left,) = [p for p in patches if a["new"][p["strip"][0][0], 0] < 0]
        plot(a, b, motion[:, 1], left, new, suffix)
        with new.with_suffix(suffix + ".json").open("x", encoding="utf-8") as file:
            json.dump(stats, file, indent=2, allow_nan=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("old", "new", "prior", "folder"):
        parser.add_argument(name, type=Path)
    mode = parser.add_mutually_exclusive_group()
    parser.set_defaults(suffix=".orbit")
    mode.add_argument(
        "--check-inner", dest="suffix", action="store_const", const=".inner"
    )
    mode.add_argument(
        "--check-bridge", dest="suffix", action="store_const", const=".bridge"
    )
    mode.add_argument(
        "--check-blink", dest="suffix", action="store_const", const=".blink"
    )
    mode.add_argument(
        "--check-coupled", dest="suffix", action="store_const", const=".coupled"
    )
    main(**vars(parser.parse_args()))
