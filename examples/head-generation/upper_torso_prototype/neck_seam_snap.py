"""Programmatic commercial-style neck/jaw seam snapping & lower-occiput rim builder.

Extracts the frozen Face mesh's lower open boundary (under-chin -> jawline -> earlobe base)
and snaps Body's open neck-occiput rim flush (0.00 mm) along the front-to-earlobe arc while
sculpting a compact Silver Wolf-style lower-half occiput bowl (~30% head height) behind the
ears. Keeps Face 100% unmodified while supporting arbitrary procedural Face x Body pairings.
"""

from __future__ import annotations

import math
from collections import Counter, deque
from typing import Any

import numpy as np


def _resample_polyline(pts: np.ndarray, n_samples: int) -> np.ndarray:
    """Resample an open 3D polyline uniformly by arc length into `n_samples` points."""
    if len(pts) == 1:
        return np.repeat(pts, n_samples, axis=0)
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    total = float(cum[-1])
    if total < 1e-9:
        return np.repeat(pts[:1], n_samples, axis=0)
    targets = np.linspace(0.0, total, n_samples)
    out = np.empty((n_samples, pts.shape[1]), dtype=np.float64)
    for d in range(pts.shape[1]):
        out[:, d] = np.interp(targets, cum, pts[:, d])
    return out


def _compute_face_vertex_normals(
    face_zup: np.ndarray, face_tris: np.ndarray
) -> np.ndarray:
    """Compute area-weighted outward vertex normals for the frozen Face mesh."""
    t0 = face_zup[face_tris[:, 0]]
    t1 = face_zup[face_tris[:, 1]]
    t2 = face_zup[face_tris[:, 2]]
    fn = np.cross(t1 - t0, t2 - t0)
    nrm = np.zeros_like(face_zup, dtype=np.float64)
    for c in range(3):
        np.add.at(nrm, face_tris[:, c], fn)
    # Verify outward orientation relative to head center
    chin_z = float(face_zup[:, 2].min())
    top_z = float(face_zup[:, 2].max())
    hc = np.array([0.0, 0.010, 0.5 * (chin_z + top_z)], dtype=np.float64)
    if float(np.mean(np.einsum("ij,ij->i", nrm, face_zup - hc))) < 0.0:
        nrm = -nrm
    return nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)


def extract_face_lower_rim(
    face_zup: np.ndarray,
    face_tris: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray | None, bool]:
    """Extract the +X under-chin -> jawline -> behind-earlobe arc of Face's outer boundary.

    Returns (arc_pts, arc_normals_or_None, extracted_from_topology).
    """
    f = np.asarray(face_zup, dtype=np.float64)
    chin_z = float(f[:, 2].min())
    top_z = float(f[:, 2].max())
    head_h = max(top_z - chin_z, 0.16)

    if face_tris is not None and len(face_tris) > 10:
        tris = np.asarray(face_tris, dtype=np.int32)
        q = np.round(f / 1e-4).astype(np.int64)
        _, inv = np.unique(q, axis=0, return_inverse=True)
        ec: Counter[tuple[int, int]] = Counter()
        for a, b, c in inv[tris].tolist():
            if a == b or b == c or c == a:
                continue
            for u, w in ((a, b), (b, c), (c, a)):
                ec[(u, w) if u < w else (w, u)] += 1
        adj: dict[int, list[int]] = {}
        for (u, w), cnt in ec.items():
            if cnt == 1:
                adj.setdefault(u, []).append(w)
                adj.setdefault(w, []).append(u)
        uid_to_vis: dict[int, list[int]] = {}
        for vi, u in enumerate(inv.tolist()):
            uid_to_vis.setdefault(u, []).append(vi)

        if adj:
            seen: set[int] = set()
            loops: list[list[int]] = []
            for u in adj:
                if u in seen:
                    continue
                comp: list[int] = []
                st = [u]
                seen.add(u)
                while st:
                    cur = st.pop()
                    comp.append(cur)
                    for nb in adj[cur]:
                        if nb not in seen:
                            seen.add(nb)
                            st.append(nb)
                loops.append(comp)
            outer = max(loops, key=len)
            start_u = min(
                outer,
                key=lambda u: (
                    abs(float(f[uid_to_vis[u][0], 0])) > 0.004,
                    float(f[uid_to_vis[u][0], 2]),
                ),
            )
            ordered = [start_u]
            prev: int | None = None
            cur = start_u
            while True:
                nbs = [nb for nb in adj[cur] if nb != prev]
                if not nbs:
                    break
                nxt = (
                    max(nbs, key=lambda u: float(f[uid_to_vis[u][0], 0]))
                    if prev is None
                    else nbs[0]
                )
                if nxt == start_u:
                    break
                ordered.append(nxt)
                prev, cur = cur, nxt

            v_nrm = _compute_face_vertex_normals(f, tris)
            arc_pts: list[np.ndarray] = []
            arc_nrm: list[np.ndarray] = []
            for u in ordered:
                vis = uid_to_vis[u]
                p = f[vis].mean(axis=0)
                if p[0] < -0.0015:
                    break
                n = v_nrm[vis].mean(axis=0)
                n /= max(float(np.linalg.norm(n)), 1e-9)
                pct_h = (p[2] - chin_z) / head_h
                # Stop right at the earlobe base before the rim climbs onto the back of the ear pinna
                if len(arc_pts) >= 4 and (
                    pct_h > 0.34 or (pct_h > 0.24 and n[0] < -0.05)
                ):
                    break
                arc_pts.append(p)
                arc_nrm.append(n)
            if len(arc_pts) >= 5:
                pts_arr = np.asarray(arc_pts, dtype=np.float64)
                nrm_arr = np.asarray(arc_nrm, dtype=np.float64)
                pts_arr[0, 0] = 0.0
                nrm_arr[0, 0] = 0.0
                nrm_arr[0] /= max(float(np.linalg.norm(nrm_arr[0])), 1e-9)
                return pts_arr, nrm_arr, True

    # Analytical fallback when only Face point clouds are provided (e.g., synthetic unit tests)
    s = np.linspace(0.0, 1.0, 17)
    x = 0.0685 * np.sin(0.5 * math.pi * s) ** 0.90
    y = -0.0243 + 0.0359 * (s**1.15)
    z = chin_z + 0.0081 + (0.299 * head_h - 0.0081) * (s**1.35)
    return np.column_stack([x, y, z]), None, False


