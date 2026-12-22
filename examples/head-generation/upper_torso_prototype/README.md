# Reversible Neck-Shoulder-Upper-Torso Prototype (`upper_torso_prototype`)

Isolated, fully reversible upper-torso contour prototype built to inspect anime head-to-body proportions, jaw-to-neck seam closure, front clavicle/bust contour, side posture S-curve, and back scapular/spinal contour **without modifying the accepted `Face` or `Hair` meshes**.

## Reversibility Guarantee
- Standalone package (`examples/head-generation/upper_torso_prototype/`); removing this directory cleanly reverts the prototype with zero impact on `Face`, `procedural_hair/`, or `addons/npr_character_frame/`.
- `glb_body_merge.py` (`merge_body`) replaces only the `Body` mesh slot and verifies bit-for-bit preservation of `Face` (including all morph targets), `Hair`, and the original GLB binary prefix.

## Modules
- `torso_params.py` — Bounded anatomical controls (`LIMITS`, `validate`) and head-to-body proportion reporter (`compute_proportion_report`).
- `torso_mesh.py` — Pure-NumPy closed manifold neck-to-trapezius-to-torso + seamless deltoid/upper-arm generator.
- `glb_body_merge.py` — Binary glTF Body-only merger freezing `Face` and `Hair`.
- `build_torso_prototype.py` — Blender 5.3 CLI entry point emitting `aster_torso_proto.glb`, editable `upper_torso_prototype.blend`, and `torso_proportion_report.json`.
- `test_upper_torso_prototype.py` — CPU unit tests for bounds, watertight manifold, anime proportion ranges, and bit-for-bit `Face`+`Hair` freeze.
