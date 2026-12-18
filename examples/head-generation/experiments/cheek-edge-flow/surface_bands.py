"""Bi-directional curve network solve on generated skin quads (millimetres)."""


def surface_network(cells, protected=()):
    from collections import defaultdict

    across = defaultdict(dict)
    for face in cells:
        for i, b in enumerate(face):
            left, right = face[i - 1], face[(i + 1) % 4]
            for a, c in ((left, right), (right, left)):
                fan = across[b].setdefault(a, {})
                if c in fan:
                    raise ValueError("Repeated surface sector")
                fan[c] = face[(i + 2) % 4]
    paths = []
    for b, fans in sorted(across.items()):
        if b in protected or len(fans) != 4 or any(len(f) != 2 for f in fans.values()):
            continue
        for a, sides in sorted(fans.items()):
            (c,) = fans.keys() - sides.keys() - {a}
            if a < c:
                paths.append((a, b, c))
    # Opposite sides of the very same two quads, NOT the closest spatial
    # neighbour. Couple both their turn and their longitudinal stretch.
    index = {p: i for i, p in enumerate(paths)}
    pairs = []
    for i, (a, b, c) in enumerate(paths):
        for v, u in across[b][a].items():
            w = across[b][c][v]
            key = (min(u, w), v, max(u, w))
            if key in index and i < index[key]:
                pairs.append((i, index[key], 1 if u < w else -1))
    return paths, pairs


def confluence_stations(points, paths, pairs, forks):
    """Follow the cheek-facing spoke of each fork, then its two parallel rails."""
    import numpy as np

    follow = {
        (a, b): (i, c) for i, (x, b, y) in enumerate(paths) for a, c in ((x, y), (y, x))
    }
    spine = set()
    for plan in forks:
        ring = plan["ring"]
        # One half-perimeter of the authored patch, in arc length rather
        # than vertex count. Never continue through a crease or another pole.
        rim = points[ring]
        span = np.linalg.norm(np.roll(rim, 1, axis=0) - rim, axis=1).sum() / 2
        a, b = ring[8], ring[7]
        span -= np.linalg.norm(points[b] - points[a])
        if (a, b) not in follow:
            raise ValueError("Missing outgoing chin band")
        while (a, b) in follow:
            i, c = follow[a, b]
            span -= np.linalg.norm(points[c] - points[b])
            if span < 0 or i in spine:
                break
            spine.add(i)
            a, b = b, c
    return spine | {k for i, j, _ in pairs if i in spine or j in spine for k in (i, j)}


def _surface_descent(objective, shape, iterations):
    import numpy as np

    x = np.zeros(shape)
    cost, g = objective(x)
    first = cost
    history = []
    for iteration in range(iterations):
        step = -g.copy()
        back = []
        for s, y, r in reversed(history):
            a = r * np.sum(step * s)
            step -= a * y
            back.append(a)
        if history:
            s, y, r = history[-1]
            step /= r * np.sum(y * y)
        for (s, y, r), a in zip(history, reversed(back)):
            step += s * (a - r * np.sum(y * step))
        slope = np.sum(step * g)
        if -slope < 1e-8:
            break
        for k in range(20):
            dx = step * (0.5**k)
            trial, grad = objective(x + dx)
            if trial < cost + 1e-4 * (0.5**k) * slope:
                break
        else:
            raise ValueError("Failed to make progress on the surface network")
        diff = grad - g
        curvature = np.sum(dx * diff)
        if curvature > 1e-12:
            history.append((dx, diff, 1 / curvature))
            history = history[-9:]
        cost, g = trial, grad
        x += dx
    if not 0 < cost < first:
        raise ValueError("No descent for generated surface bands")
    return x, [float(first), float(cost)], iteration + 1


def _surface_links(triangles, protected):
    from collections import defaultdict

    import numpy as np

    uses = defaultdict(list)
    for face, row in enumerate(triangles):
        for first, last in zip(row, np.roll(row, 1)):
            uses[tuple(sorted((first, last)))].append(face)
    shared = [
        link
        for edge, link in uses.items()
        if len(link) == 2 and not all(t in protected for t in edge)
    ]
    return np.array(shared).T


