"""Verify the wider support experiment against the actual accepted authoring cage."""
from pathlib import Path
import json
import sys
import bpy

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from authored_jaw_band import retime_authored_jaw_band


def main():
    blend=Path(sys.argv[sys.argv.index("--")+1])
    bpy.ops.wm.open_mainfile(filepath=str(blend),load_ui=False,use_scripts=False)
    m=bpy.data.objects["Face shell editable half"].data
    points=[tuple(x.co) for x in m.vertices]
    original=points.copy()
    faces=[tuple(f.vertices) for f in m.polygons]
    # Frozen cage landmarks: posterior chin center and before ear attachment.
    assert points[353][0]==0 and 1.56<points[41][2]<1.58
    try:
        stats=retime_authored_jaw_band(points,faces,353,41)
    except ValueError as exc:
        assert points==original, "A rejected band must leave the cage intact"
        print("AUTHORED_JAW_BAND_REJECT",exc,flush=True)
    else:
        assert points[353]==original[353] and points[41]==original[41]
        assert all(p==q for p,q in zip(points,original) if abs(q[0])<1e-8 or q[2]>1.5696)
        assert any(p!=q for p,q in zip(points,original))
        print("AUTHORED_JAW_BAND_CAGE",json.dumps(stats,sort_keys=True),flush=True)


if __name__=="__main__":
    main()
