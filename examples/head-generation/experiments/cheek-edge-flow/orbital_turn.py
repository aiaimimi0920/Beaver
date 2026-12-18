"""Depth-only fairing across the outer canthus and the upper malar ridge."""


def orbital_rows(paths, nodes, hard, *, with_bridge=False):
    """Walk four regular stations out from the fixed rim on each radial."""
    import numpy as np

    follow = {(a, b): c for l, b, r in paths for a, c in ((l, r), (r, l))}

    def extend(a, b):
        if (a, b) not in follow:
            raise ValueError("Broken orbital strip")
        return follow[a, b]

    def inward(i):
        rail = [nodes[i + 17], nodes[i]]
        for _ in range(3):
            rail.append(extend(*rail[-2:]))
        return rail[:0:-1]

    def across(a, b):
        return [extend(u, v) for u, v in zip(a, b)]

    # Three rows already cross the temple supports. Carry them down to
    # the cheek, with a buffer on each end. Never step through a pole.
    rows = [inward(i) for i in (9, 8, 7)]
    rows.insert(0, across(rows[1], rows[0]))
    for _ in range(7):
        rows.append(across(*rows[-2:]))
    for a, b, c, d in rows:
        if extend(b, a) not in hard or extend(a, b) != c or extend(b, c) != d:
            raise ValueError("Lost orbital rim")
    strip = np.asarray(rows)
    if np.unique(strip).size != strip.size or hard.intersection(strip.flat):
        raise ValueError("Overlapping or protected orbital strip")
    if not with_bridge:
        return strip
    # Continue only the two outer rails past the lower buffer. A terminal
    # mesh boundary has no support beyond it, so it must stay fixed.
    bridge = np.array(across(*strip[-2:, 2:]))
    if (
        hard.intersection(bridge)
        or np.isin(bridge, strip).any()
        or bridge[0] == bridge[1]
    ):
        raise ValueError("Invalid malar bridge")
    supported = [(a, b) in follow for a, b in zip(strip[-1, 2:], bridge)]
    if not any(supported):
        return strip, bridge[:0]
    if not all(supported) or tuple(bridge) not in follow:
        raise ValueError("Incomplete malar bridge")
    return strip, bridge


def malar_lift(strip, paths, hard, blink):
    """Ease a paired change in blink slope without shifting the open cage."""
    import numpy as np

    follow = {(a, b): c for l, b, r in paths for a, c in ((l, r), (r, l))}
    lanes = strip[-3:, 1:3]
    end = [follow[u, v] for u, v in lanes[-2:].T]
    if hard.intersection(end) or np.isin(end, strip).any() or tuple(end) not in follow:
        raise ValueError("Broken malar blink support")
    lanes = np.vstack((lanes, end))
    lift = np.array([[blink(i) for i in row] for row in lanes])
    if not np.isfinite(lift).all() or lift.min() <= 0:
        raise ValueError("Malar support outside lower blink field")
    # Use the smaller of the two second differences. A lone kink or a
    # linear field gets no boost. Taper into the surrounding skin and
    # cap the outer rail more tightly as its natural motion is smaller.
    peak = np.clip(np.diff(lift, n=2, axis=0).min(0) / 4, 0, [0.10, 0.07])
    change = np.array([[0.375], [1], [1], [0.45]]) * peak
    return {"lanes": lanes.tolist(), "lift_mm": change.tolist()}


