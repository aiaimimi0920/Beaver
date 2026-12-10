"""Round the lower ear junction by routing its opening behind the pinna."""

import inspect


def lower_return_weight(lateral, depth, height):
    """Compact C1 support, measured from the first shared ear-root point."""
    def fade(value):
        t = max(0.0, min(1.0, value))
        return t * t * (3 - 2 * t)

    return (
        fade((lateral + .028) / .025)
        * fade((.037 - lateral) / .027)
        * fade((depth + .027) / .026)
        * fade((.047 - depth) / .038)
        * fade((height + .030) / .022)
        * fade((.020 - height) / .017)
    )


def fit_posterior_ear_return(data, reports):
    """Move the existing lower seam rearward, never adding a parallel return."""
    from mathutils import Vector
    from mathutils.kdtree import KDTree

    regions = data.attributes["NormalRegion"]
    allowed = {1, 2, 47, 48, 147, 148, 157, 158}
    skin_or_ear, fixed = set(), set()
    for poly in data.polygons:
        bucket = skin_or_ear if regions.data[poly.index].value in allowed else fixed
        bucket.update(poly.vertices)

    before = [v.co.copy() for v in data.vertices]
    tree = KDTree(len(before))
    for i, p in enumerate(before):
        tree.insert(p, i)
    tree.balance()

    def locate(p):
        point = Vector((p[0], p[1], p[2] - .021))
        _, i, d = tree.find(point)
        if d > 2e-6:
            raise ValueError("Missing measurable welded ear-root vertex")
        return i

    roots = [[locate(p) for p in entry["root_positions"]] for entry in reports]
    bridge = [locate(entry["lower_bridge_root_position"]) for entry in reports]
    anchors = [before[indices[0]] for indices in roots]
    offsets = {}
    for i in sorted(skin_or_ear - fixed):
        point = before[i]
        anchor = anchors[0 if point.x < 0 else 1]
        w = lower_return_weight(
            abs(point.x) - abs(anchor.x), point.y - anchor.y, point.z - anchor.z
        )
        if w > 0:
            offsets[i] = Vector((0, .0108 * w, 0))

    data.update()
    local = [(p, p.normal.copy()) for p in data.polygons
             if any(i in offsets for i in p.vertices)]
    for scale in (1.0, .875, .75, .625, .5):
        for i, d in offsets.items():
            data.vertices[i].co = before[i] + scale * d
        data.update()
        if all(p.area > 1e-12 and p.normal.dot(n) > .20 for p, n in local):
            break
    else:
        raise ValueError("Posterior ear return would invert a face")

    def runtime_anchor(i):
        p = data.vertices[i].co
        return [p.x, p.y, p.z + .021]

    for entry, ids, i in zip(reports, roots, bridge):
        entry["root_positions"] = [runtime_anchor(j) for j in ids]
        entry["lower_bridge_root_position"] = runtime_anchor(i)
        if "lower_bridge_vertex_ids" in entry:
            entry["lower_bridge_triangle_positions"] = [
                list(data.vertices[j].co) for j in entry["lower_bridge_vertex_ids"]
            ]
    counts = [sum(before[i].x * sign > 0 for i in offsets) for sign in (-1, 1)]
    if not all(counts) or not all(i in offsets for i in bridge):
        raise ValueError("Expected both lower ear returns")
    return {"moved_per_ear": counts, "scale": scale,
            "posterior_max_m": max(d.y * scale for d in offsets.values()),
            "lower_root_depth_offsets_m": [offsets[i].y * scale for i in bridge],
            "depth_only": True, "topology_unchanged": True}


def adapt_posterior_ear(pipeline, ear_source):
    marker = '        report["ear_shared_seams"] = verify_ear_seams(data, report["ear_root_fit"])'
    if pipeline.count(marker) != 1 or 'report["ear_posterior_return"]' in pipeline:
        raise ValueError("Posterior ear pipeline contract changed")
    pipeline = pipeline.replace(
        marker,
        '        from ear_silhouette import fit_posterior_ear_return\n'
        '        report["ear_posterior_return"] = fit_posterior_ear_return(data, report["ear_root_fit"])\n'
        + marker,
    )
    ear_source += "\n\n" + inspect.getsource(lower_return_weight) + "\n" + inspect.getsource(fit_posterior_ear_return)
    compile(pipeline, "<posterior ear pipeline>", "exec")
    compile(ear_source, "<posterior ear source>", "exec")
    return pipeline, ear_source

