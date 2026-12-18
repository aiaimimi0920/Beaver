"""Compare exported skin after rebuilding the oral collar, then fitting the chin and lids."""

import argparse
import json
from pathlib import Path

import numpy as np
from compare_surface_finish import measures
from malar_audit import blink_plate, blink_side
from mouth_audit import norm
from physical_turn import arc_turns
from profile_projection import contour
from ribbon_glb import primitive
from verify_lip_transition import plate, verify
from verify_profile import load_export, rail_stats


def same_surface(before, after):
    """No vertex or chart replacement during the final shape and key adjustment."""
    assert before.hard == after.hard
    for name in ("rows", "cells", "paths", "faces"):
        np.testing.assert_array_equal(getattr(before,name),getattr(after,name))
    np.testing.assert_array_equal(before.moves[0],after.moves[0])

    def layers(d):
        _, tri, _, _, maps = primitive(d.folder / "semantic_face_export.glb")
        assert len(maps)==3
        return np.stack([uv[tri] for uv in maps])

    old_uv,new_uv=layers(before),layers(after)
    np.testing.assert_array_equal(old_uv[[0,2]],new_uv[[0,2]])
    change=after.points-before.points
    allowed=set()
    mirror=[-1,1,1]
    errors=[]
    for name in ("chin_arcs","front_support"):
        a,b=sorted(after.bands[name],key=lambda row:row["side"])
        assert [a["side"],b["side"]]==[-1,1]
        left,right=[np.array(row["active"]) for row in (a,b)]
        assert len(left)==len(right) and (before.points[left,0]<0).all()
        assert norm(before.points[left]*mirror-before.points[right]).max()<.05
        diff=norm(change[left]*mirror-change[right]).max()
        errors.append(float(diff))
        assert diff<.0003
        allowed.update(left)
        allowed.update(right)
    assert not allowed.intersection(after.hard)
    for name in ("lip_transitions","mouth_ribbons"):
        for plan in after.bands[name]:
            assert not allowed.intersection(plan["inside"]+plan["rim"])
    changed=np.flatnonzero(norm(change)>0)
    assert len(changed) and set(changed)<=allowed
    assert norm(change).max()<.55
    # UV2 is the *planar* faceuv field regenerated from the final basis.
    # Freezing it on a moved chin would pull the baked SDF off its surface.
    mask=np.isin(after.faces,changed)
    np.testing.assert_array_equal(old_uv[1,~mask],new_uv[1,~mask])
    for data,uv in ((before,old_uv),(after,new_uv)):
        x,_,z=data.points[data.faces[mask]].T
        mapped=np.column_stack((.5+x/235,1-(z+21-1500)/310))
        np.testing.assert_allclose(uv[1,mask],mapped.clip(0,1),rtol=0,atol=1.e-7)
    return {"moved":len(changed),"mirror_error_mm":errors,"peak_mm":float(norm(change).max()),
            "unchanged_uv1_uv3_triangles":len(after.faces),"projected_uv2_corners":int(mask.sum()),
            "unchanged_mouth_vectors":len(after.points)}


def chin_pose(d,t):
    p=d.points+t*d.moves[0]
    # The halves share the same fixed final point. The middle is a crease:
    # measuring two incident edges here does NOT add a four-way station.
    np.testing.assert_array_equal(d.rows[0,:,-1],d.rows[1,:,-1])
    assert set(d.rows[0,:,-1])<=d.hard
    lines=np.column_stack((d.rows[0],d.rows[1,:,-2::-1]))
    end=d.rows.shape[-1]
    contact=measures(p,lines[:,end-2:end+1])[0]
    halves=[]
    for side,rows in zip((-1,1),d.rows,strict=True):
        stats=rail_stats(p,rows,side)
        halves.append({
            "side":side,"cross_deg":max(stats["cross_turn_deg"]),
            "half_4_8mm_deg":arc_turns(p,rows,(4,8)).tolist(),
            "contour_min_max_std":contour(p,d.faces,side).tolist(),
        })
    return {"seam_deg":contact.tolist(),"through_4_8mm_deg":arc_turns(p,lines,(4,8)).tolist(),
            "halves":halves}


def compare_chin(before,after):
    poses=[]
    for t in np.linspace(0,1,17):
        a,b=chin_pose(before,t),chin_pose(after,t)
        for key in ("seam_deg","through_4_8mm_deg"):
            assert np.all(np.array(b[key])<a[key]),(key,t)
        for old,new in zip(a["halves"],b["halves"],strict=True):
            assert new["cross_deg"]<old["cross_deg"]
        poses.append({"open":float(t),"before":a,"after":b})
    for i in range(2):
        a,b=(np.array([r[k]["halves"][i]["contour_min_max_std"] for r in poses])
             for k in ("before","after"))
        # The maximum reverse over the whole performance matters. Do not
        # assume every late pose has a smaller reverse than the prior key.
        assert b[:,0].min()>max(-.65,a[:,0].min()) and b[:,0].mean()>a[:,0].mean()
        assert b[:,1].max()<a[:,1].max() and b[0,0]>a[0,0]
    return poses


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ("original","support","fitted"):
        parser.add_argument(k+"_report",type=Path)
        parser.add_argument(k+"_dir",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--plate",type=Path)
    parser.add_argument("--lip-plate",type=Path)
    args=parser.parse_args()
    original=load_export(args.original_report,args.original_dir)
    before=load_export(args.support_report,args.support_dir)
    after=load_export(args.fitted_report,args.fitted_dir)
    result={
        "sha256":[d.sha256 for d in (original,before,after)],
        "topology":same_surface(before,after),
        "chin":compare_chin(before,after),
        "blink":[blink_side(before,after,side) for side in (-1,1)],
        "lip":[verify(original,after,plan) for plan in after.bands["lip_transitions"]],
    }
    if args.plate:
        blink_plate(before,after,result["blink"][0],args.plate)
    if args.lip_plate:
        plate(original,after,result["lip"][0],args.lip_plate)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result,file,indent=2,allow_nan=False)
    print("FACE_FINISH",result["sha256"],result["topology"])


if __name__=="__main__":
    main()
