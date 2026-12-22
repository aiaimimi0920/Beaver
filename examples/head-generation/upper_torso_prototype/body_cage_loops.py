"""Open-source anime topology helpers: concentric pure-quad breast loops & shoulder/collar relaxation.

Follows standard VRoid / Blender Studio / Polycount anime female character edge-flow conventions:
  1. Broad, uniform-density 1-ring concentric octagonal breast loop + regular valence-4 (2x2) rounded
     quad dome cap (subdivides cleanly at Catmull-Clark level 2 into 4 silky concentric loops matching
     surrounding chest quad density — zero dark dense blotch, zero pointy cone, zero apex pole!).
  2. Tangential-preserving Laplacian relaxation on the clavicle, shoulder-cap, and axilla transition
     loops so control-cage quads settle to balanced ~75°-105° corner angles with zero sawtooth shear.
"""

from __future__ import annotations

import math

import numpy as np


def insert_concentric_breast_loops(
    verts: list[np.ndarray],
    quads: list[tuple[int, int, int, int]],
    b_loop: list[int],
    bust_proj: float,
) -> set[int]:
    """Fill an 8-vertex CCW chest boundary loop with 1 broad concentric ring + a valence-4 2x2 cap.

    b_loop ordering (CCW viewed from -Y front):
      0=top-med, 1=mid-med, 2=bot-med, 3=bot-ctr, 4=bot-lat, 5=mid-lat, 6=top-lat, 7=top-ctr.
    Returns the set of newly created interior vertex indices.
    """
    if len(b_loop) != 8:
        raise ValueError(f"Expected 8-vertex breast boundary loop, got {len(b_loop)}")

    b_pts = np.array([verts[i] for i in b_loop], dtype=np.float64)
    ctr_base = b_pts.mean(axis=0)
    span_x = float(b_pts[:, 0].max() - b_pts[:, 0].min())
    span_z = float(b_pts[:, 2].max() - b_pts[:, 2].min())
    # Subtle gravity-draped teardrop center (slightly lower than geometric midpoint)
    apex_ctr = ctr_base + np.array([+0.03 * span_x, 0.0, -0.06 * span_z])

    # Local outward front normal (-Y dominant, gently angled outward +X following ribcage curvature)
    u_lat = b_pts[5] - b_pts[1]
    u_lat /= max(float(np.linalg.norm(u_lat)), 1e-9)
    v_up = b_pts[7] - b_pts[3]
    v_up /= max(float(np.linalg.norm(v_up)), 1e-9)
    n_out = np.cross(v_up, u_lat)
    n_out /= max(float(np.linalg.norm(n_out)), 1e-9)
    if n_out[1] > 0.0:
        n_out = -n_out

    # Softly round the 4 corner vertices of the boundary loop into a clean breast-root oval
    for k in (0, 2, 4, 6):
        p_prev = verts[b_loop[(k - 1) % 8]]
        p_next = verts[b_loop[(k + 1) % 8]]
        verts[b_loop[k]] = verts[b_loop[k]] * 0.84 + 0.5 * (p_prev + p_next) * 0.16

    b_pts = np.array([verts[i] for i in b_loop], dtype=np.float64)
    ring_angs = [
        +0.75 * math.pi,  # 0: top-med
        +1.00 * math.pi,  # 1: mid-med
        -0.75 * math.pi,  # 2: bot-med
        -0.50 * math.pi,  # 3: bot-ctr (inframammary)
        -0.25 * math.pi,  # 4: bot-lat
        +0.00 * math.pi,  # 5: mid-lat
        +0.25 * math.pi,  # 6: top-lat
        +0.50 * math.pi,  # 7: top-ctr
    ]
    rx_b = 0.49 * span_x
    rz_b = 0.49 * span_z

    # Single broad concentric control ring (r_scale=0.56) -> SubD-2 produces 4 uniform concentric loops!
    # Smooth 66% ring + gentle +12% center cushion blends seamlessly with post-SubD C2 teardrop sculpt
    # (zero base shadow moat, zero sharp cone peak — silky rounded Silver-Wolf teardrop!).
    dome_h = bust_proj * 0.72
    r1: list[int] = []
    new_ids: set[int] = set()
    r_scale = 0.56
    for k in range(8):
        a = ring_angs[k]
        p_rad = apex_ctr + (b_pts[k] - apex_ctr) * r_scale
        p_ell = (
            apex_ctr
            + u_lat * (rx_b * r_scale * math.cos(a))
            + v_up * (rz_b * r_scale * math.sin(a))
        )
        pt = 0.35 * p_rad + 0.65 * p_ell
        # Teardrop weight: gentle slope on top (+sin), fuller round cup on bottom (-sin)!
        teardrop = 0.84 - 0.14 * math.sin(a)
        pt = pt + n_out * (dome_h * 0.66 * teardrop) + np.array([0.0, 0.0, -0.0020])
        vid = len(verts)
        verts.append(pt)
        r1.append(vid)
        new_ids.add(vid)

    for k in range(8):
        nk = (k + 1) % 8
        quads.append((b_loop[k], b_loop[nk], r1[nk], r1[k]))

    # Broadly rounded valence-4 apex center (only +12% above r1 -> soft rounded cushion, ZERO pointy tip!)
    c_pt = (
        np.mean([verts[i] for i in r1], axis=0)
        + n_out * (dome_h * 0.12)
        + np.array([0.0, 0.0, -0.0010])
    )
    c_id = len(verts)
    verts.append(c_pt)
    new_ids.add(c_id)
    quads.extend(
        [
            (r1[0], r1[1], c_id, r1[7]),
            (r1[1], r1[2], r1[3], c_id),
            (r1[3], r1[4], r1[5], c_id),
            (r1[5], r1[6], r1[7], c_id),
        ]
    )
    return new_ids


def relax_cage_transition_verts(
    verts: list[np.ndarray],
    quads: list[tuple[int, int, int, int]],
    relax_ids: set[int],
    iterations: int = 3,
    weight: float = 0.35,
) -> None:
    """Apply gentle tangential Laplacian smoothing on collar/shoulder/deltoid cage vertices.

    Removes corner shear without shrinking torso volume or disturbing X=0 midline symmetry.
    """
    if not relax_ids:
        return
    n = len(verts)
    nbs: list[set[int]] = [set() for _ in range(n)]
    for a, b, c, d in quads:
        for u, v in ((a, b), (b, c), (c, d), (d, a)):
            nbs[u].add(v)
            nbs[v].add(u)

    for _ in range(iterations):
        v_nrm = np.zeros((n, 3), dtype=np.float64)
        for a, b, c, d in quads:
            pa, pb, pc, pd = verts[a], verts[b], verts[c], verts[d]
            fn = np.cross(pc - pa, pd - pb)
            for u in (a, b, c, d):
                v_nrm[u] += fn
        v_nrm /= np.maximum(np.linalg.norm(v_nrm, axis=1, keepdims=True), 1e-9)

        updates: dict[int, np.ndarray] = {}
        for vi in relax_ids:
            if abs(float(verts[vi][0])) < 1e-5 or not nbs[vi]:
                continue
            avg = np.mean([verts[nb] for nb in nbs[vi]], axis=0)
            delta = avg - verts[vi]
            n_v = v_nrm[vi]
            delta_tan = delta - float(np.dot(delta, n_v)) * n_v
            updates[vi] = verts[vi] + weight * delta_tan
        for vi, pt in updates.items():
            verts[vi] = pt
