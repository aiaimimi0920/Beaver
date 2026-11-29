"""World-coordinate crease and adjacent-authoring-face audit (ID-independent)."""

import math
import random

from metrics import _face_geom


def _pt_mm(v) -> tuple:
    return (round(v[0] * 1e3, 4), round((-v[1]) * 1e3, 4), round(v[2] * 1e3, 4))


def _quant_pt(v, step_mm: float = 0.02) -> tuple:
    return (
        round(v[0] * 1e3 / step_mm),
        round((-v[1]) * 1e3 / step_mm),
        round(v[2] * 1e3 / step_mm),
    )


def _dist_mm(a, b) -> float:
    return math.sqrt(sum((a[d] - b[d]) ** 2 for d in range(3)))


def _normal_angle_deg(n_a, n_b) -> float:
    la = math.sqrt(sum(c * c for c in n_a))
    lb = math.sqrt(sum(c * c for c in n_b))
    if la < 1e-12 or lb < 1e-12:
        return 0.0
    ua = [c / la for c in n_a]
    ub = [c / lb for c in n_b]
    cx = ua[1] * ub[2] - ua[2] * ub[1]
    cy = ua[2] * ub[0] - ua[0] * ub[2]
    cz = ua[0] * ub[1] - ua[1] * ub[0]
    dot = max(-1.0, min(1.0, sum(ua[d] * ub[d] for d in range(3))))
    return math.degrees(math.atan2(math.sqrt(cx * cx + cy * cy + cz * cz), dot))


def transform_verts_to_world(verts, matrix_world=None) -> list:
    """Transform local vertices by 4x4 row-major matrix_world into unified world coords."""
    if matrix_world is None:
        return [tuple(float(c) for c in v) for v in verts]
    m = [[float(matrix_world[r][c]) for c in range(4)] for r in range(4)]
    out = []
    for v in verts:
        vx, vy, vz = float(v[0]), float(v[1]), float(v[2])
        out.append(
            (
                m[0][0] * vx + m[0][1] * vy + m[0][2] * vz + m[0][3],
                m[1][0] * vx + m[1][1] * vy + m[1][2] * vz + m[1][3],
                m[2][0] * vx + m[2][1] * vy + m[2][2] * vz + m[2][3],
            )
        )
    return out


def make_rigid_matrix(
    rx_deg: float, ry_deg: float, rz_deg: float, tx: float, ty: float, tz: float
) -> list:
    """Build a 4x4 row-major ZYX Euler rigid transform matrix."""
    cx, sx = math.cos(math.radians(rx_deg)), math.sin(math.radians(rx_deg))
    cy, sy = math.cos(math.radians(ry_deg)), math.sin(math.radians(ry_deg))
    cz, sz = math.cos(math.radians(rz_deg)), math.sin(math.radians(rz_deg))
    return [
        [cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx, float(tx)],
        [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx, float(ty)],
        [-sy, cy * sx, cy * cx, float(tz)],
        [0.0, 0.0, 0.0, 1.0],
    ]


def invert_rigid_matrix(m) -> list:
    """Compute exact inverse (R^T, -R^T t) of a 4x4 row-major rigid matrix."""
    t = [m[0][3], m[1][3], m[2][3]]
    out = [[0.0, 0.0, 0.0, 0.0] for _ in range(4)]
    for r in range(3):
        for c in range(3):
            out[r][c] = float(m[c][r])
        out[r][3] = -sum(out[r][k] * float(t[k]) for k in range(3))
    out[3][3] = 1.0
    return out


def _detect_overlapping_faces(verts, face_geoms: list) -> list:
    """Detect duplicate/overlapping faces by quantized vertices or centroid+normal+area."""
    overlaps = []
    by_qset = {}
    by_cell = {}
    for fi, geom in enumerate(face_geoms):
        qset = tuple(sorted(_quant_pt(verts[vi], step_mm=0.05) for vi in geom["face"]))
        if qset in by_qset:
            overlaps.append({"faces": [by_qset[qset], fi], "reason": "coincident_vertices"})
            continue
        by_qset[qset] = fi
        cx, cy, cz = geom["centroid_mm"]
        cell = (round(cx / 0.1), round(cy / 0.1), round(cz / 0.1))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for other_i in by_cell.get((cell[0] + dx, cell[1] + dy, cell[2] + dz), ()):
                        og = face_geoms[other_i]
                        if _dist_mm(geom["centroid_mm"], og["centroid_mm"]) > 0.05:
                            continue
                        dot = sum(geom["normal"][d] * og["normal"][d] for d in range(3))
                        denom = max(1e-12, geom["area_mm2"], og["area_mm2"])
                        if abs(dot) > 0.999 and abs(geom["area_mm2"] - og["area_mm2"]) / denom < 0.01:
                            overlaps.append({"faces": [other_i, fi], "reason": "centroid_normal_area"})
        by_cell.setdefault(cell, []).append(fi)
    return overlaps


