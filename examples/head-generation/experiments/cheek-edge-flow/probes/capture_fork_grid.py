"""Blender: trace the trusted span01 or fork04 plan to the GLB. Never save a mesh."""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from field_intersections import model
from replay_runtime_geometry import main as replay


def main():
    directory, _plan, dst = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    sys.argv.pop()
    layers = {}

    def record(label, bm, faces):
        bm.verts.index_update()
        if label == "base":
            # Ear simplification later renumbers even untouched facial vertices.
            origin = bm.verts.layers.int.new("GridVertex")
            source = bm.faces.layers.int.new("GridCell")
            faces = list(bm.faces)
            for v in bm.verts:
                v[origin] = v.index + 1
            k = 0
            for f in faces:
                if len(f.verts) == 4:
                    k += 1
                    f[source] = k
        layers.setdefault(label, []).extend(
            [v.index for v in f.verts] for f in faces if len(f.verts) == 4
        )

    def adapt(folder, code, scope):
        scope.update(record=record, trace=lambda *args: None, layers=layers)
        for marker, injection in [
            (
                "        bmesh.ops.triangulate(bm, faces=list(bm.faces)",
                "        record('base', bm, list(bm.faces))",
            ),
            (
                "                bmesh.ops.triangulate(bm, faces=radial",
                "                record('chart', bm, radial + created)",
            ),
        ]:
            if code.count(marker) != 1:
                raise ValueError(f"Unexpected pipeline at {marker}")
            code = code.replace(marker, injection + "\n" + marker)
        return (
            code
            + """
        layers['fork'] = [q for row in report.get('chin_fork_transfer', []) for q in row['cells']]
        layers['end'] = [list(v.co) for v in data.vertices]
        layers['origin'] = [v.value - 1 for v in data.attributes['GridVertex'].data]
        layers['source'] = [v.value - 1 for v in data.attributes['GridCell'].data]
        layers['tri'] = [list(f.vertices) for f in data.polygons]
"""
        )

    replay(adapt=adapt)
    xyz, tri, native, regions, *_ = model(directory)
    p = np.array(layers.pop("end"))
    if not np.array_equal(layers.pop("tri"), native) or not np.array_equal(
        p[native], xyz[tri]
    ):
        raise ValueError("Replayed vertex order or geometry differs from export")
    if len(layers["chart"]) != 48 or len(layers["fork"]) not in (0, 24):
        raise ValueError("Missing generated face bands")
    result = dict(
        points=p.tolist(), faces=native.tolist(), regions=regions.tolist(), **layers
    )
    with dst.open("x", encoding="utf-8") as file:
        json.dump(result, file, allow_nan=False)
    print("MATCH", len(p), len(tri), {k: len(v) for k, v in layers.items()})


if __name__ == "__main__":
    main()
