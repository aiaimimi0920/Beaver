"""Ease the lower blink from the outer turn to the nose, on the final skin."""


def sweep_stations(buffer, paths, hard):
    """Continue the three existing support rows, never the lid contact ring."""
    import numpy as np

    follow = {}
    for i, j, k in paths:
        for a, b in ((i, k), (k, i)):
            if follow.setdefault((a, j), b) != b:
                raise ValueError("Ambiguous lower lid continuation")
    if buffer.shape != (8, 3) or buffer.min() < 0:
        raise ValueError("Missing lower lid guide")
    rows = buffer[:2].tolist()
    for _ in range(21):
        edges = list(zip(*rows[-2:]))
        if not all(e in follow for e in edges):
            raise ValueError("Broken lower lid rail")
        rows.append([follow[e] for e in edges])
    grid = np.asarray(rows)
    if (
        not np.array_equal(grid[:8], buffer)
        or np.unique(grid).size != grid.size
        or hard.intersection(grid.flat)
    ):
        raise ValueError("Protected or displaced lower lid guide")
    for a, b, c in rows:
        first = follow.get((b, a))
        if follow.get((a, b)) != c or follow.get((a, first)) not in hard:
            raise ValueError("Detached lower lid crossing")
    # Stagger the ends. Leave the first two outer feet on the new malar
    # step, and stop the lower rows short of the mouth and static cheek.
    live = np.zeros_like(grid, dtype=bool)
    live[:, 0], live[:17, 1], live[2:8, 2] = True, True, True
    return grid[live], grid[2:6, :2]


def sweep_lower_lid(data, bands, crown, offsets, calibration, network, tools):
    """Sample the rounded previous key, then emit one correction per live vertex."""
    import numpy as np
    from semantic_eye_runtime import closure_delta

    trace, solve, links, step, descent = tools
    index = np.full(crown["source_vertices"], -1)
    live = np.delete(np.arange(len(index)), crown["retired"])
    index[live] = np.arange(len(live))
    hard, cells = set(crown["hard"]), np.asarray(crown["cells"])
    paths = np.asarray(network(cells, hard)[0])
    xyz = np.array([v.co[:] for v in data.vertices])
    regions = data.attributes["NormalRegion"].data
    faces = np.array([tuple(f.vertices) for f in data.polygons])
    skin = np.array([r.value == 1 for r in regions])
    triangles = faces[skin]
    pairs = triangles[links(triangles, hard).T]
    delta = data.attributes["MouthOpenDelta"].data
    plans = [r["orbit"] for r in bands["insets"] if "orbit" in r]
    results = []
    for panel in crown["malar_step"]["panels"]:
        side = panel["side"]
        (orbit,) = [o for o in plans if xyz[index[o["strip"][0][0]], 0] * side > 0]
        blink = orbit["blink"]
        active, center = trace(index[blink["buffer"]["nodes"]], paths, hard)
        patch = triangles[np.isin(triangles, active).any(1)]
        grid = cells[np.isin(cells, active).any(1)]
        rails = paths[np.isin(paths, active).any(1)]
        hinge = pairs[np.isin(pairs, active).any((1, 2))]
        support = np.unique(patch)
        opened = xyz[support] + [delta[i].vector[:] for i in support]
        ids = np.unique(np.r_[rails.ravel(), grid.ravel(), hinge.ravel()])
        if (
            (len(grid), len(rails), len(patch), len(hinge)) != (73, 142, 142, 239)
            or not np.array_equal(center, index[blink["lanes"]])
            or not np.array_equal(xyz[support], opened.astype(np.float32))
            or np.isin(faces[~skin], active).any()
            or np.isin(active, index[orbit["locked"]]).any()
            or np.isin(active, panel["source"]).any()
            or (xyz[ids, 0] * side <= 0).any()
        ):
            raise ValueError("Lower lid crossed a fixed support")
        base = xyz[ids]
        lift = np.array(
            [closure_delta(x, z + 0.021, "skin", calibration) for x, _, z in base]
        )
        motion = np.array([offsets.get(i, (0.0, 0.0, 0.0)) for i in ids], float)
        motion[:, 2] += lift
        closed = (base + motion).astype(np.float32).astype(float)
        local = [
            np.searchsorted(ids, part)
            for part in (active, rails, grid, patch, hinge, center)
        ]
        free = local[0]
        if (closed[free, 2] <= base[free, 2]).any():
            raise ValueError("Lower lid left the blink envelope")
        change = solve(base * 1000, (closed - base) * 1000, *local, step, descent)
        new = (closed[free] + change / 1000).astype(np.float32).astype(float)
        correction = new - base[free]
        correction[:, 2] -= lift[free]
        offsets.update(zip(active.tolist(), correction.tolist(), strict=True))
        results.append(
            {
                "side": side,
                "active": active.tolist(),
                "delta_mm": ((new - closed[free]) * 1000).tolist(),
            }
        )
    return results


