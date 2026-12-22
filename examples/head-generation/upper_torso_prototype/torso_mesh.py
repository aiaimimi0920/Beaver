"""Orchestrator for the 6-head A-pose pure-quad Catmull-Clark anime female base body."""

from __future__ import annotations

import math

import numpy as np
from body_anatomy_sculpt import sculpt_anime_body_anatomy
from body_cage_limbs import extrude_anime_leg_and_foot, extrude_apose_arm_and_hand
from body_cage_loops import relax_cage_transition_verts
from body_cage_torso import build_torso_half_cage
from body_hand_rig_v30 import bind_hand_rig_v30, evaluate_hand_pose_v30
from body_hand_v30 import build_v30_hand_layout
from body_skeleton import build_humanoid_skeleton
from body_subdiv import (
    catmull_clark_subdivide,
    compute_cylindrical_uvs,
    compute_smooth_normals,
    mirror_and_weld_half_cage,
    orient_quads_outward,
    triangulate_quads,
)
from neck_seam_snap import blend_seam_normals, snap_body_rim_to_face
from torso_v31_bridge import apply_v31_freeze_and_hand, v31_wrist_hand_layout


def _sstep_vec(a: float, b: float, x: np.ndarray) -> np.ndarray:
    """Vectorized C1 smoothstep supporting both ascending and descending intervals."""
    t = np.clip((x - a) / max(abs(b - a), 1e-6), 0.0, 1.0)
    if b < a:
        t = 1.0 - np.clip((x - b) / max(abs(a - b), 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _clamp_sole_to_ground(pos: np.ndarray) -> np.ndarray:
    """Keep subdivided foot soles cleanly resting on Z = 0.000m without sinking."""
    out = pos.copy()
    z_min = float(out[:, 2].min())
    if z_min < 0.0:
        out[:, 2] -= z_min
    else:
        low = out[:, 2] < 0.045
        if low.any():
            w = 1.0 - np.clip(
                (out[low, 2] - z_min) / max(0.045 - z_min, 1e-6), 0.0, 1.0
            )
            out[low, 2] -= z_min * (w**1.4)
    return out


def _arm_only_freeze_mask(
    ref_pos: np.ndarray,
    chin_z: float,
    params: dict[str, float],
    arm_profile: str = "v29",
) -> np.ndarray:
    """Return C1 mask = 1 on shoulder-girdle/axilla/arm/hand and exact 0 on neck, bust, torso & legs."""
    ax = np.abs(ref_pos[:, 0])
    y = ref_pos[:, 1]
    z = ref_pos[:, 2]
    notch_z = chin_z - params["neck_length_m"]
    ch_w = params["chest_half_width_m"]

    # Exclude lower body/hips/legs while keeping entire elbow, forearm & hands (`ax > 0.170` in `v30`)
    lat_lo, lat_hi = (0.170, 0.184) if arm_profile == "v30" else (0.176, 0.198)
    limb_lat = _sstep_vec(lat_lo, lat_hi, ax) * _sstep_vec(0.82, 0.88, z)
    upper_z = _sstep_vec(chin_z - 0.205, chin_z - 0.168, z)
    sh_lat = _sstep_vec(0.056, 0.080, ax) * upper_z

    # Strictly zero on neck rim/shaft and anterior breast domes
    neck_keep = 1.0 - _sstep_vec(notch_z - 0.004, notch_z + 0.016, z) * _sstep_vec(
        0.068, 0.048, ax
    )
    bust_keep = 1.0 - (
        _sstep_vec(-0.022, -0.046, y)
        * _sstep_vec(chin_z - 0.132, chin_z - 0.165, z)
        * _sstep_vec(ch_w * 0.98, ch_w * 0.84, ax)
    )
    ua_zlo, ua_zhi = (
        (chin_z - 0.395, chin_z - 0.345)
        if arm_profile == "v30"
        else (chin_z - 0.35, chin_z - 0.28)
    )
    ua_xlo, ua_xhi = (0.120, 0.128) if arm_profile == "v30" else (0.132, 0.152)
    upper_arm = _sstep_vec(ua_xlo, ua_xhi, ax) * _sstep_vec(ua_zlo, ua_zhi, z)
    raw = np.maximum(np.maximum(limb_lat, upper_arm), sh_lat * neck_keep * bust_keep)
    return np.where(raw < 1e-4, 0.0, np.where(raw > 0.9999, 1.0, raw))


def build_control_cage(
    face_zup: np.ndarray,
    params: dict[str, float],
    distributed_elbow: bool = True,
    hand_pose: str = "relaxed",
    arm_profile: str = "v29",
) -> tuple[np.ndarray, np.ndarray]:
    """Build the mirrored, welded pure-quad full-body control cage prior to Catmull-Clark SubD."""
    chin_z = float(np.asarray(face_zup, dtype=np.float64)[:, 2].min())
    verts, quads, arm_loop, leg_loop, relax_ids = build_torso_half_cage(
        chin_z, params, arm_profile=arm_profile
    )
    n_before_arm = len(verts)
    extrude_apose_arm_and_hand(
        verts,
        quads,
        arm_loop,
        params,
        chin_z=chin_z,
        distributed_elbow=distributed_elbow,
        hand_pose=hand_pose,
        arm_profile=arm_profile,
    )
    if arm_profile == "v28":
        relax_ids = relax_ids | set(
            range(n_before_arm, min(n_before_arm + 20, len(verts)))
        )
        relax_cage_transition_verts(verts, quads, relax_ids, iterations=4, weight=0.38)
    else:
        # Gentle tangential fairing on bridge interiors ONLY — preserves acromion peak & axillary folds!
        cap_smooth = {
            n_before_arm + k for k in (1, 2, 8, 9) if n_before_arm + k < len(verts)
        }
        relax_cage_transition_verts(
            verts, quads, relax_ids | cap_smooth, iterations=2, weight=0.26
        )
    extrude_anime_leg_and_foot(verts, quads, leg_loop, params)
    return mirror_and_weld_half_cage(verts, quads)


def _build_raw_subdiv_surface(
    face_zup: np.ndarray,
    params: dict[str, float],
    face_tris: np.ndarray | None,
    distributed_elbow: bool,
    hand_pose: str,
    arm_profile: str,
) -> tuple[np.ndarray, np.ndarray, dict]:
    cage_pos, cage_quads = build_control_cage(
        face_zup,
        params,
        distributed_elbow=distributed_elbow,
        hand_pose=hand_pose,
        arm_profile=arm_profile,
    )
    sub_pos, sub_quads = catmull_clark_subdivide(cage_pos, cage_quads, levels=2)
    sub_pos = _clamp_sole_to_ground(sub_pos)
    sub_pos, seam_info = snap_body_rim_to_face(sub_pos, sub_quads, face_zup, face_tris)
    chin_z = float(np.asarray(face_zup, dtype=np.float64)[:, 2].min())
    sub_pos = sculpt_anime_body_anatomy(
        sub_pos, chin_z, params, arm_profile=arm_profile, hand_pose=hand_pose
    )
    return sub_pos, sub_quads, seam_info


def _v30_wrist_hand_layout(chin_z: float, params: dict[str, float]) -> dict:
    skel = build_humanoid_skeleton(chin_z, params, arm_profile="v30")
    lm = skel["landmarks"]
    wrist_r = np.asarray(lm["wrist_r"], dtype=np.float64)
    t_fore = np.asarray(lm["t_forearm_r"], dtype=np.float64)
    v_ap = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    v_ap -= float(np.dot(v_ap, t_fore)) * t_fore
    v_ap /= max(float(np.linalg.norm(v_ap)), 1e-9)
    u_top = np.cross(v_ap, t_fore)
    u_top /= max(float(np.linalg.norm(u_top)), 1e-9)
    if u_top[2] < 0.0:
        u_top = -u_top
    pr = math.radians(float(lm["pronation_deg"]))
    u_wr = u_top * math.cos(pr) - v_ap * math.sin(pr)
    v_wr = u_top * math.sin(pr) + v_ap * math.cos(pr)
    wr_sc = params["arm_radius_mid_m"] / 0.0308
    len_sc = params["arm_length_m"] / 0.416
    return build_v30_hand_layout(
        wrist_center=wrist_r + v_wr * 0.0002,
        t_fore=t_fore,
        u_h=u_wr,
        v_h=v_wr,
        scale=wr_sc,
        len_scale=len_sc,
    )


def build_upper_torso_geometry(
    face_zup: np.ndarray,
    params: dict[str, float],
    face_tris: np.ndarray | None = None,
    distributed_elbow: bool = True,
    hand_pose: str = "relaxed",
    arm_profile: str = "v29",
    hand_open_val: float | None = None,
    fist_val: float = 0.0,
    single_finger: str = "",
    single_curl: float = 0.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Build ONE commercial-style open-neck lower-occiput 6-head anime base body via Catmull-Clark SubD."""
    sub_pos, sub_quads, seam_info = _build_raw_subdiv_surface(
        face_zup, params, face_tris, distributed_elbow, hand_pose, arm_profile
    )
    chin_z = float(np.asarray(face_zup, dtype=np.float64)[:, 2].min())
    if arm_profile == "v29":
        ref_v28, _, _ = _build_raw_subdiv_surface(
            face_zup, params, face_tris, distributed_elbow, "relaxed", "v28"
        )
        w_arm = _arm_only_freeze_mask(ref_v28, chin_z, params)[:, None]
        sub_pos = ref_v28 * (1.0 - w_arm) + sub_pos * w_arm
        sub_pos[np.abs(ref_v28[:, 0]) < 1e-6, 0] = 0.0
    elif arm_profile == "v30":
        ref_v28, _, _ = _build_raw_subdiv_surface(
            face_zup, params, face_tris, distributed_elbow, "relaxed", "v28"
        )
        w_arm30 = _arm_only_freeze_mask(sub_pos, chin_z, params, arm_profile="v30")
        non_arm_ids = np.where(w_arm30 < 0.9999)[0]
        # Snap every non-arm vertex (`w_arm < 1`) to its exact twin in `ref_v28` so torso/neck/bust/hips/legs have 0.000mm diff!
        for s0 in range(0, len(non_arm_ids), 512):
            blk = non_arm_ids[s0 : s0 + 512]
            d2 = np.sum((sub_pos[blk, None, :] - ref_v28[None, :, :]) ** 2, axis=2)
            nn = np.argmin(d2, axis=1)
            wb = w_arm30[blk, None]
            sub_pos[blk] = ref_v28[nn] * (1.0 - wb) + sub_pos[blk] * wb
        sub_pos[np.abs(sub_pos[:, 0]) < 1e-6, 0] = 0.0

        if hand_pose != "canonical":
            lay30 = _v30_wrist_hand_layout(chin_z, params)
            hbind30 = bind_hand_rig_v30(sub_pos, lay30)
            ho = (
                float(hand_open_val)
                if hand_open_val is not None
                else (1.0 if hand_pose == "open" else (0.5 if hand_pose == "half" else 0.0))
            )
            fs = 1.0 if hand_pose == "fist" else float(fist_val)
            sub_pos = evaluate_hand_pose_v30(
                sub_pos,
                hbind30,
                hand_open=ho,
                fist=fs,
                single_finger=single_finger,
                single_curl=single_curl,
                both_sides=True,
            )
    elif arm_profile == "v31":
        ref_v28, ref_v28_quads, _ = _build_raw_subdiv_surface(
            face_zup, params, face_tris, distributed_elbow, "relaxed", "v28"
        )
        sub_pos = apply_v31_freeze_and_hand(
            sub_pos,
            ref_v28,
            ref_v28_quads,
            chin_z,
            params,
            hand_pose,
            hand_open_val,
            fist_val,
            single_finger,
            single_curl,
        )

    sub_quads = orient_quads_outward(sub_pos, sub_quads)
    tris = triangulate_quads(sub_pos, sub_quads)
    nrm = compute_smooth_normals(sub_pos, tris)
    nrm = blend_seam_normals(nrm, seam_info["target_normals"])
    uv0 = compute_cylindrical_uvs(sub_pos)
    return sub_pos, nrm, uv0, tris
