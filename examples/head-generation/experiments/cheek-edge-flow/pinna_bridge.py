"""Close the lower cheek across the inside of the ear, on the skin layer."""


def pinna_bridge(plans, position, order, crown, network):
    from types import SimpleNamespace

    import numpy as np

    bridges = []
    cells = list(crown["cells"])
    for plan in plans:
        span = plan.span
        i, j, h = span.bank[2:5, 0]
        base, a, b, c, d = span.heel
        if base != h or np.isin(span.heel[1:], plan.root).any():
            raise ValueError("Invalid heel for the cheek return")
        # These four courses leave two triangular terminations against
        # the heel. Reuse its real edge and both of the lower jaw edges.
        new = np.arange(len(position), len(position) + 4)
        e, u, v, m = new
        quads = np.array([[i, e, m, j], [j, m, a, h], [e, u, b, m], [u, v, c, b]])
        ends = np.array([[m, b, a], [v, d, c]])
        pairs = quads[:, [[0, 1, 2], [0, 2, 3]]].reshape(-1, 3)
        tri = np.vstack((pairs, ends))[:, :: plan.side]
        target = np.arange(len(order), len(order) + len(tri))
        position = np.vstack((position, span.xyz))
        order = np.vstack((order, tri))
        xyz = position[tri]
        normals = np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0])
        if not (normals[:, 0] * plan.side > 1e-6).all():
            raise ValueError("Inverted or collapsed skin behind the lobe")
        added = quads[:, :: plan.side].tolist()
        cells.extend(added)
        plan.bridge = SimpleNamespace(
            slots=(),
            target=target,
            free=new,
            tri=tri,
            tags=np.ones(len(tri), int),
        )
        bridges.append(plan.bridge)
        plan.record["return"] = {
            "vertices": new.tolist(),
            "slots": target.tolist(),
            "heel": span.heel.tolist(),
            "cells": added,
            "sweep": span.shell.tolist(),
            "skin": plan.projected.tolist(),
        }
    paths, coupled = network(cells, set(crown["hard"]))
    crown.update(cells=cells, paths=len(paths), coupled=len(coupled))
    return position, order, bridges


def pinna_bridge_uv(plan, order, tex):
    """Continue the jaw's paint island, not the ear's separate detail swatch."""
    import numpy as np

    bridge = plan.bridge
    span = plan.span
    i, j, h = span.bank[2:5, 0]
    skin = order[: bridge.target[0]]

    # Select the actual skin triangles. The weld has several other UVs.
    def edge(u, v):
        (k,) = np.flatnonzero(np.isin(skin, [u, v]).sum(1) == 2)
        return tex[k, [skin[k].tolist().index(t) for t in (u, v)], 0].astype(float)

    a, b = edge(i, j)
    middle, c = edge(j, h)
    if not np.array_equal(b, middle):
        raise ValueError("Split pigment along the cheek extension")
    tangent = (c - a) * 0.5
    outward = tangent * [1, -1]
    frame = np.array([outward[::-1], tangent])
    # Jaw stations sit on column zero. Positive U runs toward the unused
    # skin margin. Fan out the rear welds rather than collapsing at the tip.
    chart = np.array(
        [
            [1.0, 0.0],
            [2.0, 0.22],
            [2.9, 0.51],
            [1.0, 1.15],
            [1.0, 2.1],
            [2.0, 1.8],
            [2.9, 1.59],
            [3.66, 1.22],
        ]
    )
    table = np.empty((int(bridge.free[-1]) + 1, 2))
    table[[i, j, h]] = [a, b, c]
    table[np.r_[bridge.free, span.heel[1:]]] = a + chart @ frame
    uv = table[bridge.tri]
    signed = -plan.side * np.linalg.det(uv[:, 1:] - uv[:, :1])
    if not (signed > 1e-7).all() or uv[:, :, 0].max() >= 0.50:
        raise ValueError("Folded skin swatch behind the ear")
    tex[bridge.target, :, 0] = uv
    tex[bridge.target, :, 2] = 0
