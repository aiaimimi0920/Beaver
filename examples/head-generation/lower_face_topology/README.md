# Lower-face retopology candidate (v7)

This isolated example rebuilds lower-face edge flow on Beaver's existing parametric face surface. It does not change the production generator: the example's default topology remains v3, and v7 must be selected explicitly. The v7 comparison uses v6 as its preceding candidate.

The two inputs are reproducible repository fixtures, not an external character mesh. Neither private assets nor rendered outputs are needed. v7 smooths the transition below the eye while retaining v6's reduction in the lower-face quad bands and preserving the lip and seam tolerances. The lateral chin is still pointed; this is a candidate, not a production or animation acceptance. UV, expression weights, and runtime behavior are outside the current check.

From the repository root:

~~~powershell
python -B -m unittest discover -s examples/head-generation/lower_face_topology -p 'test_*.py' -v
blender -b --python-exit-code 3 --python examples/head-generation/lower_face_topology/blender_compare_v7.py -- --out output/lower-face-topology-v7
~~~

Use Python 3.12 and Blender 4.3.2. The comparison writes a JSON report and paired renders. Do not add these generated files to the repository.
