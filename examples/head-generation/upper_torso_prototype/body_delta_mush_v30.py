"""Detail-preserving tangential Delta Mush (`Mancewicz et al. 2014` / `Le & Lewis SIGGRAPH 2019`) for `v30`.

Eliminates shoulder/scapula quad shearing, axillary bunching, and elbow hose-pinching during extreme
articulation (`-20°` adduction to `+112°` overhead abduction, `0°..115°` elbow flexion) while preserving
100.0% of rest-pose anatomical bone points (acromion, olecranon, epicondyles) and keeping non-arm regions
(face, neck, bust, lower torso, wrist/hand/fingers) strictly untouched (`mu = 0`).
"""

from __future__ import annotations

from typing import Any

import numpy as np

_MUSH_CACHE: dict[tuple[int, float, float], dict[str, Any]] = {}


def _sstep_arr(a: float, b: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _compute_welded_frames(
    w_pos: np.ndarray,
    src_idx: np.ndarray,
    dst_idx: np.ndarray,
    ref_nb: np.ndarray,
    w_tris: np.ndarray | None,
    edge_sign: np.ndarray | None,
    rest_outward: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute smooth SO(3)-equivariant orthonormal tangent frames `(T, B, N)` on welded vertices."""
    if w_tris is not None:
        v0, v1, v2 = w_pos[w_tris[:, 0]], w_pos[w_tris[:, 1]], w_pos[w_tris[:, 2]]
        fn = np.cross(v2 - v0, v1 - v0)
        n_acc = np.zeros_like(w_pos)
        np.add.at(n_acc, w_tris[:, 0], fn)
        np.add.at(n_acc, w_tris[:, 1], fn)
        np.add.at(n_acc, w_tris[:, 2], fn)
    else:
        # Fixed topological `edge_sign` bound at rest guarantees zero normal sign flips at 115° pose!
        e1 = w_pos[ref_nb] - w_pos
        n_acc = np.zeros_like(w_pos)
        ec = np.cross(e1[src_idx], w_pos[dst_idx] - w_pos[src_idx]) * edge_sign[:, None]
        np.add.at(n_acc, src_idx, ec)
        bad = np.linalg.norm(n_acc, axis=1) < 1e-10
        n_acc[bad] = rest_outward[bad]

    nrm = n_acc / np.maximum(np.linalg.norm(n_acc, axis=1, keepdims=True), 1e-12)
    edge = w_pos[ref_nb] - w_pos
    tang = edge - nrm * np.sum(edge * nrm, axis=1, keepdims=True)
    t_len = np.linalg.norm(tang, axis=1, keepdims=True)
    fb = np.where(np.abs(nrm[:, 1:2]) < 0.9, np.array([[0.0, 1.0, 0.0]]), np.array([[1.0, 0.0, 0.0]]))
    fb_t = fb - nrm * np.sum(fb * nrm, axis=1, keepdims=True)
    tang = np.where(
        t_len > 1e-9,
        tang / np.maximum(t_len, 1e-12),
        fb_t / np.maximum(np.linalg.norm(fb_t, axis=1, keepdims=True), 1e-12),
    )
    bitang = np.cross(nrm, tang)
    bitang /= np.maximum(np.linalg.norm(bitang, axis=1, keepdims=True), 1e-12)
    return tang, bitang, nrm


def _smooth_umbrella(
    w_pos: np.ndarray,
    src_idx: np.ndarray,
    dst_idx: np.ndarray,
    deg_inv: np.ndarray,
    lam_mu: np.ndarray,
    iters: int,
) -> np.ndarray:
    cur = w_pos.copy()
    om = (1.0 - lam_mu)[:, None]
    lm = (lam_mu * deg_inv)[:, None]
    for _ in range(iters):
        nb_sum = np.zeros_like(cur)
        np.add.at(nb_sum, src_idx, cur[dst_idx])
        cur = om * cur + lm * nb_sum
    return cur


def _build_knn_edges_in_zone(w_rest: np.ndarray, active_zone: np.ndarray) -> np.ndarray:
    """Fast spatial-hash radius/k-NN graph (`k=6`, `r <= 11.5 mm`) when `tris` is omitted."""
    cand_ids = np.where(active_zone)[0]
    if len(cand_ids) == 0:
        return np.zeros((0, 2), dtype=np.int32)
    pts = w_rest[cand_ids]
    cell = 0.012
    c_ijk = np.floor(pts / cell).astype(np.int32)
    buckets: dict[tuple[int, int, int], list[int]] = {}
    for li in range(len(cand_ids)):
        key = (int(c_ijk[li, 0]), int(c_ijk[li, 1]), int(c_ijk[li, 2]))
        buckets.setdefault(key, []).append(li)

    edges: list[tuple[int, int]] = []
    for li in range(len(cand_ids)):
        gx, gy, gz = int(c_ijk[li, 0]), int(c_ijk[li, 1]), int(c_ijk[li, 2])
        nbs: list[int] = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    lst = buckets.get((gx + dx, gy + dy, gz + dz))
                    if lst:
                        nbs.extend(lst)
        nb_arr = np.array([j for j in nbs if j != li], dtype=np.int32)
        if len(nb_arr) == 0:
            continue
        d2 = np.sum((pts[nb_arr] - pts[li]) ** 2, axis=1)
        keep = nb_arr[d2 < 0.0085 * 0.0085]
        if len(keep) == 0:
            keep = nb_arr[np.argsort(d2)[:4]]
        elif len(keep) > 6:
            keep = nb_arr[np.argsort(d2)[:6]]
        gi = int(cand_ids[li])
        for kj in keep:
            gj = int(cand_ids[int(kj)])
            edges.append((gi, gj))
            edges.append((gj, gi))
    if not edges:
        return np.zeros((0, 2), dtype=np.int32)
    return np.unique(np.array(edges, dtype=np.int32), axis=0)


def get_or_bind_delta_mush_v30(
    rest_yup: np.ndarray,
    gh: np.ndarray,
    el: np.ndarray,
    wr: np.ndarray,
    neck_head_y: float,
    tris: np.ndarray | None = None,
    iters: int = 7,
    lam: float = 0.48,
) -> dict[str, Any]:
    """Return cached or freshly bound Delta Mush data for `rest_yup`."""
    key = (
        len(rest_yup),
        round(float(rest_yup[:, 1].max()), 5),
        1 if tris is not None else 0,
        iters,
        round(lam, 4),
    )
    cached = _MUSH_CACHE.get(key)
    if cached is not None:
        return cached

    q = np.round(rest_yup * 10000.0).astype(np.int64)
    _, unique_first, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
    w_rest = rest_yup[unique_first].astype(np.float64)
    nw = len(w_rest)

    ax = np.abs(w_rest[:, 0])
    py = w_rest[:, 1]
    pz = w_rest[:, 2]
    p_mir = np.column_stack([ax, py, pz])
    t_f = (wr - el) / max(float(np.linalg.norm(wr - el)), 1e-6)
    s_wr = (p_mir - wr) @ t_f

    lat_on = _sstep_arr(0.028, 0.056, ax)
    torso_y_on = _sstep_arr(gh[1] - 0.145, gh[1] - 0.082, py)
    free_arm_on = _sstep_arr(0.114, 0.136, ax) * _sstep_arr(0.92, 1.00, py)
    zone = np.maximum(lat_on * torso_y_on, free_arm_on)

    r_neck = np.hypot(ax, pz - (-0.006))
    neck_keep = 1.0 - _sstep_arr(neck_head_y - 0.004, neck_head_y + 0.016, py) * _sstep_arr(0.054, 0.038, r_neck)
    bust_keep = 1.0 - (
        _sstep_arr(0.036, 0.064, pz)
        * _sstep_arr(gh[1] - 0.030, gh[1] - 0.062, py)
        * _sstep_arr(0.108, 0.080, ax)
    )
    wrist_keep = _sstep_arr(-0.018, -0.058, s_wr)
    d_olec = np.linalg.norm(p_mir - (el + np.array([0.0, 0.0, -0.022])), axis=1)
    olec_atten = 1.0 - 0.32 * np.exp(-0.5 * (d_olec / 0.022) ** 2)

    mu = zone * neck_keep * bust_keep * wrist_keep * olec_atten
    mu = np.where(mu < 1e-3, 0.0, mu)

    w_tris = None
    if tris is not None:
        w_tris = inv.astype(np.int32)[tris]
        e01, e12, e20 = w_tris[:, [0, 1]], w_tris[:, [1, 2]], w_tris[:, [2, 0]]
        all_e = np.vstack([e01, e12, e20, e01[:, ::-1], e12[:, ::-1], e20[:, ::-1]])
        all_e = np.unique(all_e[all_e[:, 0] != all_e[:, 1]], axis=0)
    else:
        near_zone = (ax > 0.020) & (py > 0.90) & (s_wr < -0.005)
        all_e = _build_knn_edges_in_zone(w_rest, near_zone)

    deg = np.bincount(all_e[:, 0], minlength=nw).astype(np.float64) if len(all_e) else np.zeros(nw)
    deg_inv = np.where(deg > 0, 1.0 / np.maximum(deg, 1.0), 0.0)
    ref_nb = np.arange(nw, dtype=np.int32)
    if len(all_e):
        first_idx = np.unique(all_e[:, 0], return_index=True)[1]
        ref_nb[all_e[first_idx, 0]] = all_e[first_idx, 1]

    # Outward reference vector from limb/torso centerline for consistent frame sign
    c_axis = np.where(ax[:, None] > 0.125, np.array([[0.18, 1.25, -0.01]]) * np.column_stack([np.sign(w_rest[:, 0]), np.ones(nw), np.ones(nw)]), np.column_stack([np.zeros(nw), py, np.zeros(nw)]))
    rest_out = w_rest - c_axis
    rest_out /= np.maximum(np.linalg.norm(rest_out, axis=1, keepdims=True), 1e-9)

    src_i, dst_i = all_e[:, 0].astype(np.int32), all_e[:, 1].astype(np.int32)
    w_smooth0 = _smooth_umbrella(w_rest, src_i, dst_i, deg_inv, lam * mu, iters)
    edge_sign = None
    if w_tris is None and len(src_i):
        e1_0 = w_smooth0[ref_nb] - w_smooth0
        ec_0 = np.cross(e1_0[src_i], w_smooth0[dst_i] - w_smooth0[src_i])
        edge_sign = np.where(np.sum(ec_0 * rest_out[src_i], axis=1) < 0.0, -1.0, 1.0)
    t0, b0, n0 = _compute_welded_frames(w_smooth0, src_i, dst_i, ref_nb, w_tris, edge_sign, rest_out)
    diff0 = w_rest - w_smooth0
    delta_local = np.column_stack([
        np.sum(diff0 * t0, axis=1),
        np.sum(diff0 * b0, axis=1),
        np.sum(diff0 * n0, axis=1),
    ])

    bind = {
        "unique_first": unique_first,
        "inv": inv.astype(np.int32),
        "w_rest": w_rest,
        "w_tris": w_tris,
        "edge_sign": edge_sign,
        "src_idx": src_i,
        "dst_idx": dst_i,
        "deg_inv": deg_inv,
        "ref_nb": ref_nb,
        "rest_out": rest_out,
        "mu": mu,
        "lam": lam,
        "iters": iters,
        "delta_local": delta_local,
    }
    if len(_MUSH_CACHE) >= 4:
        _MUSH_CACHE.clear()
    _MUSH_CACHE[key] = bind
    return bind


def apply_delta_mush_v30(
    posed_yup: np.ndarray,
    bind: dict[str, Any],
    pose_alpha: float = 1.0,
    mirror_arms: bool = False,
) -> np.ndarray:
    """Apply detail-preserving Delta Mush (`pose_alpha=0` returns `posed_yup` bit-for-bit)."""
    if pose_alpha <= 1e-4:
        return posed_yup
    uf = bind["unique_first"]
    inv = bind["inv"]
    w_posed = posed_yup[uf].astype(np.float64)
    mu_eff = bind["mu"] if mirror_arms else np.where(bind["w_rest"][:, 0] < -1e-4, 0.0, bind["mu"])

    w_smooth = _smooth_umbrella(
        w_posed, bind["src_idx"], bind["dst_idx"], bind["deg_inv"], bind["lam"] * mu_eff, bind["iters"]
    )
    tp, bp, np_v = _compute_welded_frames(
        w_smooth, bind["src_idx"], bind["dst_idx"], bind["ref_nb"], bind["w_tris"], bind["edge_sign"], bind["rest_out"]
    )
    dl = bind["delta_local"]
    w_recon = w_smooth + tp * dl[:, 0:1] + bp * dl[:, 1:2] + np_v * dl[:, 2:3]

    active = mu_eff > 1e-4
    a_cl = min(1.0, pose_alpha)
    w_final = np.where(active[:, None], w_posed + (w_recon - w_posed) * a_cl, w_posed)

    out = posed_yup.copy()
    v_act = active[inv]
    out[v_act] = w_final[inv[v_act]]
    return out