def orbital_fit(points, triangles, cells, paths, plan, hard, blink, links, descent):
    import numpy as np

    strip, bridge = orbital_rows(paths, plan["nodes"], hard, with_bridge=True)
    # Keep the entire contact ring fixed. At the two rays where the
    # lateral liner returns into the lower lid its footprint reaches
    # one ring further. Those stations constrain the solve but never move.
    locked = np.concatenate((strip[:, 0], strip[4:6, 1]))
    active = np.setdiff1d(np.append(strip, bridge), locked)
    # The ridge moves out one station just below the corner. Match actual
    # triples in either orientation, not vertex numbers or projected lines.
    rows = np.vstack((strip[1:4, :3], strip[4:-1, 1:]))
    rails = paths[np.isin(paths, active).any(1)]
    wanted = {tuple(sorted(row)) for row in rows}
    focus = np.array([tuple(sorted(row)) in wanted for row in rails])
    if focus.sum() != len(rows):
        raise ValueError("Missing orbital station")
    tight = np.isin(rails, strip[1:5]).any(1)
    # Along the lower half of the cheek, the radial immediately inside
    # the ridge can take up its bend. Limit that return without tightening
    # the crossing (circumferential) direction at the same vertices.
    inner = np.isin(rails[:, 1], strip[7:, 1]) & np.isin(rails, strip[:, 0]).any(1)
    quads = cells[np.isin(cells, active).any(1)]
    touched = triangles[np.isin(triangles, active).any(1)]
    local = triangles[np.isin(triangles, touched).any(1)]
    front, back = links(local, hard)
    # Compact the two-ring stencil before evaluating the depth derivatives.
    ids = np.unique(np.concatenate([v.ravel() for v in (rails, local, quads)]))
    free = np.searchsorted(ids, active)
    grid = np.searchsorted(ids, quads)
    a, b, c = np.searchsorted(ids, rails).T
    i, j, k = np.searchsorted(ids, local).T
    poses = np.repeat(points[None, ids], 3, axis=0)
    poses[:, :, 2] += np.array([[0], [0.5], [1]]) * np.array(
        [blink(points[v]) for v in ids]
    )

    def unit(v):
        length = np.linalg.norm(v, axis=-1)
        return v / length[..., None], length

    def metrics(shift):
        p = poses.copy()
        p[:, free, 1] += shift
        left, u = unit(p[:, b] - p[:, a])
        right, v = unit(p[:, c] - p[:, b])
        normals, _ = unit(np.cross(p[:, j] - p[:, i], p[:, k] - p[:, i]))
        # Signed corner sine on the moving, unsplit quad plane.
        edges = np.roll(p[:, grid], -1, axis=2) - p[:, grid]
        prior = np.roll(edges, 1, axis=2)
        cross = np.cross(prior, edges)
        mean, _ = unit(cross.mean(2, keepdims=True))
        score = (cross * mean).sum(-1) / (
            np.linalg.norm(prior, axis=-1) * np.linalg.norm(edges, axis=-1)
        )
        return (
            np.linalg.norm(left - right, axis=-1),
            np.linalg.norm(normals[:, front] - normals[:, back], axis=-1),
            np.abs(np.log(u / v)),
            -score,
        )

    shift = np.zeros(len(active))
    turn, fold, spacing, corner = metrics(shift)
    # Include sharp neighbors at one tenth of the requested correction.
    # Short, already gentle turns only participate through the bounds.
    goal = turn - np.clip(turn - 0.32, 0, 0.25) * np.where(focus, 1, 0.1)
    if bridge.size:
        # Fair the radial exit and both crossing rails together. A stronger
        # lateral aim keeps the bend from simply moving to the next ring.
        end = np.isin(rails[:, 1], strip[-1, 2:])
        radial = end & np.isin(rails, strip[-1, 1]).any(1)
        lateral = end & np.isin(rails, bridge).any(1)
        if radial.sum() != 1 or lateral.sum() != 2:
            raise ValueError("Missing malar turn")
        goal[:, radial] = np.maximum(turn[:, radial] - 0.04, 0)
        goal[:, lateral] = np.maximum(turn[:, lateral] - 0.16, 0)
        tight |= inner & (rails[:, 1] == strip[-1, 1])
    # Reserve a minimum improvement on each target, so the sharpest
    # turns cannot consume the whole correction on a shared row.
    bounds = (
        turn + np.select([focus, tight, inner], [-0.003, 0.003, 0.0069], 0.011),
        fold + 0.012,
        spacing + 0.03,
        np.maximum(corner - 0.0035, -0.60),
    )
    weight = np.repeat([225, 56.25, 22.5, 450], [v.size for v in bounds])

    # Two local linearizations; solve the one-sided penalties jointly
    # rather than displacing each rail independently. Units are mm.
    def correction(shift):
        current = metrics(shift)

        def difference(values, base):
            return np.concatenate([(v - u).ravel() for v, u in zip(values, base)])

        jac = np.array(
            [
                difference(metrics(shift + dx), current) / 1e-5
                for dx in np.eye(len(active)) * 1e-5
            ]
        )
        residual = difference(current, bounds)
        error = (current[0] - goal).ravel()

        def objective(step):
            change = np.einsum("i,ij->j", step, jac)
            loss = np.maximum(residual + change, 0)
            aim = np.maximum(error + change[: turn.size], 0) * (goal < turn).ravel()
            move = shift + step
            cost = (weight * loss) @ loss + aim @ aim + 0.03 * (move @ move)
            grad = weight * loss
            grad[: turn.size] += aim
            return cost, 2 * (np.einsum("ij,j->i", jac, grad) + 0.03 * move)

        step, _, _ = descent(objective, shift.shape, 320)
        return step

    for _ in range(2):
        shift += correction(shift)
    result = metrics(shift)
    travel = np.max(abs(shift))
    if not all(np.isfinite(v).all() for v in result) or travel > 0.18:
        raise ValueError("Unstable orbital depth")
    if (result[0][:, focus] >= turn[:, focus]).any() or result[3].max() >= 0:
        raise ValueError("Unresolved orbital turn or folded corner")
    points[active, 1] += shift
    plan["orbit"] = {
        "rows": rows.tolist(),
        "strip": strip.tolist(),
        "bridge": bridge.tolist(),
        "locked": locked.tolist(),
        "max_mm": float(travel),
    }
    return active.tolist()


