"""One uninterrupted helix highlight, two non-overlapping ear islands per side."""


def pinna_detail(cage):
    """Match the generated fold pigment on the bowl, never on the reverse."""
    import numpy as np

    # Oblique projection keeps the stroke in the groove instead of compressing
    # it where the lip turns away from a frontal camera.
    p = cage.pos - cage.pos[cage.line[0]]
    p = p * (63 / p[cage.line[-1], 2])
    u = (p[:, 0] + p[:, 1]) / np.sqrt(2)
    face = np.column_stack((0.023 + u / 48, (p[:, 2] + 20) / 85))
    # Leave skin-coloured space between the upper weld and the arc of
    # pigment. Ease the whole neighbourhood so the stroke is not clipped
    # at the temple or kinked at the first interior spoke.
    offset = (face - (0.31, 0.76)) / (0.27, 0.22)
    face[:, 0] -= 0.04 * np.exp(-np.sum(offset**2, axis=1))

    # Unroll the back as a rectangular panel and two nested C's. The free
    # edge is at the skull. Pack this island into the unpainted lower strip
    # of the *same* ear swatch; the rear winding needs the exchanged axes.
    back = np.zeros_like(face)
    rows, cols = cage.rear.shape
    back[cage.rear] = np.indices((rows, cols)).transpose(1, 2, 0)
    for layer, ids in enumerate(cage.rim[-2:2:-1], 1):
        reach = layer * 0.82
        x = np.linspace(0, cols - 1 + reach, cols)
        y = np.linspace(-reach, rows - 1 + reach, rows)
        back[ids[:cols]] = np.column_stack((np.full(cols, y[0]), x))
        back[ids[cols - 1 : cols - 1 + rows]] = np.column_stack(
            (y, np.full(rows, x[-1]))
        )
        back[ids[: -cols - 1 : -1]] = np.column_stack((np.full(cols, y[-1]), x))
    back = (0.025, 0.025) + (back - back.min(0)) / np.ptp(back, axis=0) * (0.95, 0.165)
    cut = cage.front * 2
    uv = np.vstack((face[cage.tri[:cut]], back[cage.tri[cut:]]))
    area = np.linalg.det(uv[:, 1:] - uv[:, :1])
    if not (
        (area > 1e-6).all()
        and uv.min() > 0.01
        and uv.max() < 0.99
        and uv[:cut, :, 1].min() > 0.20
    ):
        raise ValueError("Folded ear swatch or lost texture padding")
    return uv


def pinna_maps(data, position, order, plans, faceuv):
    import numpy as np

    if list(data.uv_layers.keys()) != ["UVMap", "UV2", "DetailUV"]:
        raise ValueError("Unrecognised ear atlas")
    tex = np.empty((*order.shape, 3, 2), np.float32)
    for channel, layer in enumerate(data.uv_layers):
        old = np.empty((len(data.polygons), 3, 2), np.float32)
        layer.data.foreach_get("uv", old.ravel())
        tex[: len(old), :, channel] = old
    for plan in plans:
        uv = plan.detail
        # Only the face projection follows a re-seated weld. Preserve the
        # skin's paint coordinates and the split islands on either side.
        projected = np.unique(plan.projected)
        if getattr(plan, "span", None) is not None:
            projected = np.union1d(projected, plan.bridge.tri)
        if len(projected):
            samples = np.array(
                [faceuv(x, z + 0.021) for x, _, z in position[projected]]
            )
            mask = np.isin(order, projected)
            tex[mask, 1] = samples[np.searchsorted(projected, order[mask])]
        tex[plan.target, :, 0] = (0.60, 0.50) + uv * (0.35, -0.35)
        tex[plan.target, :, 1] = np.array(
            [faceuv(x, z + 0.021) for x, _, z in position[plan.tri.ravel()]]
        ).reshape(-1, 3, 2)
        tex[plan.target, :, 2] = uv
    return tex


