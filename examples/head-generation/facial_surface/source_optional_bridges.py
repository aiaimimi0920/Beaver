"""Adapt shape-specific bridge repair to explicit zero/paired repair requirements."""


def once(source, before, after):
    if source.count(before) != 1:
        raise ValueError("Optional bridge source contract changed: " + before[:70])
    return source.replace(before, after, 1)


def adapt_bridge_pair_source(source):
    return once(
        source,
        "    assert len(initial) in (1,2),",
        "    if not initial:\n        return []\n    assert len(initial) in (1,2),",
    )


def protect_swept_chin_support(data, before, result, rim, interior, normals):
    """Keep the rim displacement; limit legacy smoothing in its new support mesh."""
    touched = [(p, n) for p, n in zip(data.polygons, normals)
               if any(i in rim or i in interior for i in p.vertices)]
    factors = {i: 1.0 for i in interior}
    for _ in range(24):
        for i in rim:
            data.vertices[i].co = result[i]
        for i, t in factors.items():
            data.vertices[i].co = tuple(a + t * (b - a) for a, b in zip(before[i], result[i]))
        data.update()
        bad = [p for p, n in touched if p.area <= 1e-12 or p.normal.dot(n) <= 0]
        if not bad:
            return [tuple(v.co) for v in data.vertices]
        affected = {i for p in bad for i in p.vertices if i in factors}
        if not affected:
            break
        for i in affected:
            factors[i] *= .5
    raise ValueError("Chin transition cannot retain the posterior rim without inverting a face")


def adapt_ear_boundary_source(source, protect_sweep=False):
    if protect_sweep:
        import inspect
        anchor = "def fair_ear_jaw_rim(data,reports):"
        source = once(source, anchor, inspect.getsource(protect_swept_chin_support) + "\n\n" + anchor)
        source = once(source, "    safe=list(result)\n",
                      "    result=protect_swept_chin_support(data,before,result,selected,interior,normals)\n"
                      "    safe=list(result)\n")
    source = once(
        source,
        "assert len(initial_bridge_groups)==2, 'Expected two initial constrained bridges'",
        "assert len(initial_bridge_groups) in (0,2), 'Expected zero or two constrained bridges'",
    )
    source = once(
        source,
        "    bridge_groups=[list(data.polygons[i].vertices) for i in sorted(limiting_faces) if len(data.polygons[i].vertices)==3 and 40<=regions.data[i].value<50 and bridge_roots.intersection(data.polygons[i].vertices)]",
        "    limiting_bridge_indices=paired_bridge_indices(before,candidates,sorted(limiting_faces & candidates.keys()))\n"
        "    bridge_groups=[candidates[i] for i in limiting_bridge_indices]",
    )
    source = once(
        source,
        "assert len(bridge_groups)==2,('Expected symmetric constrained ear-root faces'",
        "assert len(bridge_groups) in (0,2),('Expected symmetric constrained ear-root faces'",
    )
    return once(
        source,
        "'bridge_preconditioned':True",
        "'bridge_preconditioned':bool(initial_bridge_groups)",
    )
