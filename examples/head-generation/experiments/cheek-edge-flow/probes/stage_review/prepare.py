"""Stage a new local review, binding wire overlays to the exact GLB and index order."""

import argparse
import base64
import hashlib
import json
import shutil
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1])]
from pinna_audit import aligned_guide, ear_mask, guide_sectors
from quad_flow_audit import check_cells
from quad_hypotheses import ensemble, incidence
from ribbon_glb import primitive


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wire_mask(faces, cells, changed=(), *, raw=None, ears=None):
    """Bits 0..2: edges. Bits 3..5: support vertices. Bit 6: whole ear triangle."""
    check_cells(faces, cells)
    edges = incidence(cells)
    # Godot GLTFDocument reverses winding. Do not join seams by proximity.
    triangles = faces[:, [0, 2, 1]]
    marks = np.isin(triangles, changed)
    codes = np.zeros(len(faces), dtype=np.uint8)
    for i in range(3):
        pairs = triangles[:, [(i + 1) % 3, (i + 2) % 3]]
        visible = [tuple(sorted(pair)) in edges for pair in pairs]
        codes |= np.asarray(visible, np.uint8) << i
        codes |= marks[:, i].astype(np.uint8) << (3 + i)
    if raw is not None:
        # Older ears have no recorded cages. Use the actual triangles only
        # on that sector; never present a guessed diagonal as an authored edge.
        if raw.shape != codes.shape or raw.dtype != bool:
            raise ValueError("Invalid raw triangle selector")
        codes[raw] |= 7
    if ears is not None:
        if (
            ears.shape != codes.shape
            or ears.dtype != bool
            or not ears.any()
            or ears.all()
        ):
            raise ValueError("Invalid ear triangle selector")
        codes[ears] |= 64
    return base64.b64encode(codes).decode("ascii")


def model_entry(
    file, path, triangles, faces, cells, changed=(), *, raw=None, ears=None
):
    order = triangles[:, [0, 2, 1]].astype("<i4").tobytes()
    return {
        "path": path,
        "sha": digest(file),
        "index_sha": hashlib.sha256(order).hexdigest(),
        "quads": len(cells),
        "mask": wire_mask(faces, cells, changed, raw=raw, ears=ears),
    }


def reference_entry(path, frame=None):
    points, faces, _, poses, _ = primitive(path)
    if poses or points.shape != (3748, 3) or faces.shape != (4210, 3):
        raise ValueError("Expected the local neutral reference face")
    # Same candidate set as the quad atlas. These are hypotheses, not a cage.
    candidates = list(ensemble(points, faces.astype(int)))[3]
    ears = None
    if frame is not None:
        guide = aligned_guide(frame, points)
        ears = guide_sectors(guide, faces, -1) | guide_sectors(guide, faces, 1)
    return model_entry(path, path.as_posix(), faces, faces, candidates, ears=ears)


def read_export(root, tag):
    folder = Path("assets/aster") / ("general_face_eyes_combo" + tag)
    source = root / tag / folder
    file = source / "semantic_face_export.glb"
    report = root / (tag + "-crown.json")
    if json.loads(report.read_bytes())["sha256"][1] != digest(file):
        raise ValueError("Mismatched crown report: " + tag)
    p, t, _, morphs, _ = primitive(file)
    if list(morphs) != ["MouthOpen", "blink.L", "blink.R"]:
        raise ValueError("Unexpected facial morphs")
    with np.load(report.with_suffix(".npz")) as snapshot:
        xyz, faces, cells = (snapshot[k] for k in ("new", "new_faces", "new_cells"))
    np.testing.assert_array_equal(xyz[faces], p[t] * 1000)
    # Undo the export's split normals using the proven face-corner mapping.
    ids, first = np.unique(faces, return_index=True)
    np.testing.assert_array_equal(ids, np.arange(len(xyz)))
    moves = np.stack([move[t] for move, _ in morphs.values()]) * 1000
    keys = moves.reshape(3, -1, 3)[:, first]
    np.testing.assert_array_equal(keys[:, faces], moves)
    baked = root / "npr" / folder
    sha = digest(source / "aster_head.glb")
    receipt = json.loads((baked / "sdf/bake_report.json").read_bytes())
    if not sha == digest(baked / "aster_head.glb") == receipt["geometry_sha256"]:
        raise ValueError("Wrong NPR geometry: " + tag)
    return file, folder, t, faces, cells, xyz, keys


