# Procedural Anime Hair (`procedural_hair`)

Declarative, parametric 3D anime hairstyle engine targeting Beaver's `aster_head.glb` and Godot 4.6 `NPRCharacter` Vulkan Forward+ pipeline (zero modifications to `addons/npr_character_frame/`).

## Architecture & Modules
- **Core Geometry & Surface**
  - `parameters.py` — 22 bounded VRoid-style decoupled numeric controls (`LIMITS`, `validate`) and silver-mist slate-blue / deep cerulean two-tone `DEFAULT_PALETTE`.
  - `skull_fit.py` — Cranial ellipsoid fitting from real `Face` vertices, off-center parting groove + twin-lobe crown lift, front-face/ear/body clearance (`push_outside_face`, `clear_curve_outside_face`, `clear_curve_outside_body`), and two-zone sealed scalp/nape under-cap (`build_inner_cap`).
  - `strand_loft.py` — Curvature-adaptive arc-length sampling (`sample_adaptive_curve`), Bishop Rodrigues parallel-transport frames (`_parallel_transport_frames`), 3 closed cross-sections (`bevel` 8-pt, `ridge` 8-pt hero crest, `lens` 6-pt), cross-strand continuous cranial-latitude angel-ring UV alignment, differentiated tier-weighted `UV2_OCT` outline normals, and `VertexOwnership` tracking.
  - `textures.py` — Pure-Python stdlib `1024×1024` procedural PNG generator (`hair_base.png`, `hair_ilm.png`, `hair_effects.png`) with longitudinal hair flow grooves, feathered angel-ring mask, and jagged Kajiya-Kay anisotropy.
- **Declarative `HairRecipe` Platform & Styles**
  - `recipe.py` — Schema 1 JSON contract (`validate_recipe`, `load_recipe`, `save_recipe`) with stable `strand_id`, `region`, `tier`, `dynamic_group`, `forks` (`C1` Y-Split tips), single/multi-tie `tie_anchor` / `tie_anchors` / `tie_bands`, `cap_bright_min_el`, and non-destructive per-strand `overrides`.
  - `recipe_anchors.py` — Shared anatomical anchor builders (`sk`, `abs_pt`, `tie_pt`).
  - `recipe_eval.py` — Generic recipe evaluator (`evaluate_recipe`) supporting `C1` tangent-continuous Y-Split forks, multi-tie sculpted hair-tie rings, true monotonic per-strand `arc_u` ownership, and native 3-level volume-preserving LOD (`lod_level = 0 / 1 / 2`).
  - **5 Shipped `HairRecipe` Styles** (zero core engine hardcoding):
    - `style_short_asym.py` (+ `_sides.py` / `_back.py`) → `recipes/short_asym_ear.json` (Style 1 `hair167`: asymmetric single-ear-reveal layered short hair, 7:2:1 grouping + 9 Y-splits).
    - `style_side_ponytail.py` (+ `_dome.py` / `_tail.py`) → `recipes/long_side_ponytail.json` (Style 2 `ponytail168`: crown convergence + double-wrapped hair tie + weighted S-wave side ponytail).
    - `style_high_twintails.py` (+ `_tails.py`) → `recipes/high_twintails.json` (Style 3 `twintails169`: center-parted dual-tie high twin tails with independent left/right dynamics).
    - `style_hime_straight.py` → `recipes/long_hime_straight.json` (Style 4 `himecut170`: level bangs + cheek-cut princess sidelocks + waist-length straight waterfall curtain).
    - `style_wolf_bob.py` (+ `_back.py`) → `recipes/fluffy_wolf_bob.json` (Style 5 `wolfbob171`: criss-cross airy bangs + multi-tier outward feather wings + collarbone layered wolf tail).
  - `layered_bangs.py` / `layered_sides.py` / `layered_style.py` — Preserved legacy `hair166` procedural builder.
- **GLB Merge, Dynamics & CLI**
  - `glb_hair_merge.py` — Binary glTF Hair-only merger (`merge_hair`) preserving `Body` and `Face` (+ all morph targets) bit-for-bit, plus `write_hair_definition_tres` (with optional `hair_dynamics_path`).
  - `dynamics_export.py` — Automatic Beaver Schema 3 `hair_dynamic_v1.json` exporter (`build_schema3_dynamics`, `save_schema3_dynamics`) with `C0`-continuous chain skinning weights, outward `surface_samples` contact planes, rest-safe collider clamping, and `align_dynamics_to_vertex_order` for 1-to-1 Godot imported vertex-order alignment.
  - `build_hair.py` — Pure-NumPy CPU geometry builder + Blender 5.3 CLI entry point (`--recipe`, `--lod`, `--emit-dynamics`).
  - `test_procedural_hair.py` & `test_hair_recipe_and_dynamics.py` — CPU unit test suite.

## Usage (Blender 5.3)
```powershell
# Style 1 (Asymmetric Ear-Reveal Short Hair) + Schema 3 Dynamics
& 'C:\Program Files\Steam\steamapps\common\Blender\blender.exe' `
  --background --factory-startup `
  --python examples\head-generation\procedural_hair\build_hair.py -- `
  --base-glb <path\to\aster_head.glb> `
  --recipe examples\head-generation\procedural_hair\recipes\short_asym_ear.json `
  --lod 0 --emit-dynamics `
  --output-dir <output_dir> `
  --res-prefix res://assets/aster/hair167

# Style 2 (Long Side Ponytail) LOD1
& 'C:\Program Files\Steam\steamapps\common\Blender\blender.exe' `
  --background --factory-startup `
  --python examples\head-generation\procedural_hair\build_hair.py -- `
  --base-glb <path\to\aster_head.glb> `
  --recipe examples\head-generation\procedural_hair\recipes\long_side_ponytail.json `
  --lod 1 `
  --output-dir <output_dir> `
  --res-prefix res://assets/aster/ponytail168_lod1
```