def build_world_crease_snapshot(verts, faces, crease_entries, *, matrix_world=None) -> dict:
    """Snapshot creases and adjacent authoring faces purely in unified world mm."""
    world_verts = transform_verts_to_world(verts, matrix_world)
    face_geoms = []
    world_edge_to_faces = {}
    for face in faces:
        ctr, nrm, area, _, _ = _face_geom(world_verts, face)
        summary = {
            "centroid_mm": _pt_mm(ctr),
            "normal": [round(nrm[0], 9), round(nrm[1], 9), round(nrm[2], 9)],
            "area_mm2": round(area * 1e6, 4),
            "poly_len": len(face),
        }
        face_geoms.append({"face": face, **summary})
        for a, b in zip(face, face[1:] + face[:1]):
            qkey = tuple(sorted((_quant_pt(world_verts[a]), _quant_pt(world_verts[b]))))
            world_edge_to_faces.setdefault(qkey, []).append(summary)

    overlaps = _detect_overlapping_faces(world_verts, face_geoms)
    creases = []
    for v_a, v_b, weight, category in crease_entries:
        w = round(float(weight), 6)
        if w <= 0.0:
            continue
        qkey = tuple(sorted((_quant_pt(world_verts[v_a]), _quant_pt(world_verts[v_b]))))
        adj = sorted(
            world_edge_to_faces.get(qkey, ()),
            key=lambda s: (s["poly_len"], s["centroid_mm"], s["area_mm2"], s["normal"]),
        )
        creases.append(
            {
                "endpoints_mm": sorted([list(_pt_mm(world_verts[v_a])), list(_pt_mm(world_verts[v_b]))]),
                "weight": w,
                "category": category,
                "adj_count": len(adj),
                "adj_faces": adj,
            }
        )
    creases.sort(key=lambda c: (c["category"], c["endpoints_mm"], c["weight"]))
    return {
        "coordinate_space": "world",
        "matrix_world_applied": matrix_world is not None,
        "face_count": len(faces),
        "overlapping_faces_count": len(overlaps),
        "overlapping_faces": overlaps,
        "creases": creases,
    }


def _edge_endpoint_dist_mm(ep_a, ep_b) -> float:
    d_direct = max(_dist_mm(ep_a[0], ep_b[0]), _dist_mm(ep_a[1], ep_b[1]))
    d_swap = max(_dist_mm(ep_a[0], ep_b[1]), _dist_mm(ep_a[1], ep_b[0]))
    return min(d_direct, d_swap)


def _pair_score(ra: dict, ca: dict) -> tuple:
    poly_diff = 0 if ra["poly_len"] == ca["poly_len"] else 1
    score = _dist_mm(ra["centroid_mm"], ca["centroid_mm"]) + 0.05 * _normal_angle_deg(
        ra["normal"], ca["normal"]
    )
    return (poly_diff, score)


def _pair_adj_faces(ref_adj: list, cand_adj: list) -> list:
    n = len(ref_adj)
    if n <= 1:
        return list(zip(ref_adj, cand_adj))
    if n == 2:
        p0 = ((ref_adj[0], cand_adj[0]), (ref_adj[1], cand_adj[1]))
        p1 = ((ref_adj[0], cand_adj[1]), (ref_adj[1], cand_adj[0]))
        s0 = tuple(sum(x) for x in zip(_pair_score(*p0[0]), _pair_score(*p0[1])))
        s1 = tuple(sum(x) for x in zip(_pair_score(*p1[0]), _pair_score(*p1[1])))
        return list(p0 if s0 <= s1 else p1)
    pairs = []
    used_r, used_c = set(), set()
    scored = sorted(
        (*_pair_score(ra, ca), ri, ci)
        for ri, ra in enumerate(ref_adj)
        for ci, ca in enumerate(cand_adj)
    )
    for _, _, ri, ci in scored:
        if ri not in used_r and ci not in used_c:
            used_r.add(ri)
            used_c.add(ci)
            pairs.append((ref_adj[ri], cand_adj[ci]))
    return pairs


