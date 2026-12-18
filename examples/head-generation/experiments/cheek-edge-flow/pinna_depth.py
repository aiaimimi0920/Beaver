"""Coupled depth targets for a rolled lip, shallow concha and vaulted ear back."""


def pinna_depth(panel, cage, frame, edge, turn, lip, *, vault=None, polish=False):
    """Build the field once per solve, not from already displaced trial poses."""
    import numpy as np

    origin = cage.pos[cage.line[0]]
    scale = (cage.pos[cage.line[-1], 2] - origin[2]) / 63
    chart = (cage.pos - origin) @ frame / scale
    u, h, z = chart.T
    seam = chart[cage.line]
    start = np.interp(z, seam[:, 2], seam[:, 0])
    base = np.interp(z, seam[:, 2], seam[:, 1])
    run = np.maximum(0, u - start)
    rim, rear = cage.rim, cage.rear
    goal = chart.copy()
    weight = np.zeros_like(goal)

    def smooth(x):
        t = np.clip(x, 0, 1)
        return t * t * (3 - 2 * t)

    def fall(x, centre, radius):
        return np.exp(-(((x - centre) / radius) ** 2))

    # From the insertion to the lip the lobe is full, not hollow. Open the
    # bowl progressively above it, keeping a single high point at the helix.
    bed = 11.85 + 0.003 * (z - 25) ** 2 + 0.22 * fall(z, 14, 7)
    lower = bed + (base - bed) * np.exp(-run / 6.7) - 0.11 * fall(u, 26, 4)
    centre = 11.83 + 0.0033 * (z - 28) ** 2 + 0.75 * fall(z, 53, 6)
    roll = 0.29 * smooth((z - 22) / 17) * np.maximum(0, u - 28)
    upper = centre + roll * (1 - 0.33 * smooth((z - 51) / 8))
    upper += np.maximum(0, base - centre) * np.exp(-run / 4.42)
    upper += 2.9 * smooth((z - 54) / 6) * (1 - smooth((u - 29) / 13))
    upper = np.minimum(upper, base + 0.60 * run)
    upper -= 0.32 * fall(z, 32, 14) * fall(u, 28, 8)
    hollow = 0.65 * fall(z, 44, 10) + 0.9 * fall(z, 54, 6) * fall(u, 24, 9)
    mix = smooth((z - 19) / 8)
    bowl = lower + mix * (upper - hollow - lower)
    front = np.r_[cage.core[:, 1:].ravel(), rim[1:3, 1:-1].ravel()]
    goal[front, 1] = bowl[front]
    weight[front, 1] = 131200 + 28800 * mix[front]

    # Roll outward only above the concha. The upper return narrows back
    # into the temple, so the highlight does not encircle the lower bowl.
    rails = rim[1:3, 10:15]
    height = np.interp(z[rails], [22, 28, 42, 52], [0.2, 0.4, 0.7, 0.85])
    goal[rails, 1] += height * np.array([[0.5], [1]])
    goal[rails[1], 1] -= [0.41, 0.82, 1, 1, 0.62]
    weight[rails, 1] = 136000
    crest = rim[:4, 15:-1]
    goal[crest, 1] = [
        [16.4, 16.75, 16.02, 15.09, 14.72, 15.35],
        [17.02, 17.9, 17.9, 17.22, 16.87, 17.22],
        [17.55, 18.42, 18.23, 18.01, 18.30, 18.50],
        [16.10, 16.77, 17.47, 17.87, 18.16, 18.5],
    ]
    goal[crest[:3], 1] -= hollow[crest[:3]]
    weight[crest[1:3], 1] = 136000
    goal[crest[3], 2] = [53.5, 57.4, 60.9, 63.0, 63.7, 63.5]
    weight[crest[3], 2] = 178500
    weight[rim[3, 10:], 1] = 70400
    weight[rim[3, 10:15], 2] = 96000
    shoulder = rim[3, 10:15]
    goal[shoulder, 0] = [37.9, 41.02, 43.53, 44.84, 44.8]
    goal[shoulder, 1] += [0.01, -0.15, -0.30, -0.34, 0.34]
    weight[shoulder, 0] = 127500

    # The reverse has its own changing inclination and crown. In particular
    # the free bank does not descend in parallel to the cheek attachment.
    levels = [0, 7, 11, 18, 26, 32, 39, 45, 52, 56, 60, 63]
    spine = np.interp(z, levels, [4, 6, 9, 13, 18, 22, 25, 26, 28, 29, 30, 29])
    back = np.interp(
        z, levels, [5.3, 1.9, -0.6, -0.4, -0.05, 0.3, 2.1, 4.2, 6.6, 8.1, 11.4, 14.7]
    )
    slope = np.interp(
        z,
        [0, 7, 11, 23, 33, 45, 54, 60],
        [0.22, 0.25, 0.44, 0.36, 0.4, 0.29, 0.28, 0.34],
    )
    arch = back + slope * (u - spine)
    skin = rear[:, 1:]
    goal[skin, 1] += 0.8 * (arch[skin] - h[skin]) * smooth((z[skin] - 2) / 6)
    weight[skin, 1] = 72000
    bank = rear[2:-1, 0]
    goal[bank, 0] += 0.80 * (spine[bank] - u[bank])
    goal[bank, 1] += 0.80 * (back[bank] - h[bank])
    weight[bank, :2] = [57600, 70400]
    inner = rear[2:4, 1:5]
    goal[inner, 1] -= 0.92 * fall(z[inner], 10.7, 6) * np.clip((u[inner] - 6) / 4, 0, 1)
    if not vault:
        goal[rear[5:10, 1:4], 1] += np.outer(
            [0.3, 0.52, 0.72, 0.91, 1], [0.16, 0.72, 0.68]
        )
    goal[rim[4, 10:18], 1] += [0.1, 0.22, 0.35, 0.85, 0.82, 0.62, 0.42, 0.22]
    weight[rim[4, 10:18], 1] = 125000

    # Ease the last two banks under the lobe, and hold the *same* lower
    # arc on both triangulations. Leave the root completely out of the fit.
    goal[rim[1:3, 1:10], 1] = lip
    weight[rim[1:3, 1:7], 1] = 209000
    goal[rim[3, 1:10]] = edge
    weight[rim[3, 1:10]] = [255000, 209000, 229500]
    goal[rim[4:, 1:6]] = turn
    weight[rim[4:, 1:6]] = 173400
    goal[rear[1, 1:5], 1] = [2.25, 2.64, 3.49, 4.5]
    weight[rear[1, 1:5], 1] = 96900
    # Close the roll toward the cheek at both ends. Control the oblique
    # depth of the free heel separately from the height of the temple cap.
    goal[rim[4:, 0], 1] = [0.115, 0.58]
    weight[rim[4:, 0], 1] = [90000000, 20000000]
    goal[rim[4, -1], 2] = 62.50
    weight[rim[4, -1], 2] = 480000
    pad = 0.93 * fall(z, 10, 6) * fall(u, 13, 8)
    recess = 0.31 * smooth((z - 50) / 9)
    goal[front, 1] += (pad - recess)[front]
    across = np.unique(np.r_[rear.ravel(), rim[4:].ravel()])
    goal[across, 1] += 0.54 * smooth((z[across] - 48) / 11)
    # Carry the low arc onto the return with a shorter falloff. The
    # silhouette can cross from the rim to a diagonal between the banks.
    drop = 0.41
    goal[rim[3, 1:7], 2] -= drop * np.array([0.12, 0.53, 1, 1, 0.7, 0.25])
    goal[rim[3, 1:7], 1] += 0.30 * np.array([0, 0.27, 0.87, 1, 0.48, 0.12])
    weight[rim[3, 2:6], 2] *= 2.7
    goal[rim[4:, 1:6], 2] -= 0.75 * drop * np.array([0.14, 0.55, 1, 0.86, 0.37])
    reverse = vault(panel, cage, goal, weight, polish) if vault else None
    weight[cage.line] = 0
    ids = np.flatnonzero(weight.any(axis=1))
    slots = np.searchsorted(panel.ids, ids)
    target = goal[ids] * scale
    stiffness = weight[ids]

    def guide(poses, gradient):
        delta = (poses[0, slots] - origin) @ frame - target
        force = stiffness * delta
        gradient[slots] += force @ frame.T
        cost = np.sum(delta * force)
        if reverse:
            cost += reverse(poses, gradient)
        return cost

    return guide
