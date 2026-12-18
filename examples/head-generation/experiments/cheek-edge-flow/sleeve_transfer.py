"""Install the lower-face disks and fit their shared surrounding skin."""


def sleeve_mates(points, active, free, plans):
    """Match the two new charts by construction, old support by unique reflection."""
    import numpy as np

    left, right = (p["inside"] for p in plans)
    match = dict(zip(left, right, strict=True))
    old = np.setdiff1d(active, left)
    available = np.setdiff1d(free, right)
    available = available[points[available, 0] > 0.01]
    delta = points[old, None] * [-1, 1, 1] - points[available]
    close = np.linalg.norm(delta, axis=2) < 0.05
    if not (close.sum(1) == 1).all() or (close.sum(0) > 1).any():
        raise ValueError("Ambiguous chin mirror")
    match.update(zip(old, available[close.argmax(1)], strict=True))
    return np.array([match[i] for i in active])


def write_skin_disk(
    bm,
    vertices,
    region,
    delta,
    layers,
    before,
    target,
    inside,
    rim,
    transfer,
    *,
    retire=None,
    sectors=None,
    keep_matching=False,
    skin_tag=1,
):
    """Replace a single skin chart, preserving its oriented boundary and all layers."""
    import numpy as np

    def boundary(rows):
        lines = [(a, b) for row in rows for a, b in zip(row, row[1:] + row[:1])]
        edges = set(lines)
        if len(edges) != len(lines):
            raise ValueError("Overlapping skin sectors")
        return edges - {(b, a) for a, b in edges}

    old = set(before.flat)
    factor = {3: 1, 4: 2}[before.shape[1]]
    # A concave disk can enclose all three IDs of an exterior half-quad.
    # When the caller supplies oriented triangles, use that exact footprint.
    exact = set(map(tuple, before)) if factor == 1 else None
    src = sorted(
        {
            f
            for i in old
            for f in vertices[i].link_faces
            if all(v.index in old for v in f.verts)
            and (exact is None or tuple(v.index for v in f.verts) in exact)
        },
        key=lambda f: f.index,
    )
    if len(src) != factor * len(before) or any(len(f.verts) != 3 for f in src):
        raise ValueError("Unexpected skin disk")
    original = [[v.index for v in f.verts] for f in src]
    if exact is not None and exact != set(map(tuple, original)):
        raise ValueError("Source triangles do not match skin disk")
    labels = [f[region] for f in src]
    if sectors is None:
        if skin_tag == 2 and (exact is None or len(before) != 2 or len(inside)):
            raise ValueError("Only a traced diagonal may change within the underside")
        if skin_tag not in (1, 2) or any(tag != skin_tag for tag in labels):
            raise ValueError("Unexpected skin region")
        regions = [skin_tag] * len(target)
    else:
        # Only an exact, traced double chart can cross the chin fold.
        prior, regions = sectors
        if (
            exact is None
            or not np.array_equal(original, before)
            or not np.array_equal(labels, prior)
            or set(labels) != {1, 2}
            or set(regions) != {1, 2}
            or len(regions) != len(target)
        ):
            raise ValueError("Changed chin sector labels")
    border = boundary(original)
    if len(border) != len(rim) or {a for a, _ in border} != set(rim):
        raise ValueError("Skin disk has a split border")
    recycled = old - set(rim)
    added = set(inside) - recycled
    vacant = recycled - set(inside)
    if (
        (vacant and (retire is None or added or not vacant.isdisjoint(retire)))
        or added != set(range(len(vertices), len(vertices) + len(added)))
        or set(target.flat) != (old - vacant) | added
        or len(target) != len(src) + 2 * (len(added) - len(vacant))
    ):
        raise ValueError("Invalid skin disk interior")
    if boundary(target.tolist()) != border:
        target = target[:, ::-1]
    if boundary(target.tolist()) != border:
        raise ValueError("Skin replacement changed the oriented boundary")

    perimeter = set(map(frozenset, border))
    edges = {
        e
        for f in src
        for e in f.edges
        if frozenset(v.index for v in e.verts) not in perimeter
    }
    crease = bm.edges.layers.float.get("crease_edge")
    if any(
        not e.is_manifold
        or not e.smooth
        or e.seam
        or (crease and e[crease])
        or not set(e.link_faces) <= set(src)
        for e in edges
    ):
        raise ValueError("Skin disk crosses protected edges")
    if any(not set(vertices[i].link_faces) <= set(src) for i in recycled):
        raise ValueError("Interior skin sample has external support")
    ((mat, smooth),) = {(f.material_index, f.smooth) for f in src}
    uv = {}
    for f in src:
        for loop in f.loops:
            row = np.array([loop[layer].uv[:] for layer in layers])
            if not np.array_equal(uv.setdefault(loop.vert.index, row), row):
                raise ValueError("Split UV inside skin disk")

    def uv_area(rows):
        coords = np.array([[uv[i][0] for i in tri] for tri in rows])
        return np.linalg.det(coords[:, 1:] - coords[:, :1])

    old_area = uv_area(original)
    pos, motion, maps = transfer(uv, np.asarray(original))
    uv.update(zip(inside, maps, strict=True))
    area = np.r_[old_area, uv_area(target)]
    if sectors is not None:
        area *= np.where(np.r_[labels, regions] == 1, 1, -1)
    if not np.all(area * np.sign(area[0]) > 1e-10):
        raise ValueError("Folded skin UV")
    # A moving panel can slide through many existing triangles while
    # replacing only a few. Recreating all of them would change the first
    # incident loop of otherwise untouched fans. Blender uses that loop
    # as the reference axis for the shape key's split normal.
    retained = {}
    if keep_matching:
        if exact is None or sectors is not None or added or vacant:
            raise ValueError("Expected an equal-cost moving disk")
        targets = set(map(tuple, target))
        retained = {
            tuple(row): face
            for row, face in zip(original, src, strict=True)
            if tuple(row) in targets
        }
    for row, face in zip(original, src, strict=True):
        if tuple(row) not in retained:
            bm.faces.remove(face)
    for edge in edges:
        if not edge.link_faces:
            bm.edges.remove(edge)
    for i, p, move in zip(inside, pos, motion, strict=True):
        if i >= len(vertices):
            vertices.append(bm.verts.new(p, vertices[inside[0]]))
        vertices[i].co = p
        vertices[i][delta] = move
    bm.verts.index_update()
    for tri, tag in zip(target, regions, strict=True):
        f = retained.pop(tuple(tri), None)
        if f is None:
            f = bm.faces.new([vertices[i] for i in tri])
        f[region], f.material_index, f.smooth = int(tag), mat, smooth
        for loop in f.loops:
            for layer, value in zip(layers, uv[loop.vert.index], strict=True):
                loop[layer].uv = value
    if retained:
        raise ValueError("Missing retained skin triangle")
    if vacant:
        # Delay compaction until both disks are installed. Any other
        # caller still has to preserve every original vertex slot.
        retire.update(vacant)
    return [[tag, *row] for tag, row in zip(labels, original, strict=True)]


