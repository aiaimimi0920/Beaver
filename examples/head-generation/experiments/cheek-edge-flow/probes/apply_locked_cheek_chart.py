"""Apply a late, opt-in fixed-rim cheek chart to the generated mesh."""
def apply_locked_cheek_chart(mesh, ears, pinna_prior_normals, calibration=None):
    import bmesh
    from collections import Counter
    if mesh.shape_keys:
        raise ValueError("Expected unshaped runtime mesh")
    report = evaluate_snapshot(
        capture_chart(mesh, ears, pinna_prior_normals, calibration),
        triangle_mix_floor if calibration is not None else None,
    )
    report["blink_and_mixed_guard"] = calibration is not None
    patches = report.pop("patches")
    if not patches:
        return {**report, "applied":False}
    bm=bmesh.new()
    try:
        bm.from_mesh(mesh)
        bm.verts.ensure_lookup_table()
        old=tuple(bm.verts)
        region=bm.faces.layers.int["NormalRegion"]
        uv=tuple(bm.loops.layers.uv.values())
        for p in patches:
            center=old[p["center"]]
            faces=list(center.link_faces)
            rim={old[i] for i in p["rim"]}
            assert {v for f in faces for v in f.verts}-{center}==rim
            assert all(f[region]==1 for f in faces)
            mat, smooth=faces[0].material_index,faces[0].smooth
            data={}
            for f in faces:
                for l in f.loops:
                    point=tuple(l[layer].uv.copy() for layer in uv)
                    if l.vert in data:
                        assert all((u-v).length<=1e-6 for u,v in zip(data[l.vert],point))
                    else:
                        data[l.vert]=point
            bm.verts.remove(center)
            for triangle in p["replacement"]:
                f=bm.faces.new(tuple(old[i] for i in triangle))
                f[region]=1
                f.material_index=mat
                f.smooth=smooth
                for l in f.loops:
                    for layer,value in zip(uv,data[l.vert]):
                        l[layer].uv=value
        bm.verts.index_update()
        mapping={i:v.index for i,v in enumerate(old) if v.is_valid}
        normals={(mapping[i],r):n for (i,r),n in pinna_prior_normals.items()}
        bridges=[(ear,[mapping[i] for i in ear["lower_bridge_vertex_ids"]])
                 for ear in ears if "lower_bridge_vertex_ids" in ear]
        assert all([tuple(bm_vert.co) for bm_vert in (old[i] for i in ear["lower_bridge_vertex_ids"])]
                   ==[tuple(mesh.vertices[i].co) for i in ear["lower_bridge_vertex_ids"]] for ear,_ in bridges)
        assert len(mapping)==len(old)-len(patches)
        assert len(bm.faces)==len(mesh.polygons)-2*len(patches)
        bm.normal_update()
        bm.to_mesh(mesh)
        mesh.update()
        pinna_prior_normals.clear()
        pinna_prior_normals.update(normals)
        for ear,ids in bridges:
            ear["lower_bridge_vertex_ids"]=ids
        return {**report,"applied":True,"removed_vertices":len(patches),
                "removed_triangles":2*len(patches),"remapped_prior_normals":len(normals),
                "picked_sides":dict(Counter(p["side"] for p in patches)),
                "sampled_worst_mm":max(p["sampled_max_mm"] for p in patches)}
    finally:
        bm.free()
