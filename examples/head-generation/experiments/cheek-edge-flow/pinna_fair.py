"""Settle both sides of the rolled ear on the same quad and triangle stencils."""


def pinna_pressure(panel, cage, anchor, polish, *, section=None):
    from itertools import pairwise
    from types import SimpleNamespace

    import numpy as np

    # Transverse paths wrap over the helix. The long paths along it should
    # never acquire that same sharp turn, even at the tip of the lobe.
    rim = cage.rim
    edges = {
        tuple(sorted((i, j))) for f in cage.quads for i, j in zip(f, np.roll(f, 1))
    }
    along = {tuple(sorted((a, b))) for row in rim for a, b in pairwise(row)}
    continuous = {tuple(sorted((a, b))) for row in rim[1:5] for a, b in pairwise(row)}

    def bend(a, b, _):
        pair = tuple(sorted((a, b)))
        if pair in continuous:
            return 0.39, 18000000, 3300000
        if pair in along:
            return 0.43, 570000, 315000
        # Once the free edge has turned under the lobe, it must run up
        # the back without a second projecting corner in rear profile.
        if b == rim[5, 0]:
            return 0.43, 10000000, 315000
        return (0.97 if b in rim else 0.43), 570000, 315000

    cap, gain, tension = np.asarray([bend(*t) for t in panel.stations]).T[
        :, None, :, None
    ]

    def stations(turn, pitch):
        d = np.maximum(turn - cap, 0)
        stretch = pitch - np.clip(pitch, -0.35, 0.35)
        cost = (
            12500 * np.sum(turn**2) + np.sum(gain * d**2) + np.sum(tension * stretch**2)
        )
        return cost, 12500 * turn + gain * d, tension * stretch

    def corners(sine, length):
        weak = np.minimum(sine - 0.86, 0)
        bad = np.minimum(sine - 0.78, 0)
        tiny = np.minimum(length - 1.85, 0)
        cost = (
            115000 * np.sum(weak**2)
            + 8500000 * np.sum(bad**2)
            + 90000 * np.sum(tiny**2)
        )
        extra, force = panel.aspect(length, 0.68, 0.87, 18000, 4600000)
        push = 115000 * weak + 8500000 * bad
        if section:
            # A forward insertion shortens the first return. Resist shear
            # there instead of letting the two heel cells collapse together.
            shear = np.minimum(sine - 0.70, 0)
            stiffness = 558720000
            cost += stiffness * np.sum(shear**2)
            push += stiffness * shear
        return cost + extra, push, 90000 * tiny + force

    def hinge(pair):
        a, b = sorted(set(pair[0]).intersection(pair[1]))
        if a in cage.line and b in cage.line:
            return 0.50, 0.79, 9900000
        if (a, b) not in edges:
            return 0.18, 0.35, 890000
        if (a, b) in along:
            return 0.86, 1.07, 24000000
        return 0.28, 0.59, 900000

    limit, roof, weight = np.array([hinge(pair) for pair in panel.pairs]).T[
        :, None, :, None
    ]

    def hinges(size):
        soft = np.maximum(size - limit, 0)
        hard = np.maximum(size - roof, 0)
        cost = (
            3600 * np.sum(size**2) + 390000 * np.sum(soft**2) + np.sum(weight * hard**2)
        )
        return cost, 3600 * size + 390000 * soft + weight * hard

    # The existing cheek controls the light at all but the top vertex.
    # Turn the incident triangles into its front hemisphere rather than
    # shading over a backward-facing fold at the bottom of the ear.
    root = cage.line[:-1]
    rows, cols = np.where(np.isin(cage.tri, root))
    labels = np.zeros(len(cage.pos), int)
    labels[root] = np.arange(len(root))
    aim = anchor[labels[cage.tri[rows, cols]]]
    # Keep both cuts of the front sheet facing out to ten degrees past
    # profile. A back-facing sliver can draw an inverted-hull line even
    # with smooth shading. Let the next strip roll under the lobe.
    front = np.arange(2 * cage.front)
    wrap = 2 * cage.front + np.arange(10)
    u, v, w = np.searchsorted(panel.ids, cage.tri[np.r_[rows, front, wrap]]).T
    angle = np.radians(10)
    target = np.tile((np.cos(angle), np.sin(angle), 0), (len(front), 1))
    aim = np.vstack((aim, target, np.tile((1, 0, 0), (len(wrap), 1))))
    counts = [len(rows), len(front), len(wrap)]
    facing, resistance = (0.115, 420000000.0) if section else (0.035, 120000000)
    dotmin = np.repeat([0.52, facing, 0.0], counts)[:, None]
    align = np.repeat([25000000, resistance, 6000000], counts)[:, None]
    if section:
        # The cheek endpoint is fixed. Keep its incident front sectors
        # visible as the two free rows turn under it, on either diagonal.
        foot_aim = (cage.tri[front] == rim[3, 0]).any(1)
        align[len(rows) + np.flatnonzero(foot_aim)] *= 1.62
    # The long first root interval tends to pull the first horizontal
    # sample upwards, leaving the lobe hanging from a sharp notch.
    foot = np.searchsorted(panel.ids, rim[3, 1:4])
    start, end = cage.pos[cage.line[[0, -1]], 2]
    scale = (end - start) / 63
    height = start + scale * np.array([-1.14, -1.07, 0.15])
    strength = np.array([920000, 285000, 80000])
    # Keep a convex roll across the underside without a projecting tab
    # at the back. Guide the first free rear station with the two rim
    # stations so the back does not cut through the front at the weld.
    underside = np.searchsorted(panel.ids, rim[3:, 1:4].ravel())
    bank = np.searchsorted(panel.ids, np.r_[rim[4:, 0], cage.rear[1, 0]])
    depth = np.repeat([1.94, 3.75, 5.56], 3) * scale
    turnback = (
        np.array([[2.65, 0.42, 1.50], [3.68, 1.96, 2.4], [5.25, 3.10, 7.15]]) * scale
    )
    heel = np.searchsorted(panel.ids, rim[5, 1:5])
    reach = np.array([3.12, 4.7, 5.81, 7.14]) * scale
    origin = cage.pos[cage.line[0]]
    # In oblique views the silhouette leaves the weld along the first
    # diagonal, then follows the underside. Keep it and the front course
    # convex together. At the crest the walk starts at the opposite weld.
    ends = np.stack((rim[3, :5], np.r_[rim[3, 0], rim[4, 1:5]], rim[3, -1:-6:-1]))
    tips = np.searchsorted(panel.ids, ends)
    rise = scale * np.array(
        [[0.26, 0.39, 0.69], [0.31, 0.45, 0.67], [-0.38, -0.88, -1.58]]
    )
    spring = 1550000
    if section:
        # Tuck the free heel into the depth established by the new weld.
        # These are physical xyz, unlike the rolled chart's u/h/z controls.
        turnback = scale * np.array(
            [[2.44, -0.52, 0.62], [3.31, 2.14, 2.53], [4.68, 4.14, 7.05]]
        )
        spring = 2223000
        height -= 0.42 * scale
        rise[:2] += scale * np.array([0.16, 0.15, 0.059])
    curvature = np.array([6000000, 6000000, 2500000])[:, None]

    def guide(poses, gradient):
        p = poses[0]
        h, k = p[v] - p[u], p[w] - p[u]
        cross = np.cross(h, k)
        size = panel.norm(cross)
        n = cross / size
        score = panel.dot(n, aim)
        residual = np.minimum(score - dotmin, 0)
        dn = align * residual * (aim - n * score) / size
        dh, dk = np.cross(k, dn), np.cross(dn, h)
        np.add.at(gradient, u, -dh - dk)
        np.add.at(gradient, v, dh)
        np.add.at(gradient, w, dk)
        dz = p[foot, 2] - height
        gradient[foot, 2] += strength * dz
        dy = np.maximum(p[underside, 1] - origin[1] - depth, 0)
        shift = p[bank] - origin - turnback
        gradient[underside, 1] += 285000 * dy
        gradient[bank] += spring * shift
        overhang = np.maximum(p[heel, 1] - origin[1] - reach, 0)
        gradient[heel, 1] += 2350000 * overhang
        arc_cost = section(poses, gradient) if section else 0
        if polish:
            bend = np.diff(p[tips, 2], n=2, axis=1) - rise
            arc_cost += np.sum(curvature * bend**2)
            force = np.pad(curvature * bend, ((0, 0), (2, 2)))
            np.add.at(gradient[:, 2], tips, np.diff(force, n=2, axis=1))
        return (
            arc_cost
            + np.sum(align * residual**2)
            + np.sum(strength * dz**2)
            + 285000 * np.sum(dy**2)
            + spring * np.sum(shift**2)
            + 2350000 * np.sum(overhang**2)
        )

    def mask(ids):
        return np.isin(panel.active, ids)[:, None]

    arc = mask(rim[3, 2:-2])
    drag = np.where(arc, 61500, 6700)
    drag[mask(rim[4:, 0:5])] = 21500
    drag[mask(rim[4:, 6:19])] = 17500
    return SimpleNamespace(
        stations=stations,
        corners=corners,
        hinges=hinges,
        guide=guide,
        scale=1.0,
        hold=14000 if polish else np.where(mask(rim[:3, 6:20]), 11000, 2700),
        drag=np.where(mask(rim[3, 1:-1]), 88000, 15300) if polish else drag,
        penalty=38000 if polish else 21500,
        radius=0.85 if polish else np.where(arc, 1.0, 2.85),
        steps=140 if polish else 220,
    )