def compared(a, b):
    for i in (3, 4):
        np.testing.assert_array_equal(a[i], b[i])
    rest, motions = a[5] - b[5], a[6] - b[6]
    changed = np.flatnonzero(rest.any(axis=1))
    if motions[0].any() or np.any(motions[:, ~rest.any(axis=1)]) or not len(changed):
        raise ValueError("Expected a localized blink pair with an unchanged mouth")
    delta = motions[1:, changed].sum(axis=0)
    weight = np.arange(101)[:, None, None] / 100
    peaks = np.linalg.norm(rest[changed] + weight * delta, axis=2).max(axis=1)
    # Squared distance for a simultaneous blink: |r + t*d|². Only emit
    # the three scalars for changed corners, ordered as in GLTFDocument.
    r = rest[changed]
    coeff = np.stack((r * r, 2 * r * delta, delta * delta), axis=1).sum(axis=2)
    corners = a[3][:, [0, 2, 1]]
    ids = corners[np.isin(corners, changed)]
    field = coeff[np.searchsorted(changed, ids)].astype("<f4")
    return changed, peaks.tolist(), base64.b64encode(field.tobytes()).decode("ascii")


def comparison_audit(receipt, pair):
    """Select one exact (earlier, current) GLB pair for both viewport and light."""
    if receipt.get("sha256") == pair:
        return receipt
    for stage in ("taper", "caps", "lobe"):
        local = receipt.get(stage, {})
        if (
            local.get("sha256") == pair
            and receipt["sha256"][1] == pair[1]
            and receipt["ribbon_review"]["focus"]
            == local["ribbon_review"]["focus"]
            == "pinna"
        ):
            return local
    raise ValueError("The ribbon audit belongs to a different comparison")


def comparison(files, receipt):
    a, b = files
    pinna = receipt.get("ribbon_review", {}).get("focus") == "pinna"
    if not pinna and np.array_equal(a[3], b[3]) and np.array_equal(a[4], b[4]):
        return compared(a, b)

    # A recycled slot has no point-to-point displacement. Show the audited
    # support on the latest surface only, never a fake zero or a distance
    # between vertices that just happen to have the same number.
    audit = comparison_audit(receipt, [digest(b[0]), digest(a[0])])
    ids = np.asarray(audit.get("ribbon_review", {}).get("support", []))
    if (
        ids.ndim != 1
        or ids.dtype.kind not in "iu"
        or not len(ids)
        or not np.array_equal(ids, np.unique(ids))
        or ids.min() < 0
        or ids.max() >= len(a[5])
    ):
        raise ValueError("Invalid audited ribbon support")
    if audit is not receipt:
        for i in (3, 4, 6):
            np.testing.assert_array_equal(a[i], b[i])
        if not np.array_equal(ids, np.flatnonzero((a[5] != b[5]).any(1))):
            raise ValueError("Pinna support differs from the exported positions")
    elif "projection" in audit:
        n = len(b[5])
        np.testing.assert_array_equal(a[3][: len(b[3])], b[3])
        np.testing.assert_array_equal(a[6][:, :n], b[6])
        if len(a[5]) != n + 8 or a[6][:, n:].any():
            raise ValueError("Expected eight new static cheek points")
        altered = np.flatnonzero((a[5][:n] != b[5]).any(1))
        np.testing.assert_array_equal(ids, np.r_[altered, np.arange(n, len(a[5]))])
    return ids, [], None


def raw_ear_faces(faces, cells, regions):
    """Only fall back to raw triangles for a genuinely pre-chart ear."""
    ear = ear_mask(regions, -1) | ear_mask(regions, 1)
    if ear.shape != (len(faces),) or not ear.any():
        raise ValueError("Expected the audited ear sectors")
    grids = cells[np.isin(cells, np.unique(faces[ear])).all(1)]
    if not len(grids):
        return ear
    if check_cells(faces[ear], grids):
        raise ValueError("Incomplete ear chart")
    return None


