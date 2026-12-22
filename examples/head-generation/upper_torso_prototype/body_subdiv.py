"""Pure-Python Catmull-Clark subdivision, X=0 symmetry mirror/weld, normals and UVs."""

from __future__ import annotations

import math

import numpy as np


def mirror_and_weld_half_cage(
    verts: list[np.ndarray],
    quads: list[tuple[int, int, int, int]],
    mid_tol: float = 1e-4,
) -> tuple[np.ndarray, np.ndarray]:
    """Mirror a +X half-mesh across X=0, welding midline vertices and reversing mirrored winding."""
    n = len(verts)
    pos_r = np.asarray(verts, dtype=np.float64)
    mirror_map = np.full(n, -1, dtype=np.int32)
    out_verts: list[np.ndarray] = [p.copy() for p in pos_r]

    for i in range(n):
        if abs(pos_r[i, 0]) <= mid_tol:
            out_verts[i][0] = 0.0
            mirror_map[i] = i
        else:
            mirror_map[i] = len(out_verts)
            p_l = pos_r[i].copy()
            p_l[0] = -p_l[0]
            out_verts.append(p_l)

    out_quads: list[tuple[int, int, int, int]] = []
    for a, b, c, d in quads:
        out_quads.append((a, b, c, d))
        ma, mb, mc, md = (
            int(mirror_map[a]),
            int(mirror_map[b]),
            int(mirror_map[c]),
            int(mirror_map[d]),
        )
        out_quads.append((md, mc, mb, ma))

    # Compact away unused interior grid vertices (e.g., removed armhole/bust hole centers)
    q_arr = np.asarray(out_quads, dtype=np.int32)
    used = np.zeros(len(out_verts), dtype=bool)
    used[q_arr.reshape(-1)] = True
    keep = np.where(used)[0]
    remap = np.full(len(out_verts), -1, dtype=np.int32)
    remap[keep] = np.arange(len(keep), dtype=np.int32)
    comp_pos = np.asarray([out_verts[i] for i in keep], dtype=np.float64)
    return comp_pos, remap[q_arr]


