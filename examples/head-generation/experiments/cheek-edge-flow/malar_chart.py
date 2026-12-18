"""Trace the interrupted cheek landing from the lower-lid grid, before any edits."""


def malar_chart(lower, side, cells, faces, hard, follow, split):
    """Walk oriented edges, not nearest coordinates or the current vertex numbering."""
    from types import SimpleNamespace

    import numpy as np

    if side not in (-1, 1) or len(lower) != 63:
        raise ValueError("Missing lower malar bank")
    grid = np.asarray(lower[:27]).reshape(9, 3)
    tail = np.array([follow(b, c) for _, b, c in grid])
    if any(follow(a, b) != c for a, b, c in grid):
        raise ValueError("Broken lower malar grid")

    def beyond(rows, u, v):
        # The mirrored bank presents the same disk with opposite winding.
        rows = rows[:, ::side]
        i, j = np.where((rows == u) & (np.roll(rows, -1, axis=1) == v))
        if len(i) != 1:
            raise ValueError("Missing or ambiguous malar edge")
        return np.roll(rows[i[0]], -j[0])[2:]

    # Enter the octagon from the intact quad below it. The two old
    # triangles at the fork lead into the only enclosed four-sided cell.
    top, left, fork, low = tail[2:6]
    foot = follow(grid[5, 2], low)
    root, check = beyond(cells, low, foot)
    (a,) = beyond(faces, fork, root)
    (d,) = beyond(faces, left, fork)
    b, c = beyond(cells, d, a)
    (stop,) = beyond(faces, c, b)
    end, base = beyond(cells, a, root)
    outer, near = beyond(cells, a, base)
    seam, lock = beyond(cells, b, outer)
    anchor, back = beyond(cells, c, stop)
    far, upper = beyond(cells, d, c)
    if (
        (check, near, lock, far) != (fork, b, stop, back)
        or tuple(beyond(cells, left, d)) != (upper, top)
        or tuple(beyond(faces, d, fork)) != (a,)
        or tuple(beyond(faces, d, a)) != (b,)
        or tuple(beyond(faces, d, b)) != (c,)
    ):
        raise ValueError("Changed malar disk or diagonal")
    active = np.r_[
        fork,
        root,
        end,
        base,
        outer,
        back,
        upper,
        top,
        left,
        low,
        foot,
        grid[[4, 3, 2, 5, 1], 2],
        grid[[3, 2, 4], 1],
        grid[6, 2],
        tail[6],
        grid[[5, 1, 6], 1],
        a,
        b,
        c,
        d,
    ]
    protected = {seam, stop, anchor}
    if (
        len(set(active)) != 28
        or hard.intersection(active)
        or len(protected) != 3
        or not protected <= hard
        or np.isin([a, b, c, d], grid).any()
    ):
        raise ValueError("Overlapping or protected malar support")

    rim = np.array([left, fork, root, a, b, stop, c, d])
    (removed,) = np.flatnonzero(np.isin(cells, rim).all(1))
    slots = np.flatnonzero(np.isin(faces, rim).all(1))
    if len(slots) != 6 or set(cells[removed]) != {a, b, c, d}:
        raise ValueError("Unexpected malar footprint")
    woven = np.array([[left, fork, root, a], [d, left, a, b], [b, stop, c, d]])
    # Three donor triangles already have the right orientation. Keep the
    # precise loop order and slots on those; replace only the other three.
    old = faces[slots]
    keep = [{fork, root, a}, {b, stop, c}, {b, c, d}]
    change = [i for i, f in zip(slots, old, strict=True) if set(f) not in keep]
    if len(change) != 3:
        raise ValueError("Unexpected malar cuts")
    cuts = np.array([[fork, a, left], [left, a, b], [left, b, d]])[:, ::side]
    # Change one adjacent export diagonal, never the edges of that quad.
    neighbor = np.array([anchor, back, c, stop])
    where, target = split(neighbor, cells, faces)
    return SimpleNamespace(
        active=active,
        protected=protected,
        rim=rim,
        neighbor=neighbor,
        removed=int(removed),
        woven=woven[:, ::side],
        slots=np.r_[change, where],
        cuts=np.vstack((cuts, target)),
    )