def weave_chin(
    bm, bands, forks, region, delta, layers, blink, network, links, descent, steps
):
    import numpy as np

    (
        trace,
        chart,
        layout,
        harmonic,
        install,
        mates,
        fit,
        visible,
        outline,
        guides,
        sleeve_nodes,
        sleeve_pressure,
        surround_nodes,
        surround_pressure,
        envelope,
        mouth,
        mouth_steps,
        shoulder_domain,
        cheek_entry_pressure,
        balance_nodes,
        balance_pressure,
        transition,
        transition_steps,
        finish,
        arc,
        quality,
    ) = steps
    bm.verts.index_update()
    bm.faces.index_update()
    vertices = list(bm.verts)
    hard = set(bands["hard"])
    cells = bands["cells"]
    paths, _ = network(cells, hard)
    plans = []
    retired = set()
    for side in (-1, 1):
        (fork,) = [p for p in forks if p["side"] == side]
        incoming = trace(cells, paths, fork)[:, ::-1]
        field, roof = chart(cells, incoming, hard)
        added = np.arange(len(vertices), len(vertices) + 7)
        before, after, inside, rails = layout(field, roof, incoming, added)
        rim, weights = harmonic(after, inside)
        footprint = set(map(frozenset, before))
        removed = [(i, q) for i, q in enumerate(cells) if frozenset(q) in footprint]
        if (
            len(removed) != 29
            or not set(before.flat) <= set(bands["free"])
            or any(i in retired for i, _ in removed)
        ):
            raise ValueError("Invalid sleeve footprint")

        def extend(uv, _, weights=weights, rim=rim):
            return (
                weights @ np.array([vertices[i].co[:] for i in rim]),
                weights @ np.array([vertices[i][delta][:] for i in rim]),
                np.einsum("ij,jkl->ikl", weights, np.array([uv[i] for i in rim])),
            )

        target = after[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3)
        source = install(
            bm, vertices, region, delta, layers, before, target, inside, rim, extend
        )
        retired.update(i for i, _ in removed)
        plans.append(
            {
                "side": side,
                "inside": inside.tolist(),
                "rim": rim.tolist(),
                "removed": removed,
                "source": source,
                "cells": after.tolist(),
                "rails": rails.tolist(),
            }
        )
        if side < 0:
            guides_left = field, np.r_[after[21:28, 3], after[27, 2]]
    if any(v.index != i for i, v in enumerate(vertices)):
        raise ValueError("Chin changed vertex order")
    cells[:] = [q for i, q in enumerate(cells) if i not in retired]
    cells.extend(q for plan in plans for q in plan["cells"])

    def snapshot():
        bm.verts.index_update()
        bm.faces.index_update()
        routes, _ = network(cells, hard)
        points = np.array([v.co[:] for v in vertices]) * 1000
        motion = np.array([v[delta][:] for v in vertices]) * 1000
        skin = np.array(
            [[v.index for v in f.verts] for f in bm.faces if f[region] in (1, 2)]
        )
        return points, motion, skin, np.array(cells), np.array(routes)

    points, motion, skin, grid, stations = snapshot()
    free = np.unique(bands["free"])
    protected = {
        v.index
        for v in vertices
        if v.is_boundary
        or not v.is_manifold
        or any(f[region] not in (1, 2) for f in v.link_faces)
    }
    for row in bands["profile"]:
        protected.update(row["arc"] + row["bridge"])
    for row in bands["commissures"]:
        protected.update(row["nodes"][i] for i in (0, 1, 5))
    free = np.setdiff1d(free, list(protected))

    def adjust(left, available, reports, pressure, *inputs, stencil=None):
        right = mates(points, left, available, plans)
        if not set(right) <= set(available) | set(plans[1]["inside"]):
            raise ValueError("Missing opposite skin station")
        shift, cost, count = fit(
            points,
            motion,
            *(stencil if stencil is not None else (skin, grid, stations)),
            left,
            hard,
            links,
            descent,
            visible if stencil is None else None,
            outline,
            pressure,
            *inputs,
        )
        for report, active, offset in zip(
            reports, (left, right), (shift, shift * [-1, 1, 1]), strict=True
        ):
            if (hard | protected).intersection(active):
                raise ValueError("Chin reached a protected boundary")
            for i, p in zip(active, points[active] + offset, strict=True):
                if max(abs(blink(points[i])), abs(blink(p))) > 1e-7:
                    raise ValueError("Lower face entered the blink envelope")
                vertices[i].co = p / 1000
                points[i] = p
            report.update(
                active=active.tolist(),
                cost=cost,
                steps=count,
                peak_mm=float(np.linalg.norm(offset, axis=1).max()),
            )

    left = sleeve_nodes(points, grid, free, hard, plans[0])
    adjust(left, free, plans, sleeve_pressure, plans[0], paths, *guides_left, guides)
    available = surround_nodes(points, free, bands, plans, protected)
    surround = [{"side": side} for side in (-1, 1)]
    adjust(
        available[points[available, 0] < 0],
        available,
        surround,
        surround_pressure,
        np.array([p["rails"] for p in plans]),
        envelope,
    )
    bands["sleeves"] = plans
    bands["surround"] = surround
    # Do not let the soon-to-be-retired spokes pull the outer cheek backward.
    # The next solve can now fit both oral poses against the incoming tangents.
    points, motion, skin, grid, stations = snapshot()
    chart_for, *mouth_steps = mouth_steps
    guides = bands["commissures"]
    charts = [chart_for(cells, hard, row) for row in guides]
    left, stencil = shoulder_domain(
        points, free, charts[0], guides[0]["nodes"][6:], skin, grid, stations
    )
    reports = [{"side": side} for side in (-1, 1)]
    adjust(left, free, reports, cheek_entry_pressure, stencil=stencil)
    bands["shoulders"] = reports
    mouth(
        bm,
        vertices,
        bands,
        region,
        delta,
        layers,
        blink,
        network,
        links,
        descent,
        install,
        fit,
        charts,
        *mouth_steps,
    )
    # Rebuild the stencil: the oral charts recycled vertices and changed
    # both the real export diagonals and the through paths at their borders.
    points, motion, skin, grid, stations = snapshot()
    left = balance_nodes(points, free, bands)
    reports = [{"side": side} for side in (-1, 1)]
    adjust(
        left,
        free,
        reports,
        balance_pressure,
        envelope,
        plans[0],
        bands["mouth_ribbons"][0],
    )
    bands["equalization"] = reports
    transition(
        bm,
        vertices,
        bands,
        region,
        delta,
        layers,
        blink,
        network,
        links,
        descent,
        install,
        fit,
        snapshot,
        transition_steps,
    )
    points, motion, skin, grid, stations = snapshot()
    finish(
        points,
        motion,
        skin,
        grid,
        stations,
        free,
        bands,
        adjust,
        arc,
        quality,
        envelope,
    )
