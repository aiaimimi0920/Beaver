"""Lay out the lower attachment and both banks in one oblique ear chart."""


def pinna_seat(roots):
    """Eight intermediate welds, scaled by the two fixed endpoints, in mm."""
    import numpy as np

    if roots.shape != (18, 3) or not (np.diff(roots[:, 2]) > 0).all():
        raise ValueError("Invalid lower ear attachment")
    # Advance along the cheek, with only a small outward roll. An advance
    # along the oblique camera axis would put a ridge in the skin next to it.
    dx = [0.805, 1.044, 1.327, 1.337, 1.176, 0.702, 0.104, -0.062]
    dy = [-4.307, -5.428, -6.169, -6.432, -6.143, -5.237, -3.523, -1.871]
    height = [-0.53, -0.509, -0.582, -0.572, -0.478, -0.300, -0.219, -0.14]
    scale = (roots[-1, 2] - roots[0, 2]) / 63
    line = roots[:11].astype(float)
    line[1:9] += scale * np.column_stack((dx, dy, height))
    if not (np.diff(line[:, 2]) > 0).all():
        raise ValueError("Reversing lower ear attachment")
    # The long bridge, first takeoff and both fixed shoulder stations
    # define the end tangents. Fair stations 2..8 by differences of slopes,
    # not uniform second differences across the irregular weld spacing.
    step = np.linalg.norm(np.diff(line, axis=0), axis=1) / scale
    bend = np.diff(np.diff(np.eye(len(line)), axis=0) / step[:, None], axis=0)
    bend[-1] *= 1.35
    free = bend[:, 2:9]
    line[2:9] -= np.linalg.solve(
        free.T @ free + np.eye(7) / 44, free.T @ (bend @ (line - line[0]))
    )
    return line[1:9]


def pinna_attachment(roots, side, reports, seat):
    """Match the pre-install weld; keep the new targets independent of mesh readback."""
    import numpy as np

    matches = [r for r in reports if r["name"] == f"Ear hollow pinna {side}"]
    if len(reports) != 2 or len(matches) != 1:
        raise ValueError("Ambiguous ear-root registration")
    entry = matches[0]
    original = entry["root_positions"]
    author = np.array([0, 0, 0.021])
    expected = np.asarray([entry["lower_bridge_root_position"], *original])
    if (
        entry["root_vertices"] != 16
        or expected.shape != (17, 3)
        or not np.allclose(expected, roots[:-1] + author, atol=2e-6, rtol=0)
    ):
        raise ValueError("Stale or reordered ear-root registration")
    mirror = np.array([side, 1, 1])
    samples = seat(roots * mirror * 1000)
    goal = (samples * mirror / 1000).astype(np.float32)
    # Only the first eight of the sixteen registered interior welds move.
    # Keep both the fixed portion and the earlier authoring bridge intact.
    updated = (goal + author).tolist() + list(original[8:])
    return goal, entry, updated


def pinna_shell(form, pressure, depth, *, vault=None):
    """Share the lower roll between initial layout and both fairing stages."""
    import numpy as np

    # u follows the backsweep, h measures depth toward the viewer at 45
    # degrees, and z is height. A positive h does not imply a wider profile.
    s = np.sqrt(0.5)
    frame = np.array([[s, s, 0], [s, -s, 0], [0, 0, 1]])
    # One low arc from the weld to the helix, with two differently pitched
    # courses returning underneath it. No parallel offset of the front sheet.
    edge = np.array(
        [
            [3.95, 3.60, -0.08],
            [7.60, 6.66, 0.19],
            [11.65, 8.74, 0.65],
            [15.78, 10.24, 1.9],
            [19.25, 10.20, 3.95],
            [23.15, 9.9, 6.97],
            [26.65, 9.85, 11.30],
            [30.07, 10.05, 15.9],
            [34.10, 10.61, 20.56],
        ]
    )
    turn = np.stack(
        [
            [
                [5.44, 2.6, 0.09],
                [8.57, 5.26, 0.03],
                [11.85, 7.43, 0.39],
                [15.24, 8.08, 1.32],
                [18.64, 8.00, 3.46],
            ],
            [
                [6.4, 2.78, 2.43],
                [9.04, 3.81, 1.72],
                [12.02, 4.83, 1.72],
                [14.88, 5.52, 3.05],
                [17.74, 5.42, 4.82],
            ],
        ]
    )
    lip = np.array(
        [
            [9.46, 10.69, 11.98, 12.79, 12.58, 12.40, 12.0, 11.87, 11.83],
            [7.35, 9.72, 10.70, 11.52, 11.91, 11.79, 11.64, 11.60, 11.42],
        ]
    )

    def layout(roots):
        origin = roots[0]
        scale = (roots[-1, 2] - origin[2]) / 63

        def local(p):
            return (p - origin) @ frame / scale

        front, rim, back = map(local, form(roots))
        line = local(roots)
        # Re-span the lower concha from the new insertion. Its depth
        # approaches the free lip gradually, without a second internal roll.
        u, h, z = np.moveaxis(front[:, 1:], -1, 0)
        start = np.interp(z, line[:, 2], line[:, 0])
        base = np.interp(z, line[:, 2], line[:, 1])

        def smooth(x):
            t = np.clip(x, 0, 1)
            return t * t * (3 - 2 * t)

        mix = smooth((u - start) / np.clip(19 - start, 10, 20))
        bowl = base + mix * (11.95 + 0.002 * (z - 22) ** 2 - base)
        h += smooth((29 - z) / 10) * (bowl - h)
        rim[0] = np.r_[front[0], front[1:, -1], front[-1, -2::-1]]
        rim[1:3, 1:10, 1] = lip
        rim[1:3, 1:5, 0] = [[7, 10.45, 13.31, 16.4], [6.2, 9.55, 12.68, 15.9]]
        rim[1:3, 1:5, 2] = [[7.65, 6.45, 6.1, 6.6], [4.27, 3.54, 3.32, 4.05]]
        rim[3, 1:10] = edge
        rim[4:, 1:6] = turn
        rim[4:, 0] = [[2.25, 0.35, 0.9], [4.8, 2.86, 2.92]]
        back[0] = rim[5, :6]
        back[1:4, :, 1] += np.outer([1, 0.65, 0.20], np.linspace(0.28, -0.45, 6))
        back[1, 0] = [6.1, 1.53, 7.25]
        back[2, 0] = [9.0, -0.25, 12.85]
        rim[-1] = np.r_[back[0], back[1:, -1], back[-1, -2::-1]]
        return tuple(origin + scale * (a @ frame) for a in (front, rim, back))

    def load(panel, cage, anchor, polish):
        section = depth(panel, cage, frame, edge, turn, lip, vault=vault, polish=polish)
        return pressure(panel, cage, anchor, polish, section=section)

    return layout, load
