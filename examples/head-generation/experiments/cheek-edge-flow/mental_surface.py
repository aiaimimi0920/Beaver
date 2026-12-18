"""Jointly solve the rest cage and its speech endpoint on the authored skin."""


def mental_surface(points, motion, skin, plans, grid, free, rest, delta, fit):
    import numpy as np

    network, sample, ops, descent, pressure = fit
    dot, norm, _ = ops(len(rest))
    interior = np.concatenate([plan.ids for plan in plans])

    def frames(source):
        a, b, c = source[skin].transpose(1, 0, 2)
        normal = np.cross(b - a, c - a)
        return np.stack((b - a, c - a, normal / norm(normal)), 1)

    base = frames(points)
    endpoint = frames(points + motion)
    # Carry the local differential of the original motion field. Interpolating
    # the key once at the seed, then sliding a vertex in rest space only, can
    # invert the first corner cell halfway through opening the mouth.
    change = endpoint - base
    change[:, 2] = 0.0
    differential = np.linalg.solve(base, change)
    pos, state = rest.copy(), delta.copy()
    x, y, z = rest[free].T
    lip = ((z > 1549) & (abs(x) < 22))[:, None]
    hold = np.where(lip, 0.026, 0.0015)
    normal_weight = np.where(lip, 8.0, 6.0)
    mobile = (z > 1533) & (y < -30)
    live = free[mobile]
    count = len(free)
    tether = np.where(lip[mobile], 1.6, np.where(y[mobile, None] < -64, 4.0, 14.0))
    costs = []

    def refine(phase, steps, paths, clearance):
        start = pos[free].copy()
        hit, w = sample(points, skin, start)
        target = np.einsum("ni,nij->nj", w, points[skin[hit]])
        normal = base[hit, 2]
        state[free] = np.einsum("ni,nij->nj", w, motion[skin[hit]])
        goal = target[mobile] + state[live]
        open_normal = endpoint[hit[mobile], 2]
        derivative = differential[hit[mobile]]

        def transported(d):
            return d[count:] + np.einsum("ni,nij->nj", d[:count][mobile], derivative)

        def objective(d):
            pos[free] = start + d[:count]
            curve, g = paths(pos, phase > 0)
            angle, a = clearance(pos, phase > 0)
            step = pos[free] - rest[free]
            lift = dot(pos[free] - target, normal)
            # One normal distance per point, not one per XYZ component.
            value = (
                curve + angle + np.sum(hold * step**2) + np.sum(normal_weight * lift**2)
            )
            grad = (g + a)[free] + 2 * (hold * step + normal_weight * lift * normal)
            extra = np.zeros_like(d[count:])
            if phase:
                opened = pos + state
                opened[live] += transported(d)
                opening, o = paths(opened)
                signed, b = clearance(opened)
                force = 0.7 * (o + b)
                value += 0.7 * (opening + signed)
                grad += force[free]
                distance = dot(opened[live] - goal, open_normal)
                contact = 8.0 * distance * open_normal
                value += np.sum(tether * d[count:] ** 2) + 4.0 * np.sum(distance**2)
                grad[mobile] += contact + np.einsum(
                    "nij,nj->ni", derivative, force[live] + contact
                )
                extra = 2 * tether * d[count:] + force[live] + contact
            return value, np.vstack((grad, extra))

        shift, bounds, _ = descent(objective, (count + len(live), 3), steps)
        pos[free] = start + shift[:count]
        state[live] += transported(shift)
        costs.append(bounds)

    for phase, steps in enumerate((160, 220, 195, 180, 180, 140)):
        if phase < 2:
            terms = pressure(
                pos, grid, free, interior, points, skin, network, sample, ops
            )
        refine(phase, steps, *terms)
    return pos, state, costs