def bundle(root, target, reference, tags):
    files = [read_export(root, tag) for tag in tags]
    receipt = json.loads((root / (tags[0] + "-crown.json")).read_bytes())
    changed, peaks, field = comparison(files, receipt)
    focus = receipt.get("ribbon_review", {}).get("focus") if field is None else None
    pinna = focus == "pinna"
    pair = [digest(files[1][0]), digest(files[0][0])]
    contour = pinna and "projection" in receipt and receipt["sha256"] == pair
    silver = reference_entry(reference, files[0][5] if contour else None)
    models = []
    target.mkdir()
    data = target / "faces"
    data.mkdir()
    (data / ".gdignore").touch()
    npr = root / "npr"
    for tag, export in zip(tags, files, strict=True):
        file, folder, t, faces, cells = export[:5]
        support = () if models else changed
        raw = ears = None
        if pinna:
            with np.load(root / (tag + "-crown.npz")) as snapshot:
                regions = snapshot["new_regions"]
            raw = raw_ear_faces(faces, cells, regions)
            if contour:
                # The new bridge belongs to the cheek, even at welded corners.
                ears = ear_mask(regions, -1) | ear_mask(regions, 1)
                if ears.sum() != 860:
                    raise ValueError("Missing or extra ear faces: " + tag)
            if not models and raw is not None:
                raise ValueError("Missing new ear chart")
        entry = model_entry(
            file,
            f"res://faces/{tag}.glb",
            t,
            faces,
            cells,
            support,
            raw=raw,
            ears=ears,
        )
        if pinna:
            entry["ear_edges"] = "triangles" if raw is not None else "quads"
        entry["definition"] = f"res://{folder.as_posix()}/aster_definition.tres"
        entry["tag"] = tag
        if not models and field is not None:
            entry["field"] = field
            entry["scale_mm"] = max(peaks)
        models.append(entry)
        shutil.copyfile(file, data / (tag + ".glb"))
        dest = target / folder
        (dest / "sdf").mkdir(parents=True)
        for name in (
            "aster_definition.tres",
            "aster_head.glb",
            "sdf/face_sdf360.png",
            "face_base.png",
            "face_ilm.png",
            "face_map.png",
            "hair_base.png",
            "hair_ilm.png",
        ):
            shutil.copyfile(npr / folder / name, dest / name)
    # Only the existing local runtime, shared ramps and our two baked assets.
    addon = Path("addons/npr_character_frame")
    shutil.copytree(
        npr / addon,
        target / addon,
        ignore=shutil.ignore_patterns(
            "docs", "examples", "*.uid", "*.import", "__pycache__"
        ),
    )
    textures = Path("assets/aster/textures")
    (target / textures).mkdir()
    for path in (npr / textures).glob("*.png"):
        shutil.copyfile(path, target / textures / path.name)
    config = (npr / "project.godot").read_text(encoding="utf-8")
    config = config.replace(
        'config/name="Beaver Anime Face Acceptance"',
        'config/name="Beaver Face Review"\nrun/main_scene="res://review.tscn"',
    )
    if 'run/main_scene="res://review.tscn"' not in config:
        raise ValueError("Expected the isolated head review project")
    (target / "project.godot").write_bytes(config.encode())
    for name in ("*.gd", "*.gdshader", "*.tscn"):
        for path in HERE.glob(name):
            shutil.copyfile(path, target / path.name)
    taper = contour or (pinna and receipt.get("taper", {}).get("sha256") == pair)
    manifest = {
        "models": [*models, silver],
        "peaks": peaks,
        "count": len(changed),
        "comparison": "support" if field is None else "distance",
        "mentum": focus == "mentum",
        "pinna": pinna,
        "lobe": pinna and receipt.get("lobe", {}).get("sha256") == pair,
        "caps": taper or (pinna and receipt.get("caps", {}).get("sha256") == pair),
        "taper": taper,
        "contour": contour,
    }
    (data / "review.json").write_bytes(
        json.dumps(manifest, ensure_ascii=False, allow_nan=False).encode()
    )
    print(
        "REVIEW_INPUTS",
        [m["quads"] for m in manifest["models"]],
        len(changed),
        manifest["comparison"],
        peaks[::100],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "reference", "target"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--tags", nargs=2, default=("bands155", "bands153"))
    args = parser.parse_args()
    if any(not (s.startswith("bands") and s[5:].isdecimal()) for s in args.tags):
        parser.error("Use two bandsNNN tags, latest first")
    bundle(
        args.root.resolve(), args.target.resolve(), args.reference.resolve(), args.tags
    )