def audit_world_creases(
    ref_snap: dict,
    cand_snap: dict,
    *,
    endpoint_tol_mm: float = 4.0,
    aperture_endpoint_tol_mm: float = 0.05,
    weight_tol: float = 0.05,
    adj_centroid_tol_mm: float = 4.5,
    aperture_adj_centroid_tol_mm: float = 2.0,
    adj_normal_tol_deg: float = 40.0,
    adj_area_ratio_max: float = 2.0,
) -> dict:
    """Match creases across vertex/face renumbering and verify adjacent faces + overlaps."""
    ref_list, cand_list = ref_snap["creases"], cand_snap["creases"]
    matched_ref, matched_cand = set(), set()
    invalid_adj = sum(1 for c in cand_list if not (1 <= c["adj_count"] <= 2))
    adj_poly_mismatch, adj_geom_mismatch = 0, 0
    max_ep_dist, max_adj_delta, max_adj_normal_deg, max_adj_area_ratio, max_abs_dw = (
        0.0,
        0.0,
        0.0,
        1.0,
        0.0,
    )
    max_ep_by_cat, max_adj_centroid_by_cat, max_adj_normal_by_cat = {}, {}, {}
    diff_by_cat = {"aperture": 0, "center": 0, "side": 0}

    for cat in sorted({c["category"] for c in ref_list} | {c["category"] for c in cand_list}):
        ri_ids = [i for i, c in enumerate(ref_list) if c["category"] == cat]
        ci_ids = [j for j, c in enumerate(cand_list) if c["category"] == cat]
        pairs = []
        for ri in ri_ids:
            for ci in ci_ids:
                dist = _edge_endpoint_dist_mm(ref_list[ri]["endpoints_mm"], cand_list[ci]["endpoints_mm"])
                if dist <= endpoint_tol_mm:
                    pairs.append((dist, abs(ref_list[ri]["weight"] - cand_list[ci]["weight"]), ri, ci))
        pairs.sort()
        for dist, dw, ri, ci in pairs:
            if ri in matched_ref or ci in matched_cand:
                continue
            matched_ref.add(ri)
            matched_cand.add(ci)
            rc, cc = ref_list[ri], cand_list[ci]
            max_ep_dist = max(max_ep_dist, dist)
            max_ep_by_cat[cat] = round(max(max_ep_by_cat.get(cat, 0.0), dist), 4)
            if rc["adj_count"] != cc["adj_count"]:
                invalid_adj += 1
            else:
                c_tol = aperture_adj_centroid_tol_mm if cat == "aperture" else adj_centroid_tol_mm
                for ra, ca in _pair_adj_faces(rc["adj_faces"], cc["adj_faces"]):
                    if ra["poly_len"] != ca["poly_len"]:
                        adj_poly_mismatch += 1
                        continue
                    c_delta = _dist_mm(ra["centroid_mm"], ca["centroid_mm"])
                    n_deg = _normal_angle_deg(ra["normal"], ca["normal"])
                    a_ratio = max(ra["area_mm2"], ca["area_mm2"]) / max(
                        1e-9, min(ra["area_mm2"], ca["area_mm2"])
                    )
                    max_adj_delta = max(max_adj_delta, c_delta)
                    max_adj_normal_deg = max(max_adj_normal_deg, n_deg)
                    max_adj_area_ratio = max(max_adj_area_ratio, a_ratio)
                    max_adj_centroid_by_cat[cat] = round(
                        max(max_adj_centroid_by_cat.get(cat, 0.0), c_delta), 4
                    )
                    max_adj_normal_by_cat[cat] = round(
                        max(max_adj_normal_by_cat.get(cat, 0.0), n_deg), 4
                    )
                    if (
                        c_delta > c_tol
                        or n_deg > adj_normal_tol_deg
                        or a_ratio > adj_area_ratio_max
                    ):
                        adj_geom_mismatch += 1
            if round(cc["weight"] - rc["weight"], 6) != 0.0:
                if cat in diff_by_cat:
                    diff_by_cat[cat] += 1
                max_abs_dw = max(max_abs_dw, dw)

    missing = len(ref_list) - len(matched_ref)
    extra = len(cand_list) - len(matched_cand)
    overlaps_cnt = cand_snap["overlapping_faces_count"]
    passed = (
        overlaps_cnt == 0
        and invalid_adj == 0
        and adj_poly_mismatch == 0
        and adj_geom_mismatch == 0
        and missing == 0
        and extra == 0
        and diff_by_cat["aperture"] == 0
        and max_abs_dw <= weight_tol
        and max_ep_by_cat.get("aperture", 0.0) <= aperture_endpoint_tol_mm
    )
    return {
        "passed": passed,
        "ref_count": len(ref_list),
        "cand_count": len(cand_list),
        "matched_count": len(matched_ref),
        "missing_creases_count": missing,
        "extra_creases_count": extra,
        "overlapping_faces_count": overlaps_cnt,
        "invalid_adj_count": invalid_adj,
        "adj_poly_len_mismatch_count": adj_poly_mismatch,
        "adj_geom_mismatch_count": adj_geom_mismatch,
        "aperture_weight_diff_count": diff_by_cat["aperture"],
        "center_weight_diff_count": diff_by_cat["center"],
        "side_weight_diff_count": diff_by_cat["side"],
        "max_abs_weight_diff": round(max_abs_dw, 6),
        "max_matched_endpoint_dist_mm": round(max_ep_dist, 4),
        "max_endpoint_dist_mm_by_category": max_ep_by_cat,
        "max_adj_centroid_delta_mm": round(max_adj_delta, 4),
        "max_adj_centroid_delta_mm_by_category": max_adj_centroid_by_cat,
        "max_adj_normal_angle_deg": round(max_adj_normal_deg, 4),
        "max_adj_normal_angle_deg_by_category": max_adj_normal_by_cat,
        "max_adj_area_ratio": round(max_adj_area_ratio, 4),
    }


