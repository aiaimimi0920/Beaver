"""Lower support rails between the inner eyelid and the nasojugal turn."""


def medial_stations(active, follow, hard, protected):
    """Continue through the junction, never across the five-way nose pole."""
    import numpy as np

    if len(active) != 63 or len(set(active)) != 63:
        raise ValueError("Missing lid banks")
    grid = np.asarray(active[27:]).reshape(12, 3)
    # The first contact rail belongs to the lid and remains untouched.
    # Trace the fourth support from the last two edges of each column.
    next_rail = []
    for a, b, c in grid:
        if follow(a, b) != c:
            raise ValueError("Broken medial post")
        next_rail.append(follow(b, c))
    for line in [*grid.T, next_rail]:
        if any(follow(a, b) != c for a, b, c in zip(line, line[1:], line[2:])):
            raise ValueError("Broken medial crossing")
    ids = np.r_[grid.ravel(), next_rail[4:]]
    if (
        len(set(ids)) != 44
        or hard.intersection(ids)
        or np.isin(ids, protected).any()
        or np.isin(ids, active[:27]).any()
    ):
        raise ValueError("Protected medial support")
    return ids


def medial_handles(points, blink):
    """Post-wise offsets in mm, not replacement positions or new moving points."""
    import numpy as np

    width = np.repeat([3, 2, 1], [3, 3, 6])
    live = np.r_[(np.arange(3) < width[:, None]).ravel(), np.zeros(8, bool)]
    if (
        not (np.diff(points[:36:3, 0]) > 0).all()
        or not (points[:, 0] < 0).all()
        or not np.array_equal(np.linalg.norm(blink, axis=1) > 0.001, live)
        or blink[36:].any()
    ):
        raise ValueError("Changed medial orientation or blink mask")
    # Positive bank, outer to inner. The eight neutral-only extensions
    # distribute the turn that would otherwise collect at the last post.
    rest = [
        [-0.03983204, 0.00425712, 0.00136315],
        [-0.06066033, 0.00941618, 0.03035653],
        [-0.03380103, 0.00798349, 0.03075429],
        [-0.02501658, 0.00273396, 0.0120215],
        [-0.04996199, 0.01754566, 0.05846263],
        [-0.03994313, 0.00503615, 0.01629557],
        [-0.00873238, -0.00123259, 0.00793302],
        [-0.0278241, 0.01023166, 0.06605974],
        [-0.00644581, 0.00737868, 0.08256975],
        [0.01256772, 0.01364621, 0.02870077],
        [0.02578446, 0.01672895, 0.04319011],
        [0.01984365, 0.0189356, 0.0618031],
        [0.02216495, 0.01935212, 0.03586733],
        [0.02180909, 0.02521052, 0.05150942],
        [-0.01087136, 0.00984988, 0.01094118],
        [0.02575772, 0.02642514, 0.04583385],
        [0.02135388, 0.02417882, 0.04553878],
        [0.05495719, 0.02015712, -0.01786675],
        [0.03543778, 0.03079488, 0.05089008],
        [0.04178656, 0.02913595, 0.05275457],
        [0.12105992, 0.02757751, -0.04152079],
        [0.05348718, 0.03764172, 0.06193164],
        [0.05730858, 0.02462522, 0.04572366],
        [0.1315054, 0.03345294, -0.04991997],
        [0.0613071, 0.03693008, 0.04280879],
        [0.07707853, 0.02307062, 0.02618266],
        [-0.01139703, -0.00725872, 0.07910824],
        [0.02653833, 0.02954715, 0.02457384],
        [0.02202252, -0.00322299, -0.00205005],
        [-0.01458981, -0.03200119, 0.10107597],
        [-0.00747764, -0.00797366, 0.01598836],
        [-0.01441621, -0.02717423, 0.01143158],
        [0.03013829, -0.01690516, 0.07504962],
        [-0.02169435, -0.03056818, -0.05151753],
        [0.00057492, -0.01680525, -0.0582847],
        [0.04264096, 0.00603873, -0.04633696],
        # Fourth rail.
        [-0.00015506, -0.04371563, -0.08348287],
        [0.09211427, -0.01270085, -0.14997772],
        [0.07408588, -0.00168701, -0.15341933],
        [0.0919622, 0.04939966, -0.07583361],
        [0.20029518, 0.10445156, 0.02920511],
        [0.03619976, 0.00026338, -0.00464691],
        [-0.05941835, -0.0387266, -0.00855757],
        [-0.02300709, -0.03549059, -0.07923455],
    ]
    correction = np.zeros_like(blink, dtype=float)
    correction[live] = [
        [0.03843979, -0.00453196, -0.00043333],
        [0.05079955, -0.00355343, 0.02966673],
        [0.04509838, -0.00237773, 0.00728951],
        [0.01099944, 0.00489854, -0.01248625],
        [0.06141376, -0.00372162, 0.00748315],
        [0.08749741, 0.00084687, 0.01012098],
        [-0.00315439, 0.00852162, -0.00827079],
        [0.03873026, 0.01574099, 0.00944144],
        [0.090934, 0.02720202, 0.01186369],
        [0.00044603, 0.00418391, 0.04943471],
        [-0.07469926, 0.00646466, 0.06738693],
        [-0.00468412, 0.00358671, 0.06176373],
        [-0.03125179, -0.00976572, 0.080049],
        [-0.01089273, -0.0039151, 0.0501673],
        [-0.00273986, -0.00475735, 0.03511687],
        [-0.01779498, -0.01526653, 0.02813797],
        [-0.02365722, -0.0288447, 0.00023534],
        [-0.01837211, -0.03313104, -0.00995093],
        [-0.00260059, -0.03913699, -0.00729234],
        [-0.00319082, -0.00455809, -0.01092028],
        [0.01436223, 0.01260748, 0.00320833],
    ]
    return np.stack((rest, correction)) * [-1, 1, 1]
