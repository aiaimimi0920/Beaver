"""Independent lip rim/corner and edge-by-edge crease audit utilities."""

from collections import Counter
import math

_CREASE_GROUP_NAMES = {1: "center", 2: "side", 3: "aperture", 4: "rear_return"}


def _to_world_mm(pt) -> list:
    return [round(pt[0] * 1e3, 4), round((-pt[1]) * 1e3, 4), round(pt[2] * 1e3, 4)]


def measure_lip_boundary(verts, faces, mouth_y: float) -> dict:
    """Extract the evaluated mouth boundary loop in unified world mm coordinates."""
    edge_uses = Counter()
    for face in faces:
        for a, b in zip(face, face[1:] + face[:1]):
            edge_uses[(a, b) if a < b else (b, a)] += 1
    adj = {}
    for (a, b), cnt in edge_uses.items():
        if cnt == 1:
            adj.setdefault(a, []).append(b)
            adj.setdefault(b, []).append(a)
    seen = set()
    loops = []
    for start in adj:
        if start in seen:
            continue
        comp, stack = [], [start]
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            comp.append(cur)
            stack.extend(n for n in adj[cur] if n not in seen)
        cx = sum(verts[i][0] for i in comp) / len(comp)
        cy = sum(verts[i][2] for i in comp) / len(comp)
        loops.append((abs(cx) + abs(cy - mouth_y), comp))
    loops.sort(key=lambda item: item[0])
    pts = [verts[i] for i in loops[0][1]]
    pos = [p for p in pts if p[0] >= -1e-6]
    corner = max(pos, key=lambda p: p[0])
    mid_pts = [p for p in pts if abs(p[0]) <= 0.0015]
    up_mid = max(mid_pts, key=lambda p: p[2])
    lo_mid = min(mid_pts, key=lambda p: p[2])
    return {
        "loop_verts": len(pts),
        "half_width_mm": round(corner[0] * 1e3, 4),
        "corner_xyz_mm": _to_world_mm(corner),
        "upper_mid_yz_mm": [round(up_mid[2] * 1e3, 4), round((-up_mid[1]) * 1e3, 4)],
        "lower_mid_yz_mm": [round(lo_mid[2] * 1e3, 4), round((-lo_mid[1]) * 1e3, 4)],
        "mid_gap_mm": round((up_mid[2] - lo_mid[2]) * 1e3, 4),
        "pts": pts,
    }


def strip_lip_pts(lip_record: dict) -> dict:
    return {k: v for k, v in lip_record.items() if k != "pts"}


def _interp_rim_yz(chain, x_target: float):
    for a, b in zip(chain, chain[1:]):
        if a[0] <= x_target <= b[0]:
            dx = b[0] - a[0]
            t = 0.0 if dx < 1e-12 else (x_target - a[0]) / dx
            return (a[2] + t * (b[2] - a[2]), (-a[1]) + t * ((-b[1]) - (-a[1])))
    return None


def compare_lip_boundaries(ref_lip: dict, cand_lip: dict) -> dict:
    """Compare mouth corners and upper/lower lip rim curves in unified mm."""
    rc, cc = ref_lip["corner_xyz_mm"], cand_lip["corner_xyz_mm"]
    cd = [round(cc[i] - rc[i], 4) for i in range(3)]
    c_dist = round(math.sqrt(sum(v * v for v in cd)), 4)

    def split_rims(pts):
        pos = [p for p in pts if p[0] >= -1e-5]
        cy = max(pos, key=lambda p: p[0])[2]
        up = sorted([p for p in pos if p[2] >= cy - 1e-6], key=lambda p: p[0])
        lo = sorted([p for p in pos if p[2] <= cy + 1e-6], key=lambda p: p[0])
        return up, lo

    ru, rl = split_rims(ref_lip["pts"])
    cu, cl = split_rims(cand_lip["pts"])
    half_w_m = ref_lip["half_width_mm"] * 1e-3
    dy_list, dz_list, d3_list = [], [], []
    for i in range(11):
        x = half_w_m * 0.90 * i / 10.0
        for r_ch, c_ch in ((ru, cu), (rl, cl)):
            rp, cp = _interp_rim_yz(r_ch, x), _interp_rim_yz(c_ch, x)
            if rp is not None and cp is not None:
                dy = (cp[0] - rp[0]) * 1e3
                dz = (cp[1] - rp[1]) * 1e3
                dy_list.append(dy)
                dz_list.append(dz)
                d3_list.append(math.hypot(dy, dz))
    n = max(1, len(d3_list))
    return {
        "corner_delta_xyz_mm": cd,
        "corner_3d_dist_mm": c_dist,
        "half_width_delta_mm": round(cand_lip["half_width_mm"] - ref_lip["half_width_mm"], 4),
        "mid_gap_delta_mm": round(cand_lip["mid_gap_mm"] - ref_lip["mid_gap_mm"], 4),
        "sampled_points": len(d3_list),
        "rms_3d_mm": round(math.sqrt(sum(v * v for v in d3_list) / n), 4),
        "max_3d_mm": round(max(d3_list, default=0.0), 4),
        "rms_y_mm": round(math.sqrt(sum(v * v for v in dy_list) / n), 4),
        "rms_z_mm": round(math.sqrt(sum(v * v for v in dz_list) / n), 4),
    }


def measure_authoring_rim_drift_mm(verts_ref, rim_ids_ref, verts_cand, rim_ids_cand) -> dict:
    dists = []
    for ia, ib in zip(rim_ids_ref, rim_ids_cand):
        pa, pb = verts_ref[ia], verts_cand[ib]
        dists.append(math.sqrt(sum(((pb[d] - pa[d]) * 1e3) ** 2 for d in range(3))))
    return {
        "vertex_count": len(dists),
        "max_3d_mm": round(max(dists, default=0.0), 6),
        "rms_3d_mm": round(math.sqrt(sum(d * d for d in dists) / max(1, len(dists))), 6),
    }