def make_wrong_adjacent_face_cases(verts, faces, crease_entries) -> dict:
    """Build same-edge-count (quad) wrong adjacent-face negatives preserving adj_count."""
    pos_edges = {
        (min(a, b), max(a, b))
        for a, b, w, _ in crease_entries
        if round(float(w), 6) > 0.0
    }
    target = None
    for fi, f in enumerate(faces):
        if len(f) != 4:
            continue
        hit = [(min(a, b), max(a, b)) for a, b in zip(f, f[1:] + f[:1]) if (min(a, b), max(a, b)) in pos_edges]
        if len(hit) == 1:
            target = (fi, hit[0])
            break
    if target is None:
        raise ValueError("No quad with a single positive crease edge found")
    fi, edge = target
    f_orig = faces[fi]

    faces_flip = list(faces)
    faces_flip[fi] = tuple(reversed(f_orig))

    verts_rew = list(verts)
    faces_rew = list(faces)
    new_face = []
    for vi in f_orig:
        if vi in edge:
            new_face.append(vi)
        else:
            vx, vy, vz = verts_rew[vi]
            verts_rew.append((vx, vy, vz + 0.012))
            new_face.append(len(verts_rew) - 1)
    faces_rew[fi] = tuple(new_face)
    return {
        "face_index": fi,
        "crease_edge": list(edge),
        "flipped_normal": (verts, faces_flip, crease_entries),
        "rewired_opposite_verts": (verts_rew, faces_rew, crease_entries),
    }


def permute_mesh_and_creases(verts, faces, crease_entries, seed: int = 7):
    """Deterministically shuffle vertex IDs, face order, and cyclic face start."""
    rng = random.Random(seed)
    order = list(range(len(verts)))
    rng.shuffle(order)
    old_to_new = [0] * len(verts)
    for new_i, old_i in enumerate(order):
        old_to_new[old_i] = new_i
    new_verts = [verts[old_i] for old_i in order]
    face_order = list(range(len(faces)))
    rng.shuffle(face_order)
    new_faces = []
    for fi in face_order:
        remapped = [old_to_new[v] for v in faces[fi]]
        rot = rng.randrange(len(remapped))
        new_faces.append(tuple(remapped[rot:] + remapped[:rot]))
    new_creases = [(old_to_new[a], old_to_new[b], w, cat) for a, b, w, cat in crease_entries]
    return new_verts, new_faces, new_creases


