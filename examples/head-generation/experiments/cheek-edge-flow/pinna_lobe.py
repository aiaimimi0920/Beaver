"""Form the free lower turn as part of the ear chart, before atlas or mesh emission."""


def pinna_lobe_fit(fair):
    """Use the seated shell's settled courses and chosen diagonals as a scaffold."""
    import numpy as np

    s = np.sqrt(0.5)
    frame = np.array([[s, s, 0], [s, -s, 0], [0, 0, 1]])

    def build(cage, cheek, anchor, tools):
        fair(cage, cheek, anchor, tools)
        rim, rear = cage.rim, cage.rear
        origin, top = cage.pos[cage.line[[0, -1]]]
        scale = (top[2] - origin[2]) / 63
        # This is the same mirrored u / h / z chart as pinna_shell. In rear
        # three-quarter view a *negative* initial h projects past the weld.
        chart = (cage.pos - origin) @ frame / scale
        face = rim[:4, 1:3]
        heel = rim[4, :5]
        bank = rear[:3, 0]
        back = rear[:2, 1:4]
        support = np.r_[face.ravel(), heel, bank, back.ravel()]
        if np.isin(support, cage.line).any():
            raise ValueError("Lobe support reached the ear attachment")

        # Give the pad a shallow crown on either side of the turn. Ease the
        # longer second return row more, tapering both across the vault.
        chart[face[:3], 1] += [[0.39, 0.27], [0.71, 0.58], [0.45, 0.64]]
        chart[face[2, 0]] += [0.08, 0, 0.41]
        chart[back, 1] -= np.outer([0.15, 0.30], [1, 0.54, 0.2])

        # The actual lower contour can pass through the diagonal from the
        # bottom weld to heel[1]. Its slope, not the height at heel[0], must
        # carry through the next section, including the oblique underside.
        takeoff, next_lip = face[3]
        chart[takeoff] = [3.98, 2.78, 0.176]
        chart[next_lip] += [-0.02, 0.19, 0.04]
        chart[heel[1]] = chart[takeoff] + [1.59, -0.593, 0.19]
        slope = chart[heel[1], 2] / chart[heel[1], 0]
        chart[heel[2], 2] = slope * chart[heel[2], 0]
        chart[heel[3:], 2] += [0.185, -0.03]

        # One rising free boundary, shared by the end of the two C courses
        # and the return. The fourth rear row and every weld stay in place.
        chart[heel[0]] = [1.47, 0.177, 1.28]
        chart[bank] = [[3.53, 0.377, 3.01], [6.01, 0.255, 6.15], [9.47, -0.545, 12.44]]
        cage.pos[support] = origin + scale * (chart[support] @ frame)
        return cage

    return build
