"""Re-read the compact GLB and produce the independent geometry and wire review."""

import argparse
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from brow_audit import appended_brows
from check_malar_buffer import check_mixed_keys
from chin_roll_audit import verify_roll_record
from compare_orbital_turn import read_motion
from compare_surface_insets import surface_network
from crossing_audit import verify_crossing_record
from crown_geometry import compare_sector, sections
from orbital_audit import verify_orbital_records
from plot_profile import write_plates
from quad_projection import draw_surface, sheet
from ribbon_glb import primitive
from verify_profile import load_export


def survivors(receipt, stage, size):
    """Invert one retirement; older comparison receipts keep their native IDs."""
    retired = receipt.get(stage, {}).get("retired_parent", [])
    if stage in receipt:
        assert (
            len(set(retired))
            == len(retired)
            == {"chin_sole": 10, "jaw_bridge": 2}[stage]
        )
        assert min(retired) >= 0 and max(retired) < size + len(retired) - 6
    return np.delete(np.arange(size + len(retired)), retired)


def before_jaw(receipt, prior):
    # The last six appended supports survive both retirements. len(prior)
    # counts final vertices, not the size before removing the sole samples.
    return survivors(receipt, "jaw_bridge", int(prior[-1]) + 1)[prior]


def load_sparse(report, folder):
    source = json.loads((folder / "generation_report.json").read_bytes())
    crown = source["surface_crown"]
    receipt = json.loads(report.read_bytes())
    sha = hashlib.sha256((folder / "semantic_face_export.glb").read_bytes()).hexdigest()
    assert receipt["sha256"][1] == sha
    with np.load(report.with_suffix(".npz")) as snapshot:
        points = snapshot["new"]
        faces = snapshot["new_faces"]
        cells = snapshot["new_cells"]
        moves = read_motion(snapshot, folder)
        index = snapshot["source_to_final"]
        np.testing.assert_array_equal(points + moves[0], snapshot["new_open"])
        np.testing.assert_array_equal(cells, crown["cells"])
        np.testing.assert_array_equal(np.flatnonzero(index < 0), crown["retired"])
        # Compaction maps surviving dense vertices only. Unwind appended
        # supports in reverse order, never treating them as dense IDs.
        n = appended_brows(crown, receipt, len(points), moves, cells)
        assert ("jaw_bridge" in crown) == ("jaw_bridge" in receipt)
        assert ("lid_sweep" in crown) == ("lid_sweep" in receipt)
        assert ("chin_sole" in crown) == ("chin_sole" in receipt)
        prior = survivors(receipt, "chin_sole", n)
        if "chin_sole" in crown:
            assert "temporal_arc" in receipt
            panels = crown["chin_sole"]
            assert [r["side"] for r in panels] == [-1, 1]
            active = []
            for row in panels:
                np.testing.assert_array_equal(
                    index[row["source_inside"]], [*row["inside"], *([-1] * 5)]
                )
                assert not moves[1:, row["inside"]].any()
                active.extend(row["inside"])
            assert sorted(active) == receipt["chin_sole"]["moved"]
        assert ("chin_fan" in crown) == ("chin_fan" in receipt)
        if "chin_fan" in crown:
            assert "chin_sole" in receipt
            fan = crown["chin_fan"]
            assert [row["side"] for row in fan] == [-1, 1]
            inner = np.array([row["inside"] for row in fan])
            np.testing.assert_array_equal(
                np.sort(inner.ravel()), receipt["chin_fan"]["moved"]
            )
            assert not moves[1:, inner].any()
            assert set(map(frozenset, np.vstack([r["cells"] for r in fan]))) <= set(
                map(frozenset, cells)
            )
        assert ("jaw_envelope" in crown) == ("jaw_envelope" in receipt)
        if "jaw_envelope" in crown:
            assert "chin_fan" in receipt
            panels = crown["jaw_envelope"]
            assert [r["side"] for r in panels] == [-1, 1]
            free = np.concatenate(
                [np.r_[np.ravel(r["grid"]), r["flank"]] for r in panels]
            )
            assert len(free) == len(set(free)) == 56 and not moves[1:, free].any()
            np.testing.assert_array_equal(
                np.sort(free), receipt["jaw_envelope"]["moved"]
            )
        assert ("jaw_diagonal" in crown) == ("jaw_diagonal" in receipt)
        if "jaw_diagonal" in crown:
            assert "jaw_envelope" in receipt
            for (side, tag), cut, proof in zip(
                ((-1, 1), (-1, 2), (1, 1), (1, 2)),
                crown["jaw_diagonal"],
                receipt["jaw_diagonal"]["panels"],
                strict=True,
            ):
                assert side == cut["side"] == proof["side"]
                assert tag == cut["region"] == proof["region"]
                (panel,) = [p for p in crown["jaw_envelope"] if p["side"] == side]
                (sole,) = [p for p in crown["chin_sole"] if p["side"] == side]
                cell = (
                    np.array(panel["flank"])[[2, 3, 5, 7]]
                    if tag == 1
                    else np.r_[np.array(panel["grid"])[-2:, -1], sole["rim"][2:0:-1]]
                )
                assert cut["cell"] == proof["cell"] == cell.tolist()
                slots = np.flatnonzero(np.isin(faces, cell).all(1))
                assert (
                    slots.tolist() == cut["slots"] == proof["slots"] and len(slots) == 2
                )
                assert set.intersection(*map(set, faces[slots])) == set(cell[::2])
                assert (snapshot["new_regions"][slots] == tag).all()
        assert ("jaw_polish" in crown) == ("jaw_polish" in receipt)
        if "jaw_polish" in crown:
            from envelope_audit import polish_ids

            assert "jaw_diagonal" in receipt
            panels = crown["jaw_polish"]
            assert [r["side"] for r in panels] == [-1, 1]
            free = np.concatenate([polish_ids(r) for r in panels])
            count = 152 if "oblique" in panels[0] else 110
            assert len(free) == len(set(free)) == count and not moves[1:, free].any()
            assert not set(free).intersection(crown["hard"])
            np.testing.assert_array_equal(np.sort(free), receipt["jaw_polish"]["moved"])
        assert ("temple_arch" in crown) == ("temple_arch" in receipt)
        if "temple_arch" in crown:
            assert "jaw_polish" in receipt and "temporal_arc" in receipt
            panels = crown["temple_arch"]
            assert [r["side"] for r in panels] == [-1, 1]
            free = np.concatenate([r["active"] for r in panels])
            assert len(set(free)) == len(free) == 110 and not set(free) & set(
                crown["hard"]
            )
            np.testing.assert_array_equal(
                np.sort(free), receipt["temple_arch"]["moved"]
            )
            for key, (r, original) in enumerate(
                zip(panels, crown["temporal_arc"]["panels"], strict=True), 1
            ):
                ids = r["active"]
                assert r["side"] == original["side"]
                assert len(ids) == 55 and ids[:28] == original["active"]
                assert not moves[:, ids[28:]].any()
                assert not moves[[0, 3 - key]][:, ids].any()
                assert (points[ids, 0] * r["side"] > 0).all()

        def historical(ids):
            live = index[ids]
            assert live.min() >= 0
            return prior[live]

        verify_orbital_records(crown, receipt, prior, moves)
        assert ("upper_glide" in crown) == ("upper_glide" in receipt)
        if "upper_glide" in crown:
            assert "lid_junction" in receipt
            for key, (plan, proof) in enumerate(
                zip(
                    crown["upper_glide"], receipt["upper_glide"]["panels"], strict=True
                ),
                1,
            ):
                ids = plan["active"]
                assert plan["side"] == proof["side"] == 2 * key - 3
                assert len(set(ids)) == len(ids) == 21 and not set(ids) & set(
                    crown["hard"]
                )
                assert ids == proof["active"] and not moves[[0, 3 - key]][:, ids].any()
                assert (moves[key, ids[:11], 2] < 0).all()
                assert not moves[key, ids[11:]].any()
                assert set(ids) <= set(crown["temple_arch"][key - 1]["active"])
        assert ("chin_shoulder" in crown) == ("chin_shoulder" in receipt)
        if "chin_shoulder" in crown:
            assert "upper_glide" in receipt
            panels = crown["chin_shoulder"]
            assert [r["side"] for r in panels] == [-1, 1]
            free = np.concatenate([r["active"] for r in panels])
            assert len(set(free)) == len(free) == 32 and not moves[1:, free].any()
            np.testing.assert_array_equal(
                np.sort(free), receipt["chin_shoulder"]["moved"]
            )
            assert not set(free).intersection(crown["hard"])
        assert ("wing_turn" in crown) == ("wing_turn" in receipt)
        if "wing_turn" in crown:
            assert "medial_fan" in receipt and "lower_arc" in receipt
            panels = crown["wing_turn"]["panels"]
            assert [r["side"] for r in panels] == [-1, 1]
            free = np.concatenate([r["active"] for r in panels])
            assert len(set(free)) == len(free) == 80 and not moves[1:, free].any()
            np.testing.assert_array_equal(np.sort(free), receipt["wing_turn"]["moved"])
            assert not set(free).intersection(crown["hard"])
        from malar_weave_audit import verify_weave_record

        prior_crown, prior_cells = verify_crossing_record(
            crown, receipt, faces, cells, points, moves
        )
        verify_weave_record(prior_crown, receipt, faces, prior_cells, moves)
        course = source["surface_bands"].get("cheek_course")
        assert (course is not None) == ("cheek_course" in receipt)
        if course is not None:
            assert "lid_sweep" in crown
            panels = receipt["cheek_course"]["panels"]
            for plan, row in zip(course, panels, strict=True):
                assert plan["side"] == row["side"]
                for key in ("inside", "active"):
                    assert sorted(historical(plan[key])) == sorted(row[key])
                assert not moves[1:, index[plan["active"]]].any()
        spacing = source["surface_bands"].get("jaw_spacing")
        assert (spacing is not None) == ("jaw_spacing" in receipt)
        if spacing is not None:
            assert course is not None
            panels = receipt["jaw_spacing"]["panels"]
            for plan, row in zip(spacing, panels, strict=True):
                assert plan["side"] == row["side"]
                for key in ("cuts", "front", "rear"):
                    np.testing.assert_array_equal(historical(plan[key]), row[key])
                np.testing.assert_array_equal(
                    np.sort(historical(plan["active"])), row["active"]
                )
                assert not moves[1:, index[plan["active"]]].any()
        for stage, parent in (
            ("upper_wing", "jaw_spacing"),
            ("lower_arc", "upper_wing"),
        ):
            charts = source["surface_bands"].get(stage)
            assert (charts is not None) == (stage in receipt)
            if charts is None:
                continue
            assert parent in receipt
            panels = receipt[stage]["panels"]
            for plan, row in zip(charts, panels, strict=True):
                assert plan["side"] == row["side"]
                for key in ("active", "inside", "grid"):
                    np.testing.assert_array_equal(historical(plan[key]), row[key])
                assert not moves[1:, index[plan["active"]]].any()
        if "lid_sweep" in crown:
            assert "jaw_bridge" in crown
            assert [r["side"] for r in crown["lid_sweep"]] == [-1, 1]
            assert [prior[r["active"]].tolist() for r in crown["lid_sweep"]] == receipt[
                "lid_sweep"
            ]["active"]
        if "jaw_bridge" in crown:
            assert "malar_step" in crown
            rows = crown["jaw_bridge"]
            assert [r["side"] for r in rows] == [-1, 1]
            assert (
                sorted(prior[i] for r in rows for i in r["inside"])
                == receipt["jaw_bridge"]["moved"]
            )
            for row in rows:
                np.testing.assert_array_equal(
                    index[row["source_inside"]], [*row["inside"], -1]
                )
                assert not moves[1:, row["inside"]].any()
        parent = before_jaw(receipt, prior)
        assert ("malar_step" in crown) == ("malar_step" in receipt)
        if "malar_step" in crown:
            assert "temple_return" in crown
            panels = crown["malar_step"]["panels"]
            assert [r["side"] for r in panels] == [-1, 1]
            added = [i for r in panels for i in r["inside"][-2:]]
            assert added == list(range(n - 4, n))
            np.testing.assert_array_equal(parent[added], receipt["malar_step"]["added"])
            assert not moves[:, added].any()
            for row in panels:
                used = np.isin(cells, row["inside"][-2:]).any(1)
                np.testing.assert_array_equal(cells[used], row["cells"])
            n -= 4
        assert ("temple_return" in crown) == ("temple_return" in receipt)
        if "temple_return" in crown:
            panels = crown["temple_return"]["panels"]
            assert [r["side"] for r in panels] == [-1, 1]
            added = [r["inside"][1] for r in panels]
            assert added == [n - 2, n - 1]
            np.testing.assert_array_equal(
                parent[added], receipt["temple_return"]["added"]
            )
            assert not moves[:, added].any()
            np.testing.assert_array_equal(
                prior_cells[-10:], np.vstack([r["cells"] for r in panels])
            )
            n -= 2
        np.testing.assert_array_equal(index[index >= 0], np.arange(n))
    paths, coupled = surface_network(cells.tolist(), set(crown["hard"]))
    assert len(paths) == crown["paths"] and len(coupled) == crown["coupled"]
    old = source["surface_bands"]

    # Do not silently interpret the dense planning records as final IDs.
    # This view exposes only the reindexed paths used by the wire plates.
    def remap(ids):
        rows = index[ids]
        assert rows.min() >= 0
        return rows.tolist()

    view = {
        "sleeves": [{"rails": remap(row["rails"])} for row in old["sleeves"]],
        "flanks": [{"nodes": remap(row["nodes"])} for row in old["flanks"]],
        "insets": [],
    }
    for inset in old["insets"]:
        if "orbit" not in inset:
            continue
        orbit = inset["orbit"]
        view["insets"].append(
            {
                "orbit": {
                    "strip": remap(orbit["strip"]),
                    "blink": {
                        "buffer": {"nodes": remap(orbit["blink"]["buffer"]["nodes"])}
                    },
                }
            }
        )
    rows = np.asarray([plan["rails"] for plan in view["sleeves"]])
    verify_roll_record(crown, receipt, paths, rows, points, moves)
    for row, side in zip(rows, ("-1", "1"), strict=True):
        np.testing.assert_array_equal(
            row, [x["ids"] for x in receipt["candidate"][side]]
        )
    return SimpleNamespace(
        source=source,
        points=points,
        faces=faces,
        cells=cells,
        moves=moves,
        rows=rows,
        hard=set(crown["hard"]),
        paths=np.asarray(paths),
        bands=view,
        folder=folder,
        sha256=sha,
    )


