"""Carry the rolled lip into one continuous rear arc, including its diagonals."""


def pinna_vault(panel, cage, goal, weight, polish):
    """Shape both banks in the ear chart before measuring any signed folds."""
    import numpy as np

    rim, rear = cage.rim, cage.rear
    # Let the two front courses recede together as the outer rail widens.
    # The end of this sweep belongs to the cap, not the concha.
    shoulder = rim[3, 10:15]
    goal[shoulder, 0] += 1.26 * np.array([0.08, 0.25, 0.25, 0.22, 0.13])
    goal[shoulder, 1] -= 1.07 * np.array([0.20, 0.47, 0.52, 0.45, 0.21])
    goal[rim[1:3, 10:15], 1] -= 1.07 * np.array(
        [[0.10, 0.20, 0.26, 0.25, 0.16], [0.19, 0.46, 0.54, 0.49, 0.31]]
    )
    goal[rim[3, 15:18], 0] += 0.28 * np.array([0.16, 0.52, 0.40])
    weight[rim[3, 15:18], 0] = 25760

    # Change the pitch across the full width rather than pushing the
    # middle columns out and making a second ridge on the return.
    goal[rear[1, 1:5], 1] -= 0.45 * np.array([1, 0.30, 0.05, 0])
    goal[rear[5:11, 0], 0] += [0.82, 1.46, 1.08, 0.88, 1.1, 1.02]
    goal[rear[5:8, 0], 1] -= [0.15, 0.20, 0.11]
    goal[rear[7:11, :2], 1] += 0.92 * np.outer([0.28, 0.54, 0.58, 0.31], [1, 0.76])
    goal[rear[5:10, 2:4], 1] += 0.68 * np.array([0.04, 0.12, 0.22, 0.28, 0.26])[:, None]
    goal[rear[7:11, -2:], 1] -= 1.16 * np.outer([0.16, 0.37, 0.29, 0.16], [0.8, 1])
    goal[rear[9:11, :2], 1] -= 0.16
    goal[rear[-1], 1] += [1.10, 1.16, 0.82, 0.08, -0.46, -0.37]
    goal[rear[-1, 0], 0] += 1.75
    weight[rear[-1, 0], :2] = [73000, 128000]

    # First let the cage settle and choose its diagonals. Only those of
    # the final triangulation can produce a visible return at grazing angles.
    if not polish:
        return None
    use = np.zeros(len(panel.points), bool)
    use[rear] = True
    use[rim[4]] = True
    hinges = []
    for first, second in panel.pairs[use[panel.pairs].all((1, 2))]:
        # Orient the common edge as it runs around the first face. Taking
        # sorted vertex ids here would invert the sign on arbitrary edges.
        opposite = next(n for n, v in enumerate(first) if v not in second)
        other = next(v for v in second if v not in first)
        hinges.append([*np.roll(first, -opposite - 1), other])
    hinges = np.asarray(hinges)
    a, b, c, d = np.searchsorted(panel.ids, hinges).T
    norm, dot = panel.norm, panel.dot
    edge = panel.points[hinges[:, 1]] - panel.points[hinges[:, 0]]
    # A steep edge controls a horizontal cross-section. Allow a little
    # saddle curvature on transverse edges so the ear can still curl over.
    vertical = (edge[:, 2:] / norm(edge)) ** 2
    stiffness = 15000000 * (0.01 + 0.99 * vertical)
    bottom, top = cage.pos[cage.line[[0, -1]], 2]
    level = panel.points[hinges].mean(1)[:, 2:] - bottom
    stiffness[level < (top - bottom) / 7] *= 2
    margin = 0.014 * vertical - 0.012 * (1 - vertical)

    def signed_bend(poses, gradient):
        p = poses[0]
        line = p[b] - p[a]
        length = norm(line)
        tangent = line / length
        u, v = p[c] - p[a], p[d] - p[a]
        left, right = np.cross(tangent, u), np.cross(v, tangent)
        h, g = norm(left), norm(right)
        left /= h
        right /= g
        angle = np.arctan2(dot(tangent, np.cross(right, left)), dot(left, right))
        excess = np.maximum(0, angle + margin)
        force = stiffness * excess
        # fit_panel accumulates half-gradients. Distribute the hinge moment
        # to both opposite vertices and balance it on the shared edge.
        dc, dd = force * left / h, force * right / g
        db = -(dc * dot(u, tangent) + dd * dot(v, tangent)) / length
        np.add.at(gradient, c, dc)
        np.add.at(gradient, d, dd)
        np.add.at(gradient, b, db)
        np.add.at(gradient, a, -db - dc - dd)
        return np.sum(excess * force)

    return signed_bend