def malar_handles():
    """Relative mm controls for the landing, the two supporting rails and their live tips."""
    import numpy as np

    # Joint fit on the two original banks. The last four handles redistribute
    # the old inner cell; the other 24 retain the surrounding asymmetry.
    rest = np.array(
        [
            [-0.457460153, -0.397065106, -0.225873023],
            [-0.339433952, -0.263030820, -0.279455586],
            [-0.020632521, -0.074326871, -0.045091195],
            [0.153028968, 0.170039374, -0.063868703],
            [0.064415567, -0.076001936, -0.082500521],
            [0.170876203, 0.655085934, 0.090236807],
            [0.042480756, 0.197627762, 0.063114852],
            [-0.046422903, -0.002881130, 0.093814424],
            [0.276287775, 0.531873948, -1.300184079],
            [-0.183244688, -0.136928347, -0.077069725],
            [-0.021707080, -0.061471556, -0.172823726],
            [0.001880352, -0.030362693, -0.000004362],
            [-0.027389730, -0.022402743, 0.026873972],
            [-0.050902014, -0.026124929, 0.056330447],
            [-0.030955579, -0.021439386, -0.058834317],
            [-0.010295735, 0.002370382, -0.010746879],
            [-0.010064316, -0.007345070, 0.028738709],
            [-0.043368404, -0.009567851, 0.008804817],
            [-0.038212767, -0.009820089, 0.005634322],
            [0.031354336, 0.042358447, -0.030355552],
            [-0.061874462, 0.050985481, 0.008965020],
            [-0.001208579, 0.001762054, 0.011629259],
            [-0.004807098, 0.013023032, 0.017699608],
            [0.037457826, 0.022853976, 0.008256857],
            [0.249321645, 0.405560688, 0.166095617],
            [0.144735811, 0.012088524, 0.268030125],
            [1.262269489, 2.587291786, 0.988752061],
            [1.328843197, 1.966516882, -0.130533749],
        ]
    )
    live = np.r_[0, 7:10, 11:24]
    change = np.zeros_like(rest)
    change[live] = [
        [-0.066641518, 0.006697232, -0.001580211],
        [0.011508494, 0.000791457, 0.010295223],
        [-0.022746792, 0.010179850, -0.000794536],
        [-0.051663837, -0.038245536, 0.017703199],
        [-0.001929514, 0.046552834, -0.011796646],
        [-0.030785626, 0.034995141, -0.015065479],
        [-0.005479966, 0.005544878, -0.004927421],
        [-0.005207857, -0.004471809, -0.025359361],
        [0.001619517, -0.001475005, -0.000198786],
        [-0.046106351, 0.013728523, 0.008673335],
        [-0.020841973, 0.009551311, 0.013818166],
        [0.020875603, 0.012003226, 0.051828043],
        [-0.018017019, -0.057025829, -0.029859404],
        [-0.052018288, -0.039322599, 0.014904374],
        [0.010355610, -0.041464567, 0.051604557],
        [-0.001424817, 0.000098924, 0.006209945],
        [-0.019043231, -0.032112497, -0.007595840],
    ]
    return rest, change


def malar_endpoints(xyz, opposite, speech, offsets, side, handles, lift, shape):
    """Mirror only the recycled center. Preserve the original asymmetry around it."""
    import numpy as np

    old = xyz * 1000
    reflected = opposite * [-1000, 1000, 1000]
    if (side * old[:, 0] <= 0).any() or np.linalg.norm(
        old - reflected, axis=1
    ).max() >= 0.18:
        raise ValueError("Asymmetric malar banks")
    motion = offsets.copy()
    motion[:, 2] += lift(xyz)
    blink = ((xyz + motion).astype(np.float32) - xyz) * 1000
    mirror = np.array([side, 1, 1])
    rest, change = (v * mirror for v in handles)
    live = change.any(1)
    if not np.array_equal(blink.any(1), live) or (blink[live, 2] <= 0).any():
        raise ValueError("Changed malar blink mask")
    rest[-4:] += (reflected[-4:] - old[-4:]) * 0.5
    coords = shape(old, speech * 1000, rest) / 1000
    closed = ((coords * 1000 + blink + change) / 1000).astype(np.float32)
    shift = closed - coords
    delta = shift * 1000 - blink
    if (
        not np.isfinite(closed).all()
        or shift[~live].any()
        or (shift[live, 2] <= 0).any()
        or np.linalg.norm(delta, axis=1).max() >= 0.07
        or np.linalg.norm(rest[:-4], axis=1).max() >= 1.5
        or np.linalg.norm(rest[-4:], axis=1).max() >= 3.2
    ):
        raise ValueError("Invalid malar endpoints")
    shift[:, 2] -= lift(coords)
    return coords, shift, delta