def _surface_ops(size):
    import numpy as np

    def dot(u, v):
        return (u * v).sum(axis=-1, keepdims=True)

    def norm(u):
        return np.sqrt(np.maximum(dot(u, u), 1e-18))

    def scatter(indices, values):
        return np.stack(
            [np.bincount(indices, weights=t, minlength=size) for t in values.T],
            axis=1,
        )

    return dot, norm, scatter


def fit_surface_bands(
    points,
    motion,
    triangles,
    paths,
    pairs,
    free,
    protected=(),
    *,
    original=None,
    forks=(),
):
    import numpy as np

    dot, norm, scatter = _surface_ops(len(points))
    a, b, c = np.array(paths).T
    i, j, direction = np.array(pairs).T
    direction = direction[:, None]
    # Continue through consecutive stations of the same topological line.
    # The signed length ratio reverses with path orientation, the bend does not.
    onward = {
        (v, end): (k, s)
        for k, (u, v, w) in enumerate(paths)
        for end, s in ((u, -1), (w, 1))
    }
    along = []
    for k, (x, y, z) in enumerate(paths):
        for end, sign in ((x, -1), (z, 1)):
            if (end, y) in onward:
                other, sense = onward[end, y]
                if k < other:
                    along.append((k, other, -sign * sense))
    h, k, orientation = np.array(along).T
    orientation = orientation[:, None]
    u, v, w = triangles.T
    front, back = _surface_links(triangles, protected)

    def area(p):
        return np.cross(p[v] - p[u], p[w] - p[u])

    poses = [points, points + motion]
    normals = [area(p) for p in poses]
    basis = sum(scatter(k, normals[0]) for k in (u, v, w))
    basis /= norm(basis)
    lengths = np.full((len(points), 1), np.inf)
    for left, right in [(u, v), (v, w), (w, u)]:
        length = norm(points[left] - points[right])
        for endpoint in (left, right):
            np.minimum.at(lengths, endpoint, length)
    refine = original is not None
    damping, restraint, plane = (0.25, 0.06, 5.0) if refine else (0.61, 0.024, 1.55)
    radius = np.minimum(1.7, (0.40 if refine else 0.44) * lengths)

    # A variable is shared by every crossing and by both poses. Work in a
    # bounded tangent disc with a tighter normal range to preserve volume.
    def bends(ref):
        l, r = ref[b] - ref[a], ref[c] - ref[b]
        return norm(l / norm(l) - r / norm(r))

    focus = np.zeros((len(paths), 1), dtype=bool)
    if refine:
        focus[sorted(confluence_stations(points, paths, pairs, forks))] = True
    guard = []
    for ref in poses:
        prior = bends(ref)
        penalty = 35
        if refine:
            # Unit tangent distance = 2 sin(turn / 2). Keep gains from
            # the broad pass, but pull back steep returns that got worse.
            old = bends(original + (ref - points))
            cap = np.where((prior > old + 0.01) & (old > 0.4), old - 0.022, old + 0.002)
            # Leave less than 0.06 degrees of slack on shallow bends:
            # the peak can switch stations part way through a mouth opening.
            prior = np.minimum(cap, prior + 0.001)
            prior[focus] = np.minimum(prior[focus], 2 * np.sin(np.radians(8) / 2))
            penalty = np.where(prior > 0.4, 1920, 240)
        confidence = 0.1 + 0.9 / (1 + (prior / 0.94) ** 6)
        guard.append((confidence, prior if refine else prior + 0.004, penalty))

    # A three-way junction is not a fourth station. Straightening across
    # the pole would flatten a corner of the last quad into a triangle.
    if refine and forks:
        start, pole, end = np.array([plan["ring"][7:10] for plan in forks]).T
        bound = np.cos(np.radians(30))

    def objective(x):
        raw = np.zeros_like(points)
        raw[free] = x
        scale = 1 / np.sqrt(1 + dot(raw, raw))
        shift = scale * raw * radius
        shift -= damping * basis * dot(shift, basis)
        cost = restraint * np.sum(raw * raw)
        gradient = np.zeros_like(points)
        for ref, normal, weight, (confidence, limit, penalty) in zip(
            poses, normals, (1.0, 0.45), guard
        ):
            p = ref + shift
            l, r = p[b] - p[a], p[c] - p[b]
            dl, dr = norm(l), norm(r)
            l, r = l / dl, r / dr
            bend = l - r
            magnitude = norm(bend)
            # Do not let a nearly right-angle return dominate the longer
            # row which crosses it; still penalize any new spikes.
            excess = np.maximum(magnitude - limit, 0.0)
            step = np.log(dl / dr)
            diff = bend[i] - bend[j]
            variation = step[i] - direction * step[j]
            jerk = bend[h] - bend[k]
            taper = step[h] - orientation * step[k]
            # One energy per continuous row, plus common curvature across
            # neighbouring rows. The bend vector is invariant to reversal.
            cost += weight * (
                np.sum(confidence * bend * bend)
                + 0.13 * np.sum(step * step)
                + np.sum(penalty * excess * excess)
                + 0.22 * np.sum(diff * diff)
                + 0.14 * np.sum(variation * variation)
                + 0.04 * np.sum(jerk * jerk)
                + 0.10 * np.sum(taper * taper)
            )
            db = bend * (confidence + penalty * excess / magnitude)
            ds = 0.13 * step
            np.add.at(db, i, 0.22 * diff)
            np.add.at(db, j, -0.22 * diff)
            np.add.at(ds, i, 0.14 * variation)
            np.add.at(ds, j, -0.14 * direction * variation)
            np.add.at(db, h, 0.04 * jerk)
            np.add.at(db, k, -0.04 * jerk)
            np.add.at(ds, h, 0.10 * taper)
            np.add.at(ds, k, -0.10 * orientation * taper)
            left = (db + l * (ds - dot(l, db))) / dl
            right = (-db + r * (dot(r, db) - ds)) / dr
            grad = scatter(a, -left) + scatter(b, left - right) + scatter(c, right)
            if refine and forks:
                # Limit the interior angle of the incoming sector to
                # 30..150 degrees (soft constraint in both poses).
                x1, x2 = p[start] - p[pole], p[end] - p[pole]
                d1, d2 = norm(x1), norm(x2)
                v1, v2 = x1 / d1, x2 / d2
                cosine = dot(v1, v2)
                error = cosine - np.clip(cosine, -bound, bound)
                cost += weight * 500 * np.sum(error * error)
                g1 = 500 * error * (v2 - cosine * v1) / d1
                g2 = 500 * error * (v1 - cosine * v2) / d2
                grad += scatter(start, g1) + scatter(end, g2) - scatter(pole, g1 + g2)
            # Signed area and local tangent planes are constraints, not
            # substitutes for measuring the two families of curves.
            cur = area(p)
            base = normal / norm(normal)
            unit = cur / norm(cur)
            ratio = dot(cur, base) / norm(normal)
            if ratio.min() < 0.45:
                return np.inf, None
            change = unit - base
            loss = np.minimum(ratio - 0.8, 0.0)
            # Coupled rows must carry a smooth surface too. Measure dihedrals
            # of the actual output split, excluding protected ridges. Limit
            # forces at intentional tight returns and keep the original volume.
            jump = unit[front] - unit[back]
            scale_h = 1.55 / (1 + (norm(base[front] - base[back]) / 0.60) ** 6)
            cost += weight * (
                plane * np.sum(change * change)
                + 5 * np.sum(loss * loss)
                + np.sum(scale_h * jump * jump)
            )
            du = plane * change
            np.add.at(du, front, scale_h * jump)
            np.add.at(du, back, -scale_h * jump)
            dn = (du - unit * dot(du, unit)) / norm(cur) + 5 * loss * base / norm(
                normal
            )
            dv = np.cross(p[w] - p[u], dn)
            dw = np.cross(dn, p[v] - p[u])
            gradient += weight * (
                grad + scatter(v, dv) + scatter(w, dw) - scatter(u, dv + dw)
            )
        gradient -= damping * basis * dot(gradient, basis)
        gx = scale * radius * (gradient - raw * scale**2 * dot(gradient, raw))
        return cost, 2 * (gx[free] + restraint * x)

    raw, cost, count = _surface_descent(
        objective, (len(free), 3), 240 if refine else 72
    )
    shift = raw * radius[free] / np.sqrt(1 + dot(raw, raw))
    shift -= damping * basis[free] * dot(shift, basis[free])
    return shift, cost, count