def malar_offsets(
    bands,
    network,
    mesh,
    calibration,
    couple,
    buffer,
    relax,
    links,
    descent,
    lid=None,
    step=None,
):
    import numpy as np
    from semantic_eye_runtime import closure_delta

    vertices = mesh.vertices
    regions = mesh.attributes["NormalRegion"].data
    skin = np.array(
        [tuple(f.vertices) for f in mesh.polygons if regions[f.index].value == 1]
    )

    def blink(i):
        x, _, z = vertices[i].co
        return 1000 * closure_delta(x, z + 0.021, "skin", calibration)

    hard = set(bands["hard"])
    pairs = skin[links(skin, hard).T]
    paths, _ = network(bands["cells"], hard)
    paths = np.asarray(paths)
    cells = np.asarray(bands["cells"])
    points = np.array([tuple(v.co) for v in vertices]) * 1000
    if lid:
        delta = mesh.attributes["MouthOpenDelta"].data
        mouth = np.array([tuple(d.vector) for d in delta]) * 1000
    offsets = {}
    for plan in bands["insets"]:
        if "orbit" not in plan:
            continue
        orbit = plan["orbit"]
        fit = malar_lift(np.asarray(orbit["strip"]), paths, hard, blink)
        orbit["blink"] = fit
        corrections = couple(fit, points, blink, paths, cells, descent)
        nodes, offsets_m = buffer(
            points, blink, corrections, orbit, paths, cells, pairs, hard, descent, relax
        )
        for i, value in zip(nodes.tolist(), offsets_m, strict=True):
            if i in offsets:
                raise ValueError("Overlapping malar blink lanes")
            offsets[i] = value
        if lid:
            upper = lid(
                points, blink, mouth, orbit, paths, cells, pairs, hard, step, descent
            )
            if len(upper) != 24 or not offsets.keys().isdisjoint(upper):
                raise ValueError("Overlapping upper lid offsets")
            offsets.update(upper)
    if len(offsets) != (120 if lid else 72):
        raise ValueError("Missing paired malar blink lanes")
    if any(
        regions[f.index].value != 1 and not offsets.keys().isdisjoint(f.vertices)
        for f in mesh.polygons
    ):
        raise ValueError("Malar buffer crosses a skin boundary")
    return offsets