def sweep_blink_fit(
    points, motion, free, paths, cells, faces, pairs, center, step, descent
):
    """Fit the entire noncontact skin in mm. Only the linear blink ships."""
    import numpy as np

    t = np.array([0.0625, 0.25, 0.5, 0.75, 1])[:, None]

    def norm(a):
        return np.sqrt((a * a).sum(-1) + 1e-20)

    def unit(a):
        return a / norm(a)[..., None]

    def chord(x, y):
        return np.degrees(norm(unit(x) - unit(y)))

    # Bilinear center diagonals and four physical corner frames. Remove
    # the rest shear before computing both stretches from the 2x2 metric.
    def tangents(q):
        a, b, c, d = np.moveaxis(q, 2, 0)
        x = np.roll(q, -1, 2) - q
        y = np.roll(q, 1, 2) - q
        return np.concatenate(((c - a)[:, :, None], x), 2), np.concatenate(
            ((d - b)[:, :, None], y), 2
        )

    a, b = tangents(points[None, cells])
    width = norm(a)
    shear = (a * b).sum(-1) / width**2
    height = norm(b - shear[..., None] * a)
    e = np.stack((cells, np.roll(cells, 1, 1)), 2).reshape(-1, 2)
    e = np.unique(np.sort(e, axis=1), axis=0)
    e = e[np.isin(e, free).any(1)]
    length = norm(points[e[:, 1]] - points[e[:, 0]])
    poses = points + t[:, :, None] * motion
    focus = np.isin(paths, center).all(1) | (
        np.isin(paths, center[:, 0]).any(1) & np.isin(paths, center[:, 1]).any(1)
    )
    middle = np.isin(cells, center).any(1)
    ring = np.isin(e, center).any(1)
    # The first eight columns contribute 22 movable supports. The last
    # eight taper to ten under the inner corner. The two zones do not overlap.
    cheek = np.isin(cells, free[:22]).any(1)
    far = np.isin(pairs, free[-10:]).any((1, 2))
    lateral = np.isin(paths, center).any(1)
    medial = np.isin(e, free[-10:]).any(1)
    live = np.isin(cells, free)
    core = live | np.roll(live, 1, 1) | np.roll(live, -1, 1)
    if focus.sum() != 12 or middle.sum() != 15:
        raise ValueError("Lost crossing lower lid stations")

    def measure(x):
        p = poses.copy()
        p[:, free] += t[:, :, None] * x.reshape(-1, 3)
        left, right = np.moveaxis(np.diff(p[:, paths], axis=2), 2, 0)
        gap = np.stack([norm(left), norm(right)], 2)
        u, v, w = np.moveaxis(p[:, pairs], 3, 0)
        hinge = chord(*np.moveaxis(np.cross(v - u, w - u), 2, 0))
        q = p[:, cells]
        l, r = tangents(q)
        s = l / width[..., None]
        u = (r - shear[..., None] * l) / height[..., None]
        a = (s * s).sum(-1)
        b = (u * u).sum(-1)
        c = (s * u).sum(-1)
        h = np.sqrt((a - b) ** 2 + 4 * c * c + 1e-16)
        lo = np.sqrt((a + b - h) * 0.5)
        hi = np.sqrt((a + b + h) * 0.5)
        cross = np.cross(l[:, :, 1:], r[:, :, 1:])
        sine = (cross * unit(cross.sum(2, keepdims=True))).sum(-1) / (
            norm(l[:, :, 1:]) * norm(r[:, :, 1:])
        )
        edge = np.roll(p[:, faces], -1, 2) - p[:, faces]
        tri = chord(edge, -np.roll(edge, 1, 2)).min(-1)
        return (
            chord(left, right),
            hinge,
            abs(np.log(gap[..., 0] / gap[..., 1])),
            -norm(p[:, e[:, 1]] - p[:, e[:, 0]]) / length,
            -sine.min(-1),
            -lo[:, :, 0],
            -lo[:, :, 1:][:, core],
            hi.max(-1),
            -tri,
        )

    n = 3 * len(free)
    prior = measure(np.zeros(n))
    # All rows are upper bounds: turn and fold chords scaled like degrees,
    # log pitch, negative edge / sine / two contractions, extension, then
    # negative minimum triangle chord. Reserve slack for a change of peak.

    def peak(a):
        return a.max(1, keepdims=True)

    guard = (2.84, 1.01, 0.044, 0.020, 0.023, 0.011, 0.017, 0.032, 1.0)
    weights = (6, 10, 128, 305, 220, 480, 250, 108, 4.2)
    margin = (3.08, 1.5, 0.008, 0.005, 0.006, 0.007, 0.004, 0.043, 0.20)
    cost = (4, 6, 290, 1450, 650, 1120, 920, 270, 24)
    turn = prior[0][-1]
    steep = turn > 22
    target = focus | steep
    desired = np.where(focus, np.where(turn > 20, 8.5, 0.4), 7.0)
    bend = np.where(
        focus, -0.09, np.where(steep, -0.05, np.where(turn > 15, 0.6, guard[0]))
    )
    zones = (ring, middle, middle, middle[:, None].repeat(4, 1)[core], middle)

    def rms(x):
        return np.sqrt((x * x).mean(1, keepdims=True))

    # First distribute the sharp turns, then guard the exits independently
    # so the aggregate score cannot hide a compressed end of the strip.
    def residual(x, polish=False):
        r = []
        factor = 0.76 if polish else 1
        for i, (v, z) in enumerate(zip(measure(x), prior)):
            change = (v - z) / t
            r.append((change - (bend if i == 0 else guard[i])) * weights[i])
            r.append(((v - peak(z)) / t + margin[i]) * cost[i])
            if i == 0:
                r.append((change[:, focus] + 0.18) * 37)
                r.append((change[:, target] + desired[target]) * 2.6 * factor)
            if i == 1:
                r.append((change[:, z[-1] > 12] + 1.3) * 1.3 * factor)
            if i in (0, 1):
                r.append(((rms(v) - rms(z)) / t + 0.16) * 50)
            if i in (5, 6, 7):
                r.append((change.mean(1) + 0.00085) * (5800 if polish else 1200))
            if 3 <= i <= 7:
                a = zones[i - 3]
                r.append(((v[:, a] - peak(z[:, a])) / t + margin[i]) * cost[i])
                if i in (5, 6):
                    r.append((change[:, a].mean(1) + 0.0017) * 800)
                    r.append(
                        (change + (0.013 if i == 5 else 0.006))
                        * (120 if i == 5 else 22)
                        * factor
                    )
            if i == 7:
                r.append((change[:, z[-1] > 1.96] + 0.07) * 44 * factor)
            if i == 8:
                r.append((change[:, z[-1] > -9] + 0.48) * 10 * factor)
            if polish:
                if i == 1:
                    r.append(((rms(v[:, far]) - rms(z[:, far])) / t + 0.071) * 269)
                if i == 2:
                    r.append(
                        ((v[:, lateral] - peak(z[:, lateral])) / t + 0.0065) * 3030
                    )
                if i == 3:
                    r.append(((v[:, medial] - peak(z[:, medial])) / t + 0.0045) * 2650)
                if i in (4, 5, 6):
                    a = cheek if i != 6 else np.repeat(cheek[:, None], 4, 1)[core]
                    r.append(((v[:, a] - peak(z[:, a])) / t + 0.003) * 2450)
        w = x.reshape(-1, 3)
        r += [
            (norm(w) - 0.30) * 280,
            (abs(w[:, 1]) - 0.102) * (172 if polish else 105),
            (-motion[free, 2] - w[:, 2] + 0.004) * 350,
            norm(w) * 2.8,
        ]
        return np.concatenate([a.ravel() for a in r])

    x = step(residual, n, descent)
    x += step(lambda y: residual(x + y, True), n, descent)
    new = ((points[free] + motion[free] + x.reshape(-1, 3)) / 1000).astype(np.float32)
    delta = new.astype(float) * 1000 - points[free] - motion[free]
    result = measure(delta)
    if (
        not all(np.isfinite(v).all() for v in result)
        or norm(delta).max() >= 0.32
        or (motion[free, 2] + delta[:, 2] <= 0).any()
        or (result[0][:, focus] >= prior[0][:, focus]).any()
        or any(
            (peak(result[i]) > peak(prior[i]) + 1e-8).any() for i in range(len(prior))
        )
        or any(
            (peak(result[i][:, mask]) >= peak(prior[i][:, mask])).any()
            for i, mask in enumerate(zones, 3)
        )
    ):
        raise ValueError("Unstable lower lid redistribution")
    return delta