def pinna_light(
    faces, tags, decoded, corners, position, order, plans, *, fair_weld=False
):
    """The skin owns the welded fan. Keep the existing split at the top end."""
    import numpy as np

    def fair_line(line, field):
        # A long lower bridge meets short skin edges. Centripetal spacing
        # prevents it dominating the turn, without pretending all steps are
        # equal. Match the tangent of the two untouched upper stations.
        length = np.linalg.norm(np.diff(position[line], axis=0), axis=1)
        step = np.sqrt(length)
        slope = np.diff(np.eye(len(line)), axis=0) / step[:, None]
        bend = np.diff(slope, axis=0) * (2 / (1 / step[1:] + 1 / step[:-1]))[:, None]
        free = bend[:, 1:9]
        target = field[line]
        delta = np.linalg.solve(free.T @ free + 8 * np.eye(8), free.T @ (bend @ target))
        fitted = target[1:9] - delta
        return fitted / np.linalg.norm(fitted, axis=1, keepdims=True)

    output = np.empty((*order.shape, 3))
    output[: len(faces)] = np.asarray(corners).reshape(-1, 3, 3)
    skin = tags == 1
    original = decoded.reshape(-1, 3, 3)[skin]
    owned = np.zeros_like(order, dtype=bool)
    for plan in plans:
        # Angle-weight each incident sector. A diagonal with two tiny
        # triangles must not get two votes in the outer rim highlight.
        joint = plan.joint
        sectors = plan.tri
        span = getattr(plan, "span", None)
        if span is not None:
            # Meet both skin banks and the return on a single fan, including
            # the two jaw spokes behind the lobe. Keep the split at the crest.
            joint = plan.root[:12]
            bank = np.unique(span.bank[:16, :4])
            attached = faces[skin & np.isin(faces, bank).any(1)]
            sectors = np.vstack((sectors, attached, plan.bridge.tri))
        elif len(joint):
            attached = faces[skin & np.isin(faces, joint).any(1)]
            sectors = np.vstack((sectors, attached))
        points = position[sectors]
        left, right = (np.roll(points, k, 1) - points for k in (-1, 1))
        cross = np.cross(left, right)
        length = np.linalg.norm(cross, axis=2, keepdims=True)
        if not (length > 1e-9).all():
            raise ValueError("Degenerate ear sector")
        angle = np.arctan2(length, (left * right).sum(2, keepdims=True))
        normals = np.zeros_like(position)
        np.add.at(normals, sectors, cross / length * angle)
        ids = np.unique(plan.tri)
        if span is not None:
            ids = np.union1d(ids, np.r_[bank, plan.bridge.free])
        sizes = np.linalg.norm(normals[ids], axis=1, keepdims=True)
        if not (sizes > 0.25).all():
            raise ValueError("Cancelling ear normal fans")
        normals[ids] /= sizes
        if span is not None:
            output[plan.bridge.target] = normals[plan.bridge.tri]
            # Preserve authored splits and blend into the existing cheek
            # field over the last two columns. Never smooth across a cut.
            weights = np.outer(np.r_[np.ones(13), 0.8, 0.5, 0.25], [1, 1, 0.65, 0.3])
            for row, col in np.ndindex(weights.shape):
                i = span.bank[row, col]
                if i in plan.root:
                    continue
                fan = original[faces[skin] == i]
                if np.linalg.norm(fan - fan[0], axis=1).max() > 0.0002:
                    if i in plan.bridge.tri:
                        raise ValueError("Unexpected split at the lower cheek return")
                    continue
                direction = fan[0] + weights[row, col] * (normals[i] - fan[0])
                direction /= np.linalg.norm(direction)
                shared = order == i
                output[shared] = direction
                owned[shared] = True
            owned |= np.isin(order, np.r_[span.heel, plan.bridge.free])
        for station, i in enumerate(plan.root):
            mask = faces[skin] == i
            fan = original[mask]
            if np.linalg.norm(fan - fan[0], axis=1).max() > 0.0002:
                raise ValueError("Unexpected split on the cheek side of the pinna")
            direction = fan[0]
            if i in joint:
                # Meet the angle-weighted surface on both sides of the
                # relocated seam, tapering back to the untouched skin fans.
                mix = min(1.0, 0.38 * station, 0.31 * (9 - station))
                if span is not None:
                    mix = min(1.0, 0.34 * (12 - station))
                direction = direction + mix * (normals[i] - direction)
                direction /= np.linalg.norm(direction)
            shared = order == i
            owned[shared] = True
            output[shared] = direction
            if i != plan.root[-1]:
                normals[i] = direction
        if fair_weld:
            # Solve once for the shared fan, prior to split-normal encoding.
            # Preserve both the cheek and ear corners of every fixed fan.
            normals[plan.joint] = fair_line(plan.root[:11], normals)
            shared = np.isin(order, joint)
            output[shared] = normals[order[shared]]
        output[plan.target] = normals[plan.tri]
    # Only the existing root fans need codec calibration. The top sector
    # and the cheek occupy the same position but have distinct directions.
    groups, ids = np.unique(
        np.column_stack((order[owned], output[owned])), axis=0, return_inverse=True
    )
    label = np.full(order.shape, -1)
    label[owned] = ids.ravel()
    return list(map(tuple, output.reshape(-1, 3))), label, np.arange(len(groups))
