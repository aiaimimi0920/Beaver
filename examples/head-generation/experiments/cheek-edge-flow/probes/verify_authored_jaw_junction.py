"""Reproduce the neutral junction gate and inspect the real all-quad continuation."""
from collections import Counter, defaultdict
from pathlib import Path
import sys
import bpy

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from authored_jaw_junction import rebuild_authored_jaw_junction, _quadrangulations


def edge(a,b):
    return tuple(sorted((a,b)))


def check_combinatorics():
    octagon=list(range(8))
    expected={edge(a,b) for a,b in zip(octagon,octagon[1:]+octagon[:1])}
    for solution in _quadrangulations(octagon):
        assert len(solution)==3 and all(len(set(f))==4 for f in solution)
        ordered=Counter((a,b) for f in solution for a,b in zip(f,f[1:]+f[:1]))
        use=Counter()
        for (a,b),n in ordered.items():use[edge(a,b)]+=n
        assert {k for k,n in use.items() if n==1}==expected
        assert max(use.values())==2
        assert all(ordered[a,b]==ordered[b,a] for a,b in use if use[a,b]==2)


def main():
    check_combinatorics()
    blend=Path(sys.argv[sys.argv.index("--")+1])
    bpy.ops.wm.open_mainfile(filepath=str(blend),load_ui=False,use_scripts=False)
    m=bpy.data.objects["Face shell editable half"].data
    v=[tuple(x.co) for x in m.vertices]
    f=[tuple(x.vertices) for x in m.polygons]
    # Measured baseline cage, explicitly fail if not the intended fixture.
    ids=(353,354,355,356,357,34,41,54,67)
    adjacency=defaultdict(list)
    for j,face in enumerate(f):
        for a,b in zip(face,face[1:]+face[:1]):adjacency[edge(a,b)].append(j)
    assert all(len(adjacency[edge(a,b)])==1 for a,b in zip(ids,ids[1:]))
    assert tuple(map(len,(f[306],f[309],f[310])))==(3,4,4)
    baseline=v.copy()
    try:
        rebuild_authored_jaw_junction(v,[f[306]],[f[309],f[310]],
                                      [(),(),(),(352,),(356,357)],(0,0,0,27,34,41),allow_interior=True)
    except ValueError as exc:
        assert str(exc).startswith("No non-regressing all-quad junction:")
        assert v==baseline, "Rejected construction mutated the authored cage"
        print("AUTHORED_JUNCTION_REJECT",exc,flush=True)
    else:
        raise AssertionError("Recheck this candidate on the whole pipeline")
    incoming=edge(357,34)
    prior=None
    strip=[]
    while True:
        candidates=set(adjacency[incoming])-{prior}
        if not candidates:break
        assert len(candidates)==1
        face_id=candidates.pop()
        assert face_id not in strip
        strip.append(face_id)
        poly=f[face_id]
        assert len(poly)==4
        j=next(j for j in range(4) if edge(poly[j],poly[(j+1)%4])==incoming)
        incoming=edge(poly[(j+2)%4],poly[(j+3)%4])
        prior=face_id
    assert len(strip)==16 and incoming==(222,223)
    print("AUTHORED_JUNCTION_PROPAGATION",len(strip),incoming,flush=True)


if __name__=="__main__":
    main()