def _find_open_rim_loop(pos: np.ndarray, quads: np.ndarray) -> list[int]:
    """Locate the single open neck-occiput boundary loop ordered from front-center toward +X."""
    ec: Counter[tuple[int, int]] = Counter()
    for q in quads.tolist():
        for k in range(4):
            u, w = int(q[k]), int(q[(k + 1) % 4])
            ec[(u, w) if u < w else (w, u)] += 1
    adj: dict[int, list[int]] = {}
    for (u, w), cnt in ec.items():
        if cnt == 1:
            adj.setdefault(u, []).append(w)
            adj.setdefault(w, []).append(u)
    if not adj:
        raise ValueError("Expected an open neck-occiput rim on Body mesh")

    # Start at front-center vertex (|x| <= 1e-4, minimum y since -Y is front)
    start = min(
        adj.keys(), key=lambda vi: (abs(float(pos[vi, 0])) > 1e-3, float(pos[vi, 1]))
    )
    ordered = [start]
    prev: int | None = None
    cur = start
    while True:
        nbs = [nb for nb in adj[cur] if nb != prev]
        if not nbs:
            break
        nxt = max(nbs, key=lambda vi: float(pos[vi, 0])) if prev is None else nbs[0]
        if nxt == start:
            break
        ordered.append(nxt)
        prev, cur = cur, nxt
    return ordered