def detail_domain(points, motion, cells, paths, free, hard, forks):
    """Find crowded neighbourhoods in either pose, without crossing chin patches."""
    import numpy as np

    q, rails = np.asarray(cells), np.asarray(paths)
    degree = np.bincount(q.ravel(), minlength=len(points))
    # A three-way termination facing a fixed six-way junction can leave
    # a thin wedge even though neither pole is a regular station.
    pole = (degree[q] >= 6) & np.isin(q, list(hard))
    wedges = pole & (np.roll(degree[q], 2, axis=1) == 3)
    seeds = wedges.any(axis=1)
    for p in (points, points + motion):
        x, y = np.diff(p[rails], axis=1).transpose(1, 0, 2)
        dx, dy = (np.linalg.norm(t, axis=1) for t in (x, y))
        kink = (x * y).sum(1) < 0.91 * dx * dy
        uneven = np.maximum(dx, dy) > 2.1 * np.minimum(dx, dy)
        seeds |= np.isin(q, rails[kink | uneven]).any(1)
    protected = [v for f in forks for v in f["ring"] + f["free"]]
    active = np.setdiff1d(np.intersect1d(free, q[seeds]), protected)
    return active, wedges


def polish_surface(
    points,
    original,
    first,
    motion,
    cells,
    paths,
    free,
    tri,
    hard,
    *,
    finish=False,
    wedges=None,
    inset=None,
    fan=None,
):
    """Correct small residual kinks and guard the unsplit corners of real quads."""
    import numpy as np

    dot, norm, scatter = _surface_ops(len(points))
    a, b, c = np.array(paths).T
    q = np.asarray(cells)
    # First restore convexity. Only then ask for more clearance and fair
    # steep hinges, holding the repaired rows close to their new spacing.
    restraint, turn, barrier = (0.12, 0.14, 250) if finish else (0.025, 0.035, 100)
    pitch, crowd, tail = (0.08, 2.1, 0.12) if finish else (0.012, 0.45, 0)
    clearance, corner = (0.20, 90) if finish else (0.09, 50)
    spike_limit, penalty = (0.008, 10) if finish else (0.010, 5)
    detail = wedges is not None
    if detail:
        restraint, turn, barrier = 0.18, 0.04, 360
        pitch, crowd, tail = 0.03, 2.1, 2.8
        clearance, corner = 0.29, 180
        spike_limit, penalty = 0.008, 50
    if inset is not None:
        inside, target, lip = inset
        restraint, turn, barrier = 0.1, 0.075, 300
        pitch, crowd, tail = 0.15, 2.1, 1.8
        clearance, corner = (0.515 if lip else 0.43), 750
        spike_limit, penalty = 0.003, 55
        strength = 0.4 if lip else 19
        if fan is not None:
            strength, spike_limit, penalty = 55, 0.0025, 135
            crowd, corner = 50, 550

    def bends(p):
        l, r = p[b] - p[a], p[c] - p[b]
        return norm(l / norm(l) - r / norm(r))

    def corners(p, quad):
        i, j, k, m = quad.T
        n = np.cross(p[k] - p[i], p[m] - p[j])
        unit = n / norm(n)
        x = p[quad]
        e = np.roll(x, -1, axis=1) - x
        e /= norm(e)
        return dot(np.cross(np.roll(e, 1, axis=1), e), unit[:, None]).reshape(-1, 4)

    poses = []
    axes = []
    for t in np.linspace(0, 1, 9 if detail else 5):
        ref = points + t * motion
        now = bends(ref)
        prior = bends(original + t * motion)
        # Tangent chord lengths, not degrees. Bound backsliding relative
        # to each in-memory pass, with a stiffer barrier on the source.
        earlier = bends(first + t * motion)
        if detail:
            limit = now + 0.002
            prior = np.minimum(np.minimum(now, earlier), prior)
            # Freeze the transverse direction before the solve. Each
            # regular vertex contributes its two stations consecutively.
            if not np.array_equal(b[::2], b[1::2]):
                raise ValueError("Missing transverse station")
            l, r = ref[b] - ref[a], ref[c] - ref[b]
            tangent = l / norm(l) + r / norm(r)
            axes.append((tangent / norm(tangent))[np.arange(len(b)) ^ 1])
        elif fan is not None:
            # Only shallow bends of the new rim can take up extra turn.
            # Keep steep returns and the stationary eye-side exit tight.
            limit = now + 0.0005 + 0.002 * target * (now < 0.40)
            limit += 0.010 * fan * (now < 0.36)
            prior = limit
        elif inset is not None:
            # Give a newly completed rail room to distribute its turn,
            # but keep a tighter limit where it joins a pre-existing row.
            limit = now + 0.0005 + 0.003 * target
            prior = now + 0.004 * target
        elif finish:
            limit = np.minimum(prior + 0.004, np.minimum(now, earlier) + 0.001)
            prior = np.minimum(prior, earlier)
        else:
            limit = np.minimum(prior + 0.004, np.minimum(now + 0.002, earlier + 0.012))
        # Work only on the tail of the corner distribution.
        score = corners(ref, q)
        chosen = score.min(1) < (0.58 if inset is not None else 0.50)
        if detail:
            chosen |= wedges.any(1)
        focus = q[chosen]
        slack, cap = (0.001, 0.52) if inset is not None else (0.015, 0.46)
        floor = np.clip(score[chosen].reshape(-1, 1) - slack, clearance, cap)
        if fan is not None:
            floor.fill(0.62)
        if detail:
            floor[wedges[chosen].reshape(-1, 1)] = 0.65
        i, j, k, m = focus.T
        left, mid, right = (np.roll(focus, s, axis=1).ravel() for s in (1, 0, -1))
        spacing = np.abs(np.log(norm(ref[b] - ref[a]) / norm(ref[c] - ref[b])))
        poses.append((ref, limit, prior, spacing, floor, i, j, k, m, left, mid, right))
    edges = np.unique(
        np.sort(np.stack((q, np.roll(q, 1, axis=1)), axis=-1).reshape(-1, 2), axis=1),
        axis=0,
    )
    u, v = edges.T
    weights = 0.08 / norm(points[u] - points[v]) ** 2

    # Use the actual runtime split to constrain hard lighting changes.
    left_face, right_face = _surface_links(tri, hard)
    t1, t2, t3 = tri.T
    lights = []
    hinge = 16 if finish else 6
    for ref in (points, points + motion) if finish else (points,):
        normal = np.cross(ref[t2] - ref[t1], ref[t3] - ref[t1])
        normal /= norm(normal)
        threshold = norm(normal[left_face] - normal[right_face])
        if inset is not None:
            # Outside triangles contribute to the rim hinge but should
            # not push their own prominent anatomical folds into the patch.
            focus = (inside[left_face] | inside[right_face])[:, None]
            hinge = 160 if lip else 24
            bound = np.minimum(threshold, 0.15 if lip else 0.23)
            if fan is not None:
                # Limit change at each hinge, not just the largest in the fan.
                hinge = 4200
                bound = np.minimum(
                    threshold + 0.003, np.maximum(threshold - 0.02, 0.195)
                )
            threshold = np.where(focus, bound, threshold + 0.004)
        elif finish and not detail:
            # Normal chord 0.20..0.28 corresponds to about 11..16 degrees.
            # Ease in there, then taper off at strong anatomical returns.
            ramp = np.clip((threshold - 0.2) / 0.08, 0, 1)
            threshold -= 0.05 * ramp / (1 + (threshold / 0.53) ** 8)
        coeff = 0.32 / (1 + (threshold / 0.55) ** 6)
        if detail:
            coeff *= 0.25
        lights.append((ref, threshold, coeff))

    def objective(x):
        shift = np.zeros_like(points)
        shift[free] = x
        diff = shift[u] - shift[v]
        cost = restraint * np.sum(x * x) + np.sum(weights * diff * diff)
        g = restraint * shift + scatter(u, weights * diff) - scatter(v, weights * diff)
        if detail:
            travel = norm(x)
            extra = np.maximum(travel - 0.4, 0)
            cost += 40 * np.sum(extra**2)
            g[free] += 40 * extra * x / travel
        for index, pose in enumerate(poses):
            ref, limit, prior, spacing, floor, i, j, k, m, left, mid, right = pose
            p = ref + shift
            l, r = p[b] - p[a], p[c] - p[b]
            dl, dr = norm(l), norm(r)
            l, r = l / dl, r / dr
            bend = l - r
            length = norm(bend)
            loss = np.maximum(length - limit, 0)
            spike = np.maximum(length - prior - spike_limit, 0)
            cost += barrier * np.sum(
                loss * loss + penalty * spike * spike
            ) + turn * np.sum(bend * bend)
            gb = (barrier * (loss + penalty * spike) / length + turn) * bend
            if inset is not None:
                err = np.maximum(length - 0.30, 0) * target
                cost += strength * np.sum(err**2)
                gb += strength * err * bend / length
            if detail:
                # The two incident chords of the crossing rail span the
                # tangent with this one. Penalize drift along that crossing.
                axis = axes[index]
                skew = dot(bend, axis)
                err = skew - np.clip(skew, -0.32, 0.32)
                cost += 4 * np.sum(err**2)
                gb += 4 * err * axis
            # Do not buy straighter rails by bunching the next two edges.
            step = np.log(dl / dr)
            spill = step - np.clip(step, -spacing, spacing)
            cost += pitch * np.sum(step**2) + crowd * np.sum(spill**2)
            ds = pitch * step + crowd * spill
            if finish:
                # Extra pressure beyond a length ratio of exp(0.5), regardless
                # of the ordering of the two ends of this station.
                excess = step - np.clip(step, -0.5, 0.5)
                cost += tail * np.sum(excess**2)
                ds += tail * excess
            gl = (gb + l * (ds - dot(l, gb))) / dl
            gr = (-gb + r * (dot(r, gb) - ds)) / dr
            g += scatter(a, -gl) + scatter(b, gl - gr) + scatter(c, gr)

            # The diagonal cross gives the moving mean plane of all four
            # corners, independent of the actual runtime triangle split.
            h, w = p[k] - p[i], p[m] - p[j]
            n = np.cross(h, w)
            axis = n / norm(n)
            face = axis.repeat(4, axis=0)
            l, r = p[mid] - p[left], p[right] - p[mid]
            dl, dr = norm(l), norm(r)
            l, r = l / dl, r / dr
            cross = np.cross(l, r)
            jac = dot(cross, face)
            err = np.minimum(jac - floor, 0)
            cost += corner * np.sum(err * err)
            dc = corner * err * face
            gl = np.cross(r, dc)
            gr = np.cross(dc, l)
            gl = (gl - l * dot(l, gl)) / dl
            gr = (gr - r * dot(r, gr)) / dr
            g += scatter(left, -gl) + scatter(mid, gl - gr) + scatter(right, gr)
            da = (corner * err * cross).reshape(-1, 4, 3).sum(1)
            dn = (da - axis * dot(da, axis)) / norm(n)
            gh, gw = np.cross(w, dn), np.cross(dn, h)
            g += scatter(k, gh) - scatter(i, gh) + scatter(m, gw) - scatter(j, gw)
        for ref, threshold, coeff in lights:
            p = ref + shift
            l, r = p[t2] - p[t1], p[t3] - p[t1]
            normal = np.cross(l, r)
            axis = normal / norm(normal)
            jump = axis[left_face] - axis[right_face]
            amount = norm(jump)
            exceed = np.maximum(amount - threshold, 0)
            cost += np.sum(coeff * jump * jump) + hinge * np.sum(exceed**2)
            dj = (coeff + hinge * exceed / amount) * jump
            da = np.zeros_like(axis)
            np.add.at(da, left_face, dj)
            np.add.at(da, right_face, -dj)
            dn = (da - axis * dot(da, axis)) / norm(normal)
            gl, gr = np.cross(r, dn), np.cross(dn, l)
            g += scatter(t2, gl) + scatter(t3, gr) - scatter(t1, gl + gr)
        return cost, 2 * g[free]

    return _surface_descent(objective, (len(free), 3), 360)
