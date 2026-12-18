# Jaw-stage transfer trace (02eb567 support-band experiment)

See [the continuous field and oral collar study](FIELD.zh-CN.md) for the later opt-in experiments.

Run the read-only paired trace with Blender 5.3:

    blender -b --python-exit-code 1 --python probes/trace_jaw_stages.py -- BASE_ASSETS BASE_SOURCE_PLAN BAND_ASSETS BAND_SOURCE_PLAN OUTPUT_JSON

Supply two **trusted** native generation directories and their matching emitted plans.
The trace replays editable assets and requires exact equality with the saved runtime
mesh geometry (ordered coordinates, polygon vertex indices and region tags) for each
input. It does not validate morphs, UVs or normals, or save either scene. Leave JSON
local: it includes sampled positions. The reference asset is not required.

Baseline was the jaw-landmark hand-test export from bac207d; candidate was the
second authored support-band export from 02eb567. Both replayed exactly to the saved
6,277-vertex, 11,322-triangle geometry. For this A/B, sample protected non-skin
regions and the baseline skin collar at Z >= 1.567 m; compare baseline vertices and
triangle centers to the candidate surface in the same region. The distance is
one-sided and sampled, not an exact Hausdorff bound. Rail stations are at absolute
X = 0, 4, ..., 64 mm from the center seam per side. These are comparable stations,
not the corner locations used by the earlier raw-turn check.

| Checkpoint | Largest protected sample (mm) | Peak fixed-station jaw turn (base / band, degrees) |
| --- | ---: | ---: |
| Join, weld and dissolve | 0.066 | 7.78 / 8.56 |
| After first jaw fairing, before posterior ear return | 0.135 | 3.69 / 3.60 |
| Posterior ear pass: lower-outline fairing | 0.131 | 15.53 / 15.24 |
| Immediately before lower-lobe smoothing | 0.455 | 15.53 / 15.24 |
| Immediately after lower-lobe smoothing | 1.151 | 15.53 / 15.24 |
| Saved runtime | 1.615 | 11.22 / 11.09 |

The lower-outline fairing sharply bends **both** meshes again. It is not evidence
that the candidate has a worse peak at these fixed stations; the candidate's
earlier raw-corner and final out-of-scope gates remain failed. The first sampled
post-join violation of the 0.6 mm collar limit is in lower-lobe smoothing, before
the later ear remeshing choices diverge. These are two different mechanisms. The
semantic-eye adapter emits no legacy restore; join, weld, dissolve and final export
are not the principal amplifiers in this pair. Next test an ear-local constraint and
avoid applying a second unconstrained curve to the jaw rail. No defaults or bench
assets changed.

## Jaw-only ownership experiments

Both candidates ran on the accepted editable BLEND with the original ear pipeline
unchanged. The control reproduced the native neutral mesh exactly. The first
candidate transferred the pre-outline sagittal guide with a compact taper; the
second fit a regularized 3D rail to the real, nonuniform stations and restricted
changes to skin-only support vertices. The center landmark stayed exact in all
axes. No connectivity, eye/lip/ear, or skin-collar coordinates changed.

| Case | 4–8 mm arc turn P90 | Worst arc turn | Max neutral move |
| --- | ---: | ---: | ---: |
| Accepted baseline | 6.18° | 14.26° | — |
| Tapered sagittal guide | 21.20° | 30.08° | 5.603 mm |
| Pinned 3D fit, first station fixed | 6.08° | 14.26° | 0.044 mm |
| Pinned 3D fit, first off-center station freed | 5.92° | 14.51° | 0.096 mm |

The last replay was valid in the full continuous MouthOpen interval on all 144
touched triangles (minimum projected area ratio 0.982 relative to old neutral),
but redistributes the turn instead of improving the peak. The worst arc-span
is centered near |X| = 9.6 mm, with ends at about 2.0 and 16.4 mm. The strongest
single vertex turn is at |X| = 3.9 mm, and another distinct turn at 62.4 mm lies
in the protected collar. The peak and a single-vertex turn are different tests.
A further pass should target the 8 mm arc-scale turn explicitly across the
chin-to-jaw transition, rather than assume a local least-squares proxy is adequate.
No native candidate, image acceptance, default change or hand-test replacement.
The replay patch is opt-in and not used by the normal generator entry point.

To reproduce the last row, from this experiment's folder:

    blender -b --python-exit-code 1 --python probes/replay_jaw_only_ownership.py -- BASE_ASSETS BASE_SOURCE_PLAN LOCAL_REPORT_JSON

## Direct 4–8 mm arc objective

The opt-in direct solve varied only depth and height at five rail stations per
side within |X| ≤ 20 mm. It kept the chin and all exterior stations fixed, used
the actual 4/8 mm arc windows as its objective, and rejected neighboring-edge
shortening >7% and new vertex turns >1° over their baseline. The same
Blender replay confirmed exact control geometry against the saved native file.

Directional peak dropped from 14.26° to 12.96°; however, arc turn P90 rose
from 6.18° to 6.97°, and the single-vertex peak increased from 11.18° to 12.18°.
Maximum movement was 0.135 mm at 36 vertices. The projected-area ratio over
the continuous MouthOpen pose interval was at least 0.99449 across 98 affected
triangles, and center XYZ, topology and protected neutral coordinates stayed
exact. These results show redistribution of the kink, not better overall
fairness. This is not a full mixed-expression, UV, visual or native-export
acceptance. Keep the existing default and hand-test version. Do not retry
this bounded position-only solve by scanning weights.

Replay: use the same command as above with
`probes/replay_jaw_direct_arc.py`.

## 双排四边面带（拒绝，默认关闭）

后续 `--quad-ribbon` 改了细分前的实际连接，不是上面的位移求解。
[六条表面路线、重跑方法及拒绝证据](README.zh-CN.md#双排四边面带)：
第 5、6 条尾段试接后，耳根偏移、邻段弯折和移动光下的斜折均未过关。