def pinna_fair(cage, cheek, anchor, tools):
    """Include the real cheek triangles but keep every cheek point fixed."""
    import numpy as np

    network, split, fit, links, descent, pressure = tools
    paths, _ = network(cage.quads.tolist())
    boundary = np.r_[cage.rim[3:, 0], cage.rear[1:-1, 0], cage.rim[:2:-1, -1]]
    paths.extend(zip(boundary, boundary[1:], boundary[2:]))
    active = np.setdiff1d(np.arange(len(cage.pos)), cage.line)
    # The cheek supplies one fixed third vertex per edge of the root.
    cage.cost = []
    border = np.column_stack(
        (cage.line[:-1], cage.line[1:], len(cage.pos) + np.arange(len(cheek)))
    )
    # Reselect the diagonals once on the settled cage. Keep those exact
    # triangles after the final hinge solve, including on the mirrored side.
    for polish in (False, True):
        pts = np.vstack((cage.pos, cheek))
        cage.tri = split(cage.pos, cage.quads, rim=cage.rim if polish else None)
        offset, cost, steps = fit(
            pts,
            np.zeros_like(pts),
            np.vstack((cage.tri, border)),
            cage.quads,
            np.asarray(paths),
            active,
            (),
            links,
            descent,
            None,
            None,
            pressure,
            cage,
            anchor,
            polish,
        )
        cage.pos[active] += offset
        cage.cost.append({"steps": steps, "energy": cost})
    return cage