def snap_body_rim_to_face(
    pos: np.ndarray,
    quads: np.ndarray,
    face_zup: np.ndarray,
    face_tris: np.ndarray | None = None,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Snap Body's front-to-earlobe rim flush (0.00 mm) to Face & sculpt lower-half occiput."""
    out = np.array(pos, dtype=np.float64, copy=True)
    f = np.asarray(face_zup, dtype=np.float64)
    chin_z = float(f[:, 2].min())
    head_h = max(float(f[:, 2].max()) - chin_z, 0.16)

    rim = _find_open_rim_loop(out, quads)
    n_rim = len(rim)
    half = n_rim // 2  # back-center index (32 on 64-vert subdivided ring)
    k_ear = n_rim // 4  # behind-earlobe index (16 on 64-vert ring)

    arc_pts, arc_nrm, from_topo = extract_face_lower_rim(f, face_tris)
    front_target = _resample_polyline(arc_pts, k_ear + 1)
    front_nrm = _resample_polyline(arc_nrm, k_ear + 1) if arc_nrm is not None else None
    if front_nrm is not None:
        front_nrm /= np.maximum(np.linalg.norm(front_nrm, axis=1, keepdims=True), 1e-9)

    # Rear lower-occiput bowl sweeping smoothly behind the earlobe (~30% head height, zero trumpet flare)
    p_ear = front_target[-1]
    y_back = float(p_ear[1]) + 0.034
    z_ear = float(p_ear[2])

    targets: dict[int, np.ndarray] = {}
    target_nrms: dict[int, tuple[np.ndarray, float]] = {}
    for k in range(half + 1):
        if k <= k_ear:
            tp = front_target[k].copy()
            if front_nrm is not None:
                # Keep crisp cervicomental throat shading under chin; blend smoothly along side jaw -> ear
                s = k / float(k_ear)
                w_nrm = 0.15 + 0.60 * (s * s * (3.0 - 2.0 * s))
                target_nrms[rim[k]] = (front_nrm[k].copy(), w_nrm)
                if 0 < k < half:
                    nl = front_nrm[k].copy()
                    nl[0] = -nl[0]
                    target_nrms[rim[n_rim - k]] = (nl, w_nrm)
        else:
            u = (k - k_ear) / float(half - k_ear)
            ang = 0.5 * math.pi * u
            rx = float(p_ear[0]) * (max(0.0, math.cos(ang)) ** 0.94)
            ry = float(p_ear[1]) + (y_back - float(p_ear[1])) * (math.sin(ang) ** 0.90)
            rz = z_ear + 0.0020 * math.sin(math.pi * u) - 0.0055 * (u * u)
            tp = np.array([0.0 if k == half else rx, ry, rz], dtype=np.float64)

        targets[rim[k]] = tp
        if 0 < k < half:
            tp_l = tp.copy()
            tp_l[0] = -tp_l[0]
            targets[rim[n_rim - k]] = tp_l

    # Propagate rim snapping delta smoothly down 3 topological rings below the rim (C1 neck flow)
    v_adj: list[list[int]] = [[] for _ in range(len(out))]
    for q in quads.tolist():
        for i in range(4):
            u, w = int(q[i]), int(q[(i + 1) % 4])
            v_adj[u].append(w)
            v_adj[w].append(u)

    dist = np.full(len(out), -1, dtype=np.int32)
    delta = np.zeros_like(out)
    dq: deque[int] = deque()
    for vi, tp in targets.items():
        dist[vi] = 0
        delta[vi] = tp - out[vi]
        dq.append(vi)

    rings: list[list[int]] = [[], [], [], []]
    while dq:
        cur = dq.popleft()
        d = int(dist[cur])
        rings[d].append(cur)
        if d >= 3:
            continue
        for nb in v_adj[cur]:
            if dist[nb] == -1:
                dist[nb] = d + 1
                dq.append(nb)

    ring_weights = (1.0, 0.60, 0.28, 0.09)
    for d in (1, 2, 3):
        for vi in rings[d]:
            prev_nbs = [nb for nb in v_adj[vi] if dist[nb] == d - 1]
            if prev_nbs:
                delta[vi] = np.mean([delta[nb] for nb in prev_nbs], axis=0) * (
                    ring_weights[d] / ring_weights[d - 1]
                )

    for d in range(4):
        for vi in rings[d]:
            out[vi] += delta[vi]
    # Re-pin exact symmetry and exact 0.000 mm rim positions
    for vi, tp in targets.items():
        out[vi] = tp

    # Measure exact snapped seam accuracy against Face boundary polyline segments
    snapped_front = np.array([out[rim[k]] for k in range(k_ear + 1)], dtype=np.float64)
    seg_a = arc_pts[:-1]
    seg_ab = arc_pts[1:] - arc_pts[:-1]
    ab2 = np.maximum(np.sum(seg_ab * seg_ab, axis=1), 1e-18)
    gaps_mm: list[float] = []
    for p in snapped_front:
        t = np.clip(np.sum((p - seg_a) * seg_ab, axis=1) / ab2, 0.0, 1.0)
        proj = seg_a + t[:, None] * seg_ab
        gaps_mm.append(float(np.min(np.linalg.norm(proj - p, axis=1))) * 1000.0)

    seam_info = {
        "extracted_from_face_topology": from_topo,
        "rim_vertex_count": n_rim,
        "snapped_jaw_ear_vertex_count": 2 * k_ear + 1,
        "max_jaw_seam_gap_mm": round(max(gaps_mm), 4),
        "mean_jaw_seam_gap_mm": round(float(np.mean(gaps_mm)), 4),
        "occiput_top_z_mm": round(float(out[:, 2].max()) * 1000.0, 2),
        "occiput_height_pct_of_head": round(
            (float(out[:, 2].max()) - chin_z) / head_h * 100.0, 1
        ),
        "target_normals": target_nrms,
    }
    return out, seam_info


def blend_seam_normals(
    nrm: np.ndarray, target_normals: dict[int, tuple[np.ndarray, float]]
) -> np.ndarray:
    """Blend Body rim normals smoothly toward Face boundary normals along jaw & behind-ear seam."""
    if not target_normals:
        return nrm
    out = np.array(nrm, dtype=np.float64, copy=True)
    for vi, (fn, w) in target_normals.items():
        blended = (1.0 - w) * out[vi] + w * fn
        ln = float(np.linalg.norm(blended))
        if ln > 1e-9:
            out[vi] = blended / ln
    return out
