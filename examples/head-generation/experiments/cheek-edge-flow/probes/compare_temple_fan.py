"""Compare verified exports before and after the upper temple solve."""

import json
import sys
from pathlib import Path

import numpy as np

from compare_surface_finish import clearance, compare, measures
from compare_surface_insets import hinge, neighborhood, surface_network
from quad_projection import camera, draw_surface, sheet


def inspect_fan(a, b, plan, paths, hard):
    x, y = a["new"], b["new"]
    rows = np.array(plan["fan"]["rows"])
    assert rows.shape == (3, 3) and rows[0, 1] == plan["nodes"][14]
    assert all(tuple(row) in paths for row in rows)
    # Derive the window from the old connectivity, not from where the
    # optimizer moved points. Include the far side of the outer hinges.
    cells = a["new_cells"]
    ring = cells[np.isin(cells, rows).any(1)]
    active = plan["fan"]["free"]
    assert set(active) <= set(ring.flat) - hard
    faces = a["new_faces"]
    touched = faces[np.isin(faces, active).any(1)]
    links = neighborhood(faces, np.unique(touched), hard)
    incoming, bend, crease = plan["nodes"][13:16]
    (outgoing,) = set(rows[0]) - {incoming, bend}
    central = cells[np.isin(cells, [bend, outgoing, crease]).any(1)]
    core = neighborhood(faces, np.unique(central), hard)
    local = np.asarray([s for s in paths if set(active).intersection(s)])

    def metrics(p):
        turns, ratios = measures(p, rows)
        angles, spacing = measures(p, local)
        return {
            "turns": turns.tolist(),
            "ratios": ratios.tolist(),
            "local_p90": float(np.percentile(angles, 90)),
            "local_spacing": float(spacing.max()),
            "clearance": float(clearance(p, ring).min()),
            "core_hinge": hinge(p, core),
            "outer_hinge": hinge(p, links),
        }

    before, after = metrics(x), metrics(y)
    rise = max(hinge(y, pair[None]) - hinge(x, pair[None]) for pair in links)
    print("before", before, "after", after, "max hinge increase", rise)
    assert np.all(np.less(after["turns"], before["turns"]))
    assert after["clearance"] > before["clearance"]
    assert after["outer_hinge"] <= before["outer_hinge"] and rise < 1
    assert max(after["ratios"]) < 1.8
    return {"before": before, "after": after, "max_hinge_increase": rise}


def plot(a, b, plan, dst):
    rows = np.array(plan["fan"]["rows"])
    panels = []
    for yaw, pitch, scale, name in [
        (58, 0, 0.225, "外眼角至额侧"),
        (67, 18, 0.115, "汇流局部"),
    ]:
        u, v, _ = camera(a["new"], (yaw, pitch, 1, 0, 0), 1)[rows[1, 1]]
        view = (yaw, pitch, scale, u - 0.5, 0.5 - v)
        for label, data in [("前", a), ("后", b)]:
            p = data["new"]
            turns, _ = measures(p, rows)
            frame = draw_surface(
                p,
                data["new_faces"],
                data["new_cells"].tolist(),
                view,
                540,
                rows[:1],
                rows[1:],
            )
            angles = "  /  ".join(f"{angle:.2f}°" for angle in turns)
            panels.append((f"{name} · {label}    {angles}", frame))
    sheet(
        panels,
        2,
        "太阳穴上方   /   三排汇流",
        "同机位真实四边格。角度从外向内：红色外排、黄色中排、黄色靠眼排。",
    ).save(dst.with_suffix(".fan.png"))


def main(old, new, folder):
    report = json.loads(new.read_text(encoding="utf-8"))
    bands = json.loads((folder / "generation_report.json").read_text(encoding="utf-8"))[
        "surface_bands"
    ]
    plans = [plan for plan in bands["insets"] if "fan" in plan]
    assert len(plans) == 2
    hard = set(bands["hard"])
    paths = surface_network(bands["cells"], hard)[0]
    with np.load(old.with_suffix(".npz")) as a, np.load(new.with_suffix(".npz")) as b:
        stats = compare(a, b, report["matched_runs"]["neutral"])
        assert max(row["max_run_increase"] for row in stats["samples"]) < 1
        allowed = {i for plan in plans for i in plan["fan"]["free"]}
        moved = np.flatnonzero((a["new"] != b["new"]).any(1))
        assert set(moved) <= allowed and stats["max_mm"] < 0.8
        rails = np.asarray(paths)
        peak = 0.0
        for t in np.linspace(0, 1, 17):
            angles = [
                measures(data["new"] + t * (data["new_open"] - data["new"]), rails)[0]
                for data in (a, b)
            ]
            peak = max(peak, float((angles[1] - angles[0]).max()))
        assert peak < 1
        print("moved", len(moved), "max mm", stats["max_mm"], "max turn increase", peak)
        stats.update(
            moved=len(moved),
            max_increase=peak,
            fans=[inspect_fan(a, b, plan, paths, hard) for plan in plans],
        )
        (left,) = [plan for plan in plans if a["new"][plan["nodes"][14], 0] < 0]
        plot(a, b, left, new)
        with new.with_suffix(".fan.json").open("x", encoding="utf-8") as file:
            json.dump(stats, file, indent=2, allow_nan=False)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
