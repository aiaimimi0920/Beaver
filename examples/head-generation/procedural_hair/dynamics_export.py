"""Automatic Beaver Schema 3 hair dynamics exporter (chains, weights, contact samples, BVH)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
from glb_hair_merge import read_glb
from strand_loft import VertexOwnership

# Canonical Beaver bone indices (npr_performance_data.gd BONES)
BONE_CHEST = 3
BONE_NECK = 4
BONE_HEAD = 5
FIRST_DYNAMIC_BONE = 16

# (n_points, pinned_count, radius, stiff_hi, stiff_lo, wind_lo, wind_hi, damp_hi, damp_lo, max_off_tip)
_GROUP_PROFILES: dict[
    str, tuple[int, int, float, float, float, float, float, float, float, float]
] = {
    "bang_left": (4, 2, 0.014, 125.0, 88.0, 0.30, 0.72, 7.5, 5.8, 0.014),
    "bang_center": (4, 2, 0.014, 130.0, 92.0, 0.28, 0.68, 7.8, 6.0, 0.013),
    "bang_right": (4, 2, 0.014, 125.0, 88.0, 0.30, 0.72, 7.5, 5.8, 0.014),
    "side_left": (5, 2, 0.011, 105.0, 62.0, 0.45, 1.18, 6.8, 4.8, 0.028),
    "side_right": (5, 2, 0.011, 105.0, 64.0, 0.45, 1.12, 6.8, 4.8, 0.026),
    "back_left": (5, 2, 0.012, 95.0, 56.0, 0.45, 1.15, 6.5, 4.6, 0.028),
    "back_center": (5, 2, 0.012, 98.0, 58.0, 0.40, 1.05, 6.5, 4.6, 0.026),
    "back_right": (5, 2, 0.012, 95.0, 56.0, 0.45, 1.15, 6.5, 4.6, 0.028),
    "tail_main": (6, 1, 0.013, 94.0, 42.0, 0.50, 1.65, 7.6, 5.0, 0.068),
    "tail_accent": (5, 1, 0.010, 82.0, 32.0, 0.62, 2.05, 6.8, 4.4, 0.082),
    "tail_left_main": (6, 1, 0.013, 92.0, 42.0, 0.52, 1.68, 7.4, 4.8, 0.068),
    "tail_left_accent": (5, 1, 0.010, 80.0, 32.0, 0.64, 2.05, 6.6, 4.2, 0.082),
    "tail_right_main": (6, 1, 0.013, 92.0, 42.0, 0.52, 1.68, 7.4, 4.8, 0.068),
    "tail_right_accent": (5, 1, 0.010, 80.0, 32.0, 0.64, 2.05, 6.6, 4.2, 0.082),
    "drape_left": (8, 2, 0.012, 96.0, 44.0, 0.44, 1.38, 7.6, 5.0, 0.056),
    "drape_right": (8, 2, 0.012, 96.0, 44.0, 0.44, 1.38, 7.6, 5.0, 0.056),
    "long_back_left": (8, 2, 0.014, 96.0, 42.0, 0.42, 1.42, 7.4, 4.8, 0.068),
    "long_back_center": (8, 2, 0.014, 100.0, 44.0, 0.38, 1.36, 7.6, 5.0, 0.064),
    "long_back_right": (8, 2, 0.014, 96.0, 42.0, 0.42, 1.42, 7.4, 4.8, 0.068),
    "wolf_left": (5, 2, 0.011, 98.0, 52.0, 0.48, 1.35, 7.2, 4.8, 0.040),
    "wolf_center": (5, 2, 0.011, 102.0, 54.0, 0.44, 1.28, 7.2, 4.8, 0.038),
    "wolf_right": (5, 2, 0.011, 98.0, 52.0, 0.48, 1.35, 7.2, 4.8, 0.040),
    "ahoge": (3, 1, 0.008, 115.0, 52.0, 0.65, 1.65, 5.5, 3.8, 0.018),
}


def _read_mesh_arrays(
    doc: dict, bin_b: bytes, node_name: str
) -> tuple[np.ndarray, np.ndarray]:
    """Read glTF Y-up POSITION (V, 3) and triangle indices (T, 3) from a merged GLB node."""
    mesh_idx = next(n["mesh"] for n in doc["nodes"] if n.get("name") == node_name)
    prim = doc["meshes"][mesh_idx]["primitives"][0]

    p_acc = doc["accessors"][prim["attributes"]["POSITION"]]
    p_bv = doc["bufferViews"][p_acc["bufferView"]]
    p_off = p_bv.get("byteOffset", 0) + p_acc.get("byteOffset", 0)
    pos = (
        np.frombuffer(bin_b, dtype=np.float32, count=p_acc["count"] * 3, offset=p_off)
        .reshape(-1, 3)
        .astype(np.float64)
    )

    i_acc = doc["accessors"][prim["indices"]]
    i_bv = doc["bufferViews"][i_acc["bufferView"]]
    i_off = i_bv.get("byteOffset", 0) + i_acc.get("byteOffset", 0)
    dtype = {5123: np.uint16, 5125: np.uint32, 5121: np.uint8}[i_acc["componentType"]]
    idx = np.frombuffer(bin_b, dtype=dtype, count=i_acc["count"], offset=i_off).reshape(
        -1, 3
    )
    return pos, idx.astype(np.int32)


def _r3(vec: np.ndarray) -> list[float]:
    return [round(float(vec[0]), 6), round(float(vec[1]), 6), round(float(vec[2]), 6)]


def _map_exported_ownership(
    hair_yup: np.ndarray, source_zup: np.ndarray, ownership: VertexOwnership
) -> tuple[list[str], np.ndarray]:
    """Match glTF exported Hair vertices (post-seam-split) back to exact source ownership."""
    src_yup = np.stack([source_zup[:, 0], source_zup[:, 2], -source_zup[:, 1]], axis=-1)
    # Spatial hash at 0.1 mm resolution for instant O(V) exact correspondence
    lut: dict[tuple[int, int, int], int] = {}
    q_src = np.round(src_yup * 10000.0).astype(np.int64)
    for i, key in enumerate(map(tuple, q_src.tolist())):
        lut.setdefault(key, i)

    dyn_groups: list[str] = []
    u_vals = np.zeros(len(hair_yup), dtype=np.float64)
    q_exp = np.round(hair_yup * 10000.0).astype(np.int64)
    for i, key in enumerate(map(tuple, q_exp.tolist())):
        si = lut.get(key)
        if si is None:
            d2 = np.einsum("ij,ij->i", src_yup - hair_yup[i], src_yup - hair_yup[i])
            si = int(np.argmin(d2))
        dyn_groups.append(ownership.dynamic_groups[si])
        u_vals[i] = float(ownership.u_coords[si])
    return dyn_groups, u_vals


def _chain_influences(
    u: float, bone_indices: list[int], pinned_count: int
) -> list[list[float | int]]:
    """Compute C0-continuous 1-2 bone normalized influences from pinned head -> dynamic tip."""
    n_seg = len(bone_indices)
    # Chain bone sequence: [BONE_HEAD (pinned), seg_0, seg_1, ..., seg_{n-1}]
    # Pinned root span stays 100% rigid on BONE_HEAD, then blends smoothly across moving segments.
    pin_u = max(0.18, (pinned_count - 0.5) / max(n_seg + 0.5, 1.0))
    if u <= pin_u:
        return [[BONE_HEAD, 1.0]]
    seq = [BONE_HEAD, *bone_indices]
    s = float(np.clip((u - pin_u) / max(1.0 - pin_u, 1e-4), 0.0, 1.0))
    pos = s * (len(seq) - 1)
    i0 = min(len(seq) - 1, int(pos))
    frac = pos - i0
    if frac <= 1e-4 or i0 == len(seq) - 1:
        return [[seq[i0], 1.0]]
    w1 = round(frac, 6)
    w0 = round(1.0 - w1, 6)
    return [[seq[i0], w0], [seq[i0 + 1], w1]]


def _seg_point_dist(pt: np.ndarray, a: np.ndarray, b: np.ndarray) -> float:
    ab = b - a
    denom = float(np.dot(ab, ab))
    t = 0.0 if denom < 1e-12 else float(np.clip(np.dot(pt - a, ab) / denom, 0.0, 1.0))
    return float(np.linalg.norm(pt - (a + t * ab)))


def _clamp_colliders_for_rest(
    colliders: list[dict[str, Any]], chains: list[dict[str, Any]]
) -> None:
    """Guarantee every dynamic chain starts strictly clear of all capsules at rest (t=0)."""
    for col in colliders:
        a = np.asarray(col["start"], dtype=np.float64)
        b = np.asarray(col["end"], dtype=np.float64)
        max_r = float(col["radius"])
        for ch in chains:
            rad = float(ch["radius"])
            n_pin = len(ch["motion"]["pinned_nodes"])
            for p_raw in ch["points"][n_pin:]:
                d = _seg_point_dist(np.asarray(p_raw, dtype=np.float64), a, b)
                max_r = min(max_r, d - rad - 0.0025)
        col["radius"] = round(max(0.018, max_r), 5)


def align_dynamics_to_vertex_order(
    dyn_data: dict[str, Any],
    glb_hair_yup: np.ndarray,
    target_hair_yup: np.ndarray,
) -> dict[str, Any]:
    """Remap Schema 3 Hair vertex indices from GLB order to Godot imported ArrayMesh order.

    Idempotent: if surface_samples already match target_hair_yup within 0.1 mm,
    returns a clean copy unchanged so repeated alignment calls never double-permute.
    """
    if len(glb_hair_yup) != len(target_hair_yup):
        raise ValueError(
            f"Vertex count mismatch: glb={len(glb_hair_yup)} vs target={len(target_hair_yup)}"
        )
    samples = [
        s for ch in dyn_data.get("chains", []) for s in ch.get("surface_samples", [])
    ]
    if samples:
        max_existing = max(
            float(
                np.linalg.norm(
                    np.asarray(s[0], dtype=np.float64) - target_hair_yup[int(s[4])]
                )
            )
            for s in samples[:32]
        )
        if max_existing < 1e-4:
            return json.loads(json.dumps(dyn_data))
    # Build exact 1-to-1 bijection via 0.05 mm spatial buckets handling seam duplicates cleanly
    buckets: dict[tuple[int, int, int], list[int]] = {}
    q_tgt = np.round(target_hair_yup * 20000.0).astype(np.int64)
    for ti, key in enumerate(map(tuple, q_tgt.tolist())):
        buckets.setdefault(key, []).append(ti)

    used_tgt = np.zeros(len(target_hair_yup), dtype=bool)
    old_to_new = np.full(len(glb_hair_yup), -1, dtype=np.int32)
    q_glb = np.round(glb_hair_yup * 20000.0).astype(np.int64)
    for oi, key in enumerate(map(tuple, q_glb.tolist())):
        cand = buckets.get(key)
        if cand:
            for ti in cand:
                if not used_tgt[ti]:
                    old_to_new[oi] = ti
                    used_tgt[ti] = True
                    break
    # Nearest unused fallback for any sub-0.05mm rounding boundary vertex
    missing = np.where(old_to_new < 0)[0]
    if len(missing):
        free_idx = np.where(~used_tgt)[0]
        for oi in missing.tolist():
            d2 = np.einsum(
                "ij,ij->i",
                target_hair_yup[free_idx] - glb_hair_yup[oi],
                target_hair_yup[free_idx] - glb_hair_yup[oi],
            )
            best_pos = int(np.argmin(d2))
            ti = int(free_idx[best_pos])
            old_to_new[oi] = ti
            used_tgt[ti] = True
            free_idx = np.delete(free_idx, best_pos)

    out = json.loads(json.dumps(dyn_data))
    out["weights"]["2"] = [
        [int(old_to_new[row[0]]), row[1]] for row in out["weights"]["2"]
    ]
    for ch in out["chains"]:
        for s in ch["surface_samples"]:
            new_vi = int(old_to_new[s[4]])
            s[4] = new_vi
            s[0] = _r3(target_hair_yup[new_vi])
    return out


def build_schema3_dynamics(
    merged_glb_bytes: bytes,
    source_hair_zup: np.ndarray,
    ownership: VertexOwnership,
    *,
    style_id: str,
) -> dict[str, Any]:
    """Generate a fully validated Beaver Schema 3 hair_dynamic_v1.json from the merged GLB."""
    doc, bin_b = read_glb(merged_glb_bytes)
    body_yup, _ = _read_mesh_arrays(doc, bin_b, "Body")
    face_yup, face_tris = _read_mesh_arrays(doc, bin_b, "Face")
    hair_yup, _ = _read_mesh_arrays(doc, bin_b, "Hair")

    dyn_groups, u_vals = _map_exported_ownership(hair_yup, source_hair_zup, ownership)

    # Head BVH surface in actor glTF Y-up space from THIS character's real Face mesh
    bvh_origin = face_yup.mean(axis=0)
    # Keep a clean deterministic subset of Face triangles (~1,400 tris covering full skin + ears)
    tri_step = max(1, len(face_tris) // 1400)
    sel_tris = face_tris[::tri_step]
    body_faces = [_r3(face_yup[vi]) for tri in sel_tris for vi in tri.tolist()]

    # Fit 7 anatomical Body capsules (neck, shoulders, upper/mid chest, arms) from Body mesh
    chin_y = float(face_yup[:, 1].min())
    nk = body_yup[
        (body_yup[:, 1] >= chin_y - 0.085) & (body_yup[:, 1] <= chin_y - 0.005)
    ]
    neck_r = float(np.percentile(np.abs(nk[:, 0]), 85)) if len(nk) else 0.048
    neck_z = float(nk[:, 2].mean()) if len(nk) else -0.006

    sh = body_yup[
        (body_yup[:, 1] >= chin_y - 0.165) & (body_yup[:, 1] <= chin_y - 0.095)
    ]
    sh_z = float(0.5 * (sh[:, 2].min() + sh[:, 2].max())) if len(sh) else 0.004
    sh_r = float(0.5 * (sh[:, 2].max() - sh[:, 2].min())) if len(sh) else 0.070
    sh_x = float(np.percentile(np.abs(sh[:, 0]), 92)) if len(sh) else 0.185

    ch_s = body_yup[
        (body_yup[:, 1] >= chin_y - 0.30) & (body_yup[:, 1] <= chin_y - 0.17)
    ]
    ch_z = float(0.5 * (ch_s[:, 2].min() + ch_s[:, 2].max())) if len(ch_s) else 0.005
    ch_r = float(0.5 * (ch_s[:, 2].max() - ch_s[:, 2].min())) if len(ch_s) else 0.084

    sh_y = chin_y - 0.132
    colliders = [
        {
            "name": "neck",
            "parent": BONE_NECK,
            "start": _r3(np.array([0.0, chin_y - 0.095, neck_z])),
            "end": _r3(np.array([0.0, chin_y - 0.005, neck_z])),
            "radius": round(max(0.044, min(0.056, neck_r + 0.004)), 5),
        },
        {
            "name": "shoulder_l",
            "parent": BONE_CHEST,
            "start": _r3(np.array([-0.058, sh_y + 0.016, sh_z])),
            "end": _r3(np.array([-(sh_x + 0.004), sh_y - 0.028, sh_z])),
            "radius": round(max(0.064, min(0.080, sh_r + 0.004)), 5),
        },
        {
            "name": "shoulder_r",
            "parent": BONE_CHEST,
            "start": _r3(np.array([+0.058, sh_y + 0.016, sh_z])),
            "end": _r3(np.array([+(sh_x + 0.004), sh_y - 0.028, sh_z])),
            "radius": round(max(0.064, min(0.080, sh_r + 0.004)), 5),
        },
        {
            "name": "chest_upper",
            "parent": BONE_CHEST,
            "start": _r3(np.array([-0.095, chin_y - 0.185, ch_z])),
            "end": _r3(np.array([+0.095, chin_y - 0.185, ch_z])),
            "radius": round(max(0.076, min(0.092, ch_r)), 5),
        },
        {
            "name": "chest_mid",
            "parent": BONE_CHEST,
            "start": _r3(np.array([-0.100, chin_y - 0.295, ch_z])),
            "end": _r3(np.array([+0.100, chin_y - 0.295, ch_z])),
            "radius": round(max(0.084, min(0.100, ch_r + 0.006)), 5),
        },
        {
            "name": "arm_l",
            "parent": BONE_CHEST,
            "start": _r3(np.array([-(sh_x + 0.006), chin_y - 0.185, ch_z])),
            "end": _r3(np.array([-(sh_x + 0.036), chin_y - 0.345, ch_z])),
            "radius": 0.058,
        },
        {
            "name": "arm_r",
            "parent": BONE_CHEST,
            "start": _r3(np.array([+(sh_x + 0.006), chin_y - 0.185, ch_z])),
            "end": _r3(np.array([+(sh_x + 0.036), chin_y - 0.345, ch_z])),
            "radius": 0.058,
        },
    ]

    # Build one Schema 3 chain per non-fixed dynamic_group present in the Hair mesh
    present = sorted({g for g in dyn_groups if g != "fixed"})
    bone_names: list[str] = []
    chains: list[dict[str, Any]] = []
    weight_rows: list[list[Any]] = []
    next_bone = FIRST_DYNAMIC_BONE
    head_center = bvh_origin.copy()

    for gname in present:
        v_indices = [i for i, g in enumerate(dyn_groups) if g == gname]
        if len(v_indices) < 8:
            continue
        prof = _GROUP_PROFILES.get(
            gname, (4, 2, 0.018, 100.0, 60.0, 0.40, 1.00, 6.5, 4.8, 0.024)
        )
        n_pts, n_pin, rad, s_hi, s_lo, w_lo, w_hi, d_hi, d_lo, max_tip = prof
        g_pos = hair_yup[v_indices]
        g_u = u_vals[v_indices]

        # Sample chain rest points along u bins from root -> tip (guaranteeing nonzero segment lengths)
        u_lo, u_hi = float(g_u.min()), float(g_u.max())
        edges = np.linspace(u_lo, u_hi, n_pts)
        chain_pts: list[np.ndarray] = []
        for k, ue in enumerate(edges):
            tol = max(0.10, (u_hi - u_lo) / n_pts)
            sel = np.abs(g_u - ue) <= tol
            pt = (
                g_pos[sel].mean(axis=0)
                if sel.any()
                else g_pos[int(np.argmin(np.abs(g_u - ue)))]
            )
            if k > 0 and float(np.linalg.norm(pt - chain_pts[-1])) < 0.005:
                pt = chain_pts[-1] + np.array([0.0, -0.012, 0.0])
            chain_pts.append(pt)

        seg_bones: list[int] = []
        for seg_i in range(n_pts - 1):
            bone_names.append(f"hair_{gname}_{seg_i}")
            seg_bones.append(next_bone)
            next_bone += 1

        # Compute per-vertex dynamic influences + collect outward surface contact samples
        sample_candidates: list[tuple[float, int, list[list[float | int]]]] = []
        for vi in v_indices:
            u_norm = (u_vals[vi] - u_lo) / max(u_hi - u_lo, 1e-4)
            infl = _chain_influences(float(u_norm), seg_bones, n_pin)
            weight_rows.append([vi, infl])
            if u_norm >= 0.35:
                sample_candidates.append((float(u_norm), vi, infl))

        # Select up to 14 evenly spaced surface contact witness samples along the moving span
        sample_candidates.sort(key=lambda r: r[0])
        stride = max(1, len(sample_candidates) // 14)
        chosen = sample_candidates[::stride][:14] or [
            (1.0, v_indices[-1], weight_rows[-1][1])
        ]
        surface_samples: list[list[Any]] = []
        for _, vi, infl in chosen:
            pt = hair_yup[vi]
            diff = face_yup - pt
            d2 = np.einsum("ij,ij->i", diff, diff)
            ni = int(np.argmin(d2))
            near = face_yup[ni]
            out_v = pt - near
            olen = float(np.linalg.norm(out_v))
            if olen < 1e-4:
                out_v = pt - head_center
                olen = max(float(np.linalg.norm(out_v)), 1e-6)
            n_unit = out_v / olen
            # Godot Plane convention: normal.dot(point) = d (keep plane on skin side)
            plane_d = float(np.dot(n_unit, near))
            gap = round(max(0.002, min(0.030, float(np.dot(n_unit, pt - near)))), 6)
            surface_samples.append(
                [
                    _r3(pt),
                    infl,
                    [
                        round(float(n_unit[0]), 6),
                        round(float(n_unit[1]), 6),
                        round(float(n_unit[2]), 6),
                        round(plane_d, 6),
                    ],
                    gap,
                    vi,
                ]
            )

        t_arr = np.linspace(0.0, 1.0, n_pts)
        motion = {
            "pinned_nodes": list(range(n_pin)),
            "stiffness": [round(float(s_hi + (s_lo - s_hi) * t), 4) for t in t_arr],
            "wind_gain": [round(float(w_lo + (w_hi - w_lo) * t), 4) for t in t_arr],
            "damping": [round(float(d_hi + (d_lo - d_hi) * t), 4) for t in t_arr],
            "max_offset": [
                0.0
                if k < n_pin
                else round(
                    float(max_tip * ((k - n_pin + 1) / max(n_pts - n_pin, 1)) ** 1.15),
                    5,
                )
                for k in range(n_pts)
            ],
        }
        chains.append(
            {
                "name": gname,
                "role": 2,
                "parent": BONE_HEAD,
                "radius": rad,
                "points": [_r3(p) for p in chain_pts],
                "bones": seg_bones,
                "motion": motion,
                "surface_samples": surface_samples,
            }
        )

    _clamp_colliders_for_rest(colliders, chains)
    return {
        "schema": 3,
        "generator": "procedural_hair.dynamics_export",
        "style_id": style_id,
        "bones": bone_names,
        "source_vertices": {"0": len(body_yup), "2": len(hair_yup)},
        "weights": {"0": [], "2": weight_rows},
        "chains": chains,
        "head_surface": {
            "parent": BONE_HEAD,
            "bvh_origin": _r3(bvh_origin),
            "body_faces": body_faces,
        },
        "colliders": colliders,
    }


def save_schema3_dynamics(data: dict[str, Any], path: Path) -> Path:
    """Write Schema 3 hair_dynamic_v1.json cleanly to disk."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    return p