def extract_crease_weights(shell_obj) -> dict:
    """Return all positive crease edges keyed by sorted (v_a, v_b)."""
    mesh = shell_obj.data
    c_attr = mesh.attributes.get("crease_edge")
    g_attr = mesh.attributes.get("FacialCreaseGroup")
    out = {}
    if c_attr is None:
        return out
    for e in mesh.edges:
        w = float(c_attr.data[e.index].value)
        if w > 0.0:
            a, b = sorted(tuple(e.vertices))
            gid = int(g_attr.data[e.index].value) if g_attr is not None else 0
            out[(a, b)] = {
                "edge_index": e.index,
                "weight": round(w, 6),
                "category": _CREASE_GROUP_NAMES.get(gid, "other"),
            }
    return out


def diff_crease_weights(ref_creases: dict, cand_creases: dict, verts_ref, verts_cand) -> dict:
    ref_keys, cand_keys = set(ref_creases), set(cand_creases)
    changed = []
    max_dw = 0.0
    aperture_diffs = 0
    for key in sorted(ref_keys & cand_keys):
        w_ref = ref_creases[key]["weight"]
        w_cand = cand_creases[key]["weight"]
        dw = round(w_cand - w_ref, 6)
        if dw != 0.0:
            cat = cand_creases[key]["category"]
            if cat == "aperture":
                aperture_diffs += 1
            max_dw = max(max_dw, abs(dw))
            a, b = key
            mid_ref = [(verts_ref[a][d] + verts_ref[b][d]) * 0.5 for d in range(3)]
            mid_cand = [(verts_cand[a][d] + verts_cand[b][d]) * 0.5 for d in range(3)]
            changed.append(
                {
                    "edge": [a, b],
                    "category": cat,
                    "w_ref": w_ref,
                    "w_cand": w_cand,
                    "dw": dw,
                    "mid_ref_mm": _to_world_mm(mid_ref),
                    "mid_cand_mm": _to_world_mm(mid_cand),
                }
            )
    return {
        "ref_count": len(ref_keys),
        "cand_count": len(cand_keys),
        "only_in_ref": len(ref_keys - cand_keys),
        "only_in_cand": len(cand_keys - ref_keys),
        "weight_diff_count": len(changed),
        "aperture_weight_diff_count": aperture_diffs,
        "max_abs_weight_diff": round(max_dw, 6),
        "changed_edges": changed,
    }


def run_crease_ablation(
    shell_obj,
    style: dict,
    mouth_y: float,
    baseline_metrics: dict,
    baseline_lip: dict,
    v2_creases: dict,
    eval_mesh_fn,
    evaluate_mesh_fn,
    compare_metrics_fn,
) -> dict:
    """Evaluate identical geometry under own, v2-transplanted, and zeroed creases."""
    import bpy

    mesh = shell_obj.data
    c_attr = mesh.attributes["crease_edge"]
    orig = [float(item.value) for item in c_attr.data]

    def apply_weights_and_eval(mode: str):
        for e in mesh.edges:
            if mode == "own_creases":
                c_attr.data[e.index].value = orig[e.index]
            elif mode == "v2_creases_transplanted":
                key = tuple(sorted(tuple(e.vertices)))
                c_attr.data[e.index].value = (
                    v2_creases[key]["weight"] if key in v2_creases else 0.0
                )
            else:
                c_attr.data[e.index].value = 0.0
        mesh.update()
        bpy.context.view_layer.update()
        ev_v, ev_f = eval_mesh_fn(shell_obj)
        m = evaluate_mesh_fn(ev_v, ev_f, style)
        cmp = compare_metrics_fn(baseline_metrics, m)
        lip = measure_lip_boundary(ev_v, ev_f, mouth_y)
        lcmp = compare_lip_boundaries(baseline_lip, lip)
        return {
            "front_silhouette_rms_vs_baseline_mm": cmp[
                "front_silhouette_rms_vs_baseline_mm"
            ],
            "midline_profile_rms_vs_baseline_mm": cmp[
                "midline_profile_rms_vs_baseline_mm"
            ],
            "mouth_corner_to_chin_area_cv": m["cross_region"][
                "mouth_corner_to_chin_area_cv"
            ],
            "mouth_corner_to_chin_area_max_over_min": m["cross_region"][
                "mouth_corner_to_chin_area_max_over_min"
            ],
            "chin_center_density_faces_per_cm2": m["cross_region"][
                "chin_center_density_faces_per_cm2"
            ],
            "lip_corner_3d_dist_vs_baseline_mm": lcmp["corner_3d_dist_mm"],
            "lip_rim_rms_3d_vs_baseline_mm": lcmp["rms_3d_mm"],
        }

    states = {}
    try:
        for mode in ("own_creases", "v2_creases_transplanted", "creases_disabled"):
            states[mode] = apply_weights_and_eval(mode)
    finally:
        for idx, val in enumerate(orig):
            c_attr.data[idx].value = val
        mesh.update()
        bpy.context.view_layer.update()

    own = states["own_creases"]
    v2t = states["v2_creases_transplanted"]
    noc = states["creases_disabled"]
    keys = list(own.keys())
    return {
        **states,
        "own_minus_v2_creases": {k: round(own[k] - v2t[k], 4) for k in keys},
        "own_minus_no_creases": {k: round(own[k] - noc[k], 4) for k in keys},
    }