def _interp_profile_weight(ref_segments: list, z_mm: float) -> float:
    if len(ref_segments) == 1:
        return ref_segments[0][2]
    pts = [((z0 + z1) * 0.5, w) for z0, z1, w in ref_segments]
    if z_mm <= pts[0][0]:
        return pts[0][1]
    if z_mm >= pts[-1][0]:
        return pts[-1][1]
    for (za, wa), (zb, wb) in zip(pts, pts[1:]):
        if za <= z_mm <= zb:
            t = 0.0 if abs(zb - za) < 1e-9 else (z_mm - za) / (zb - za)
            return wa * (1.0 - t) + wb * t
    return pts[-1][1]


def audit_world_creases_retopology(
    ref_snap: dict,
    cand_snap: dict,
    *,
    retopo_center_z_range_mm: tuple = (1551.0, 1565.5),
    span_start_tol_mm: float = 2.0,
    span_end_tol_mm: float = 0.5,
    chain_gap_tol_mm: float = 0.05,
    profile_weight_tol: float = 0.025,
    **audit_kwargs,
) -> dict:
    """Audit fixed creases 1-to-1 while verifying retopologized lower-chin center chain."""
    z_lo, z_hi = retopo_center_z_range_mm

    def _split(snap: dict):
        fixed, retopo = [], []
        for c in snap["creases"]:
            zs = (c["endpoints_mm"][0][2], c["endpoints_mm"][1][2])
            if c["category"] == "center" and z_lo <= min(zs) and max(zs) <= z_hi:
                retopo.append(c)
            else:
                fixed.append(c)
        return {**snap, "creases": fixed}, retopo

    fixed_ref, ref_retopo = _split(ref_snap)
    fixed_cand, cand_retopo = _split(cand_snap)
    fixed_audit = audit_world_creases(fixed_ref, fixed_cand, **audit_kwargs)

    ref_segs = sorted(
        (min(c["endpoints_mm"][0][2], c["endpoints_mm"][1][2]),
         max(c["endpoints_mm"][0][2], c["endpoints_mm"][1][2]),
         c["weight"])
        for c in ref_retopo
    )
    cand_segs = sorted(
        (min(c["endpoints_mm"][0][2], c["endpoints_mm"][1][2]),
         max(c["endpoints_mm"][0][2], c["endpoints_mm"][1][2]),
         c["weight"])
        for c in cand_retopo
    )
    midline_ok = all(
        max(abs(c["endpoints_mm"][0][0]), abs(c["endpoints_mm"][1][0])) <= 0.05
        for c in cand_retopo
    )
    adj_quads_ok = all(
        1 <= c["adj_count"] <= 2 and all(a["poly_len"] == 4 for a in c["adj_faces"])
        for c in cand_retopo
    )
    max_gap = round(
        max((abs(cand_segs[i + 1][0] - cand_segs[i][1]) for i in range(len(cand_segs) - 1)), default=0.0),
        4,
    )
    span_start_delta = round(abs(cand_segs[0][0] - ref_segs[0][0]), 4) if cand_segs and ref_segs else 999.0
    span_end_delta = round(abs(cand_segs[-1][1] - ref_segs[-1][1]), 4) if cand_segs and ref_segs else 999.0
    max_pw_diff = round(
        max(
            (abs(w - _interp_profile_weight(ref_segs, 0.5 * (za + zb))) for za, zb, w in cand_segs),
            default=0.0,
        ),
        6,
    ) if ref_segs else 999.0
    chain_ok = (
        bool(cand_segs)
        and cand_snap["overlapping_faces_count"] == 0
        and midline_ok
        and adj_quads_ok
        and max_gap <= chain_gap_tol_mm
        and span_start_delta <= span_start_tol_mm
        and span_end_delta <= span_end_tol_mm
        and max_pw_diff <= profile_weight_tol
    )
    return {
        "passed": fixed_audit["passed"] and chain_ok,
        "fixed_audit": fixed_audit,
        "retopo_center_chain": {
            "passed": chain_ok,
            "ref_edge_count": len(ref_segs),
            "cand_edge_count": len(cand_segs),
            "midline_ok": midline_ok,
            "adj_quads_ok": adj_quads_ok,
            "max_chain_gap_mm": max_gap,
            "span_start_delta_mm": span_start_delta,
            "span_end_delta_mm": span_end_delta,
            "max_profile_weight_diff": max_pw_diff,
        },
    }
