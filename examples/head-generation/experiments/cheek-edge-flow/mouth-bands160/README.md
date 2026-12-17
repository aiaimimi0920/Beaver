# Closed-to-open mouth: localized curvature sampling (bands160)

This is the verified increment to the locally owned **bands159** authoring pipeline. The baseline generator and its inputs are **not all tracked in this Git revision**; this directory does not constitute a self-contained head generator. Do not fetch a third-party character or insert a mesh into the generator. No model, source assets, local credentials, or reference geometry are included here.

With the matching local 159 generator, use `git apply --check examples/head-generation/experiments/cheek-edge-flow/mouth-bands160/redistribute.patch` from the repository root before applying the same patch. If the check fails, stop and compare to your current version. Never overwrite another editor's uncommitted generator.

The patch redistributes six paired angular stations of the existing 60-vertex lip rim. The number of faces, first corner step, upper/lower centre depth, dimensions at rest and at full opening, and the 32/28 rail structure are unchanged. Rebuild through the normal authored jaw `full` recipe and Blender stage; do not edit the exported GLB or BLEND. Bake the 24×7 angle SDF and reload the resulting model in the Forward+ review viewer.

**Measured at 7× matched native 932×835 left pane, single-stage change only.**
The maximum front-projection error from a straight lip segment to the ideal elliptic arc midpoint at 100% opening fell from 0.04127 mm to 0.02120 mm. Same-view rendered lip-corner P95 residual at 65%/100% opening fell from 0.869/0.873 px to 0.651/0.684 px. Residuals are relative to the fitted ellipse, not distances from Silver Wolf or a subjective similarity score. Static closed line changes are subpixel; do not claim a visible improvement there.

Proof: both generated GLBs were measured directly; all 101 sampled mouth poses retain monotone half-arcs. 360 of 6,896 source vertex positions or open-pose displacements differ, limited to skin/liner, without moving ears, jaw outline, tongue or either blink. 25 strict intersection sample pairs agree with the baseline (zero intersections in changed area); this is not a claim that the full pre-existing mesh is intersection-free. Both lateral profiles at rest and 15% retain zero scratch-mask pixels. The two main meshes were compared in the same viewport, not opposite sides of a split pane. Reference character remains local and static.

For a replay, compute the SHA-256 of the baseline file bytes and record the rebuilt GLB; the validated semantic export was `10b02fe5b99689b531465eb191c956c10565c5be341b8dd97cd298e648760a6b`. Different tool versions may change binary hashes. Preserve the 159 control and compare sorted topology, poses, fixed-camera material images, and side silhouettes before adopting a new baseline.
