"""Curl the two insertions in the mirrored, settled pinna chart (millimetres)."""


def pinna_caps(cage, *, taper=None):
    """Keep the middle helix and the jaw fixed; return the two exact support sets."""
    import numpy as np

    rim, line = cage.rim, cage.line
    if (
        rim.shape != (6, 22)
        or cage.rear.shape != (12, 6)
        or len(np.unique(rim)) != rim.size
        or not np.array_equal(
            line, np.r_[rim[3:0:-1, 0], cage.core[:, 0], rim[1:4, -1]]
        )
        or not np.array_equal(rim[0, [0, -1]], line[[3, 14]])
        or not np.array_equal(rim[-1, :6], cage.rear[0])
        or not np.array_equal(rim[-1, -1:-7:-1], cage.rear[-1])
        or len(np.unique(cage.rear)) != cage.rear.size
        or np.isin(cage.rear[1:-1, :-1], np.r_[rim.ravel(), cage.core.ravel()]).any()
    ):
        raise ValueError("Unexpected pinna cap attachment")
    root = cage.pos[line]
    if not (np.diff(root[:, 2]) > 0).all():
        raise ValueError("Non-monotone cap attachment")
    scale = (root[-1, 2] - root[0, 2]) / 63

    # Rows run from the bowl to the reverse. Lower the top weld into the
    # temple, rather than stretching the whole ear to manufacture a peak.
    # The back rises independently so the return is visible in profile.
    controls = np.array(
        [
            [[-0.017, 0.460, -0.506], [-0.200, 0.158, -0.257], [-0.202, 0.074, -0.081]],
            [[-0.029, 1.094, -1.358], [-0.544, 0.540, -1.154], [-0.454, 0.287, -0.357]],
            [[-0.100, 1.568, -2.159], [-1.148, 1.487, -2.281], [-0.696, 0.729, -0.837]],
            [[-0.796, 2.161, -4.739], [-0.198, 1.790, -1.895], [0.409, 1.640, -0.939]],
            [[0.500, 1.019, -2.258], [0.032, -0.020, -1.196], [-0.131, 0.901, -1.140]],
            [[0.125, 0.201, 0.546], [0.368, 0.191, 0.163], [0.495, 0.657, 0.424]],
        ]
    )
    crest_tail = controls[:, -1:] * np.array([0.54, 0.17])[:, None]
    crest = np.concatenate((controls, crest_tail), axis=1)
    shoulder = np.outer([0.42, 1, 0.28], [0.4, 1])
    crest[2:5, 3:] += shoulder[:, :, None] * [0.32, 0.66, 0.20]
    crest[2:5, 3:, 2] -= 0.57 * np.outer([0.45, 1, 0.91], [1, 0.42])
    # The visible outline changes sheets as the head tips. Roll the two
    # shoulders in opposite directions, leaving the temple joint untouched.
    crest[3:5, 2:4] += [
        [[0.00103, -0.01864, 0.004], [-0.00069, 0.01330, 0.04227]],
        [[0.00199, 0.01692, 0.06176], [-0.00036, -0.01268, -0.04608]],
    ]
    crest[5, 2] += [0.11, 0.06, 0.0165]

    # The first welded segment runs diagonally into the pad. Give the four
    # front courses independent shoulders: a shared falloff pinches the
    # profile just where the visible cut switches onto the underside.
    # Each row starts at the insertion. The last two rows carry the visible
    # border together: the reverse sets the width in front view, while the
    # lip above it sets the reveal in profile.
    # Use one scaled chart on both ears, not per-side export corrections.
    #
    # Columns: insertion, four free stations. Components: out, back, up.
    pad = np.array(
        [
            [
                [0, 0, 0],
                [1.13500, -0.10246, -1.23390],
                [0.83110, -0.20988, -1.06526],
                [0.11425, -0.05861, -0.22290],
                [-0.48765, -0.22253, 0.10436],
            ],
            [
                [-0.939, -1.128, -1.885],
                [-0.80448, -0.08021, -2.70797],
                [0.43421, 0.10133, -1.94003],
                [0.68900, 0.41427, -0.61565],
                [0.14886, 0.54100, 0.08274],
            ],
            [
                [-1.072, -1.315, -2.182],
                [2.75366, -0.73646, -2.47748],
                [2.19012, 0.02837, -0.79937],
                [1.41681, 0.12829, 0.15851],
                [0.01362, 0.50897, 0.53270],
            ],
            [
                [-0.20364, 0.02246, -0.72050],
                [2.02477, -0.16803, -0.20078],
                [3.50755, -0.07302, 0.60782],
                [3.00201, 0.01517, 1.20557],
                [1.00340, 0.15030, 0.95448],
            ],
            # Share the turn with the reverse rather than folding the
            # first underside quad sharply along its export diagonal.
            [
                [0.42597, 0.46299, -0.25789],
                [2.55614, 0.11286, -0.06015],
                [3.32838, 0.07287, 0.14395],
                [2.99509, 0.54020, 0.42950],
                [1.15596, 0.03767, 0.04005],
            ],
        ]
    )
    # Only the four uninterrupted courses carry the turn out to station
    # five. The inner pole and the outer boundary stay on the settled chart.
    tail = np.array(
        [
            [0.27787, 0.64472, 0.39603],
            [0.38025, 1.01491, 0.73584],
            [0.52638, 0.52744, 0.98714],
            [0.50995, -0.41144, -0.04253],
        ]
    )
    # Rotate both sides of the first rear cell together. Moving just the
    # exposed bank twists its diagonal and hides the underside in oblique view.
    bank = np.array(
        [
            [0.04931, 0.07762, -0.11603],
            [-0.71832, -0.86038, -1.03657],
            [-0.16182, -0.21247, -0.33676],
        ]
    )
    brace = np.array(
        [
            [-0.20730, 0.08610, 0.32134],
            [0.42105, 0.00746, -0.54398],
        ]
    )

    upper = rim[:, -1:-6:-1].ravel()
    lower = np.r_[
        rim[:5, :5].ravel()[1:], cage.rear[:3, 0], rim[1:5, 5], cage.rear[:2, 1]
    ]
    support = np.r_[upper, lower]
    stations = np.r_[0:3, 14:18]
    if len(np.unique(support)) != len(support) or not np.array_equal(
        np.intersect1d(support, line), np.sort(line[stations])
    ):
        raise ValueError("Cap support escaped the terminal welds")
    trial = cage.pos.copy()
    trial[upper] += scale * crest.reshape(-1, 3)
    trial[lower] += scale * np.vstack((pad.reshape(-1, 3)[1:], bank, tail, brace))
    if taper is not None:
        sites, controls = taper
        lower_free = np.r_[
            rim[:5, 1:11].ravel(), cage.core[1:6, 1:5].ravel(), rim[5, 4:6]
        ]
        if (
            not np.array_equal(sites, lower_free)
            or controls.shape != (len(sites), 3)
            or len(np.unique(sites)) != len(sites)
            or np.isin(sites, np.r_[upper, line]).any()
            or not np.isfinite(controls).all()
        ):
            raise ValueError("Unexpected lower pinna taper support")
        trial[sites] += scale * controls
        support = np.union1d(support, sites)
    # Check against the *original* oriented triangles, not the new normal
    # of a possibly reversed cell. No partial writes on an incompatible ear.
    tri = cage.tri[np.isin(cage.tri, support).any(1)]

    def areas(pos):
        a, b, c = np.moveaxis(pos[tri], 1, 0)
        return np.cross(b - a, c - a)

    if not (
        (np.diff(trial[line, 2]) > 0).all()
        and (np.diff(trial[np.r_[rim[3:5, 0], cage.rear[:4, 0]], 2]) > 0).all()
        and ((areas(trial) * areas(cage.pos)).sum(1) > 0).all()
    ):
        raise ValueError("Reversed pinna cap or attachment")
    cage.pos[support] = trial[support]
    return stations, upper, lower