def channels(d, path):
    with np.load(path.with_suffix(".npz")) as mesh:
        d.tags = mesh["new_regions"]
    xyz, tri, normals, _, uv = primitive(d.folder / "semantic_face_export.glb")
    assert len(uv) == 3
    d.channels = np.column_stack((xyz, *uv))[tri]
    d.light = normals[tri]


def crown_plate(before, after, output):
    panels = []
    for name, spec in [
        ("正面", (0, 0, 0.53, 0.18, 0.268)),
        ("侧前方", (-36, 10, 0.51, -0.01, 0.26)),
    ]:
        for label, d in [("高密", before), ("减线", after)]:
            panels.append(
                (
                    name + "  /  " + label,
                    draw_surface(d.points, d.faces, d.cells, spec, 650),
                )
            )
    sheet(
        panels,
        2,
        "静态前额  /  从眉上到发际",
        "同一机位；只描有配格证据的边。保留中线和上下沿，收束三角只在两端。",
    ).save(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in (
        "dense_report",
        "dense_dir",
        "compact_report",
        "compact_dir",
        "reference",
        "output",
    ):
        parser.add_argument(key, type=Path)
    parser.add_argument("--plate", type=Path)
    parser.add_argument("--overview", nargs=2, type=Path, metavar=("TRACE", "DIR"))
    args = parser.parse_args()
    a, b = (
        load_export(args.dense_report, args.dense_dir),
        load_sparse(args.compact_report, args.compact_dir),
    )
    receipt = json.loads(args.compact_report.read_bytes())
    assert receipt["sha256"] == [a.sha256, b.sha256]
    channels(a, args.dense_report)
    channels(b, args.compact_report)
    with np.load(args.compact_report.with_suffix(".npz")) as saved:
        inv = np.flatnonzero(saved["source_to_final"] >= 0)
    plans = b.source["surface_crown"]["panels"]
    panels = [compare_sector(a, b, row, inv)[2] for row in plans]
    left, right = [b.points[np.array(r["rails"])[:, 1:-1]] for r in plans]
    np.testing.assert_array_equal(left * [-1, 1, 1], right)
    xyz, tri = primitive(args.reference)[:2]
    ref = xyz * (np.ptp(a.points[:, 2]) / np.ptp(xyz[:, 2]))
    ref[:, 2] += a.points[:, 2].min() - ref[:, 2].min()
    result = {
        "sha256": receipt["sha256"],
        "panels": panels,
        "reference_sections": [
            sections(SimpleNamespace(points=ref, faces=tri), side) for side in (-1, 1)
        ],
        "mixed_keys": check_mixed_keys(b.points, b.moves, b.cells),
    }
    if args.plate:
        crown_plate(a, b, args.plate)
    if args.overview:
        write_plates(args.overview[0], a, b, args.overview[1])
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    print("CROWN_GEOMETRY", b.sha256, panels[0]["after"])


if __name__ == "__main__":
    main()