def catmull_clark_step(
    pos: np.ndarray, quads: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Perform one exact Catmull-Clark subdivision step on a closed pure-quad manifold."""
    nv = len(pos)
    nf = len(quads)

    # 1) Face points: centroid of each quad
    face_pts = pos[quads].mean(axis=1)

    # 2) Edge adjacency: each undirected edge -> list of incident face indices
    edge_id: dict[tuple[int, int], int] = {}
    edge_verts: list[tuple[int, int]] = []
    edge_faces: list[list[int]] = []
    v_faces: list[list[int]] = [[] for _ in range(nv)]
    v_edges: list[list[int]] = [[] for _ in range(nv)]

    for fi in range(nf):
        q = quads[fi]
        for k in range(4):
            u, v = int(q[k]), int(q[(k + 1) % 4])
            v_faces[u].append(fi)
            key = (u, v) if u < v else (v, u)
            ei = edge_id.get(key)
            if ei is None:
                ei = len(edge_verts)
                edge_id[key] = ei
                edge_verts.append(key)
                edge_faces.append([fi])
                v_edges[u].append(ei)
                v_edges[v].append(ei)
            else:
                edge_faces[ei].append(fi)

    ne = len(edge_verts)
    edge_arr = np.asarray(edge_verts, dtype=np.int32)
    edge_mid = 0.5 * (pos[edge_arr[:, 0]] + pos[edge_arr[:, 1]])
    edge_pts = np.empty((ne, 3), dtype=np.float64)
    for ei in range(ne):
        fl = edge_faces[ei]
        if len(fl) == 2:
            edge_pts[ei] = 0.5 * edge_mid[ei] + 0.25 * (
                face_pts[fl[0]] + face_pts[fl[1]]
            )
        else:
            edge_pts[ei] = edge_mid[ei]

    # 3) Updated original vertex positions: interior Catmull-Clark + B-spline boundary rule
    new_orig = np.empty_like(pos)
    for vi in range(nv):
        fl = v_faces[vi]
        el = v_edges[vi]
        deg = len(el)
        if deg < 3 or len(fl) != deg:
            b_nbs = [
                pos[edge_verts[ei][1] if edge_verts[ei][0] == vi else edge_verts[ei][0]]
                for ei in el
                if len(edge_faces[ei]) == 1
            ]
            if len(b_nbs) == 2:
                new_orig[vi] = 0.75 * pos[vi] + 0.125 * (b_nbs[0] + b_nbs[1])
            else:
                new_orig[vi] = pos[vi]
            continue
        f_avg = face_pts[fl].mean(axis=0)
        r_avg = edge_mid[el].mean(axis=0)
        new_orig[vi] = (f_avg + 2.0 * r_avg + (deg - 3.0) * pos[vi]) / float(deg)

    # 4) Pack new vertices: [orig(nv), face(nf), edge(ne)] and emit 4 child quads per face
    out_pos = np.vstack([new_orig, face_pts, edge_pts])
    f_off = nv
    e_off = nv + nf
    out_quads = np.empty((nf * 4, 4), dtype=np.int32)

    for fi in range(nf):
        q = quads[fi]
        f_idx = f_off + fi
        e_idx = [
            e_off
            + edge_id[
                (int(q[k]), int(q[(k + 1) % 4]))
                if int(q[k]) < int(q[(k + 1) % 4])
                else (int(q[(k + 1) % 4]), int(q[k]))
            ]
            for k in range(4)
        ]
        base = fi * 4
        for k in range(4):
            out_quads[base + k] = (int(q[k]), e_idx[k], f_idx, e_idx[(k - 1) % 4])

    return out_pos, out_quads


def catmull_clark_subdivide(
    pos: np.ndarray, quads: np.ndarray, levels: int = 2
) -> tuple[np.ndarray, np.ndarray]:
    """Apply `levels` iterations of exact Catmull-Clark subdivision."""
    cur_p, cur_q = pos, quads
    for _ in range(levels):
        cur_p, cur_q = catmull_clark_step(cur_p, cur_q)
    return cur_p, cur_q


def orient_quads_outward(pos: np.ndarray, quads: np.ndarray) -> np.ndarray:
    """Verify positive centroid-relative signed volume and flip quad winding if inverted."""
    p = pos - pos.mean(axis=0, keepdims=True)
    q0, q1, q2, q3 = (
        p[quads[:, 0]],
        p[quads[:, 1]],
        p[quads[:, 2]],
        p[quads[:, 3]],
    )
    vol6 = float(
        np.sum(np.einsum("ij,ij->i", q0, np.cross(q1, q2)))
        + np.sum(np.einsum("ij,ij->i", q0, np.cross(q2, q3)))
    )
    if vol6 < 0.0:
        return quads[:, [0, 3, 2, 1]]
    return quads


def triangulate_quads(pos: np.ndarray, quads: np.ndarray) -> np.ndarray:
    """Triangulate quads cleanly along the shorter diagonal to avoid shading kinks."""
    q0, q1, q2, q3 = (
        pos[quads[:, 0]],
        pos[quads[:, 1]],
        pos[quads[:, 2]],
        pos[quads[:, 3]],
    )
    d02 = np.sum((q2 - q0) ** 2, axis=1)
    d13 = np.sum((q3 - q1) ** 2, axis=1)
    use_02 = d02 <= d13
    nf = len(quads)
    tris = np.empty((nf * 2, 3), dtype=np.int32)
    t_a = tris[0::2]
    t_b = tris[1::2]
    t_a[use_02] = quads[use_02][:, [0, 1, 2]]
    t_b[use_02] = quads[use_02][:, [0, 2, 3]]
    t_a[~use_02] = quads[~use_02][:, [0, 1, 3]]
    t_b[~use_02] = quads[~use_02][:, [1, 2, 3]]
    return tris


def compute_smooth_normals(pos: np.ndarray, tris: np.ndarray) -> np.ndarray:
    """Area-weighted smooth outward vertex normals."""
    t0, t1, t2 = pos[tris[:, 0]], pos[tris[:, 1]], pos[tris[:, 2]]
    fn = np.cross(t1 - t0, t2 - t0)
    nrm = np.zeros_like(pos)
    for c in range(3):
        np.add.at(nrm, tris[:, c], fn)
    return nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)


def compute_cylindrical_uvs(pos: np.ndarray) -> np.ndarray:
    """Clean continuous body UV mapping (u = azimuth around +Z, v = normalized height)."""
    z_min = float(pos[:, 2].min())
    z_span = max(float(pos[:, 2].max() - z_min), 1e-6)
    ang = np.arctan2(pos[:, 0], -pos[:, 1])
    u = (ang / (2.0 * math.pi) + 0.5) % 1.0
    v = np.clip((pos[:, 2] - z_min) / z_span, 0.0, 1.0)
    return np.column_stack([u, v])
