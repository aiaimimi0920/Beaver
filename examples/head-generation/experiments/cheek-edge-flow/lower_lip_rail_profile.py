"""Opt-in lower-lip/mentolabial profile for the verified authored head recipe."""

from bisect import bisect_right

# These are the existing authored midline rail elevations relative to the
# locked mouth rim, and the fitted displacements of our own geometry, in mm.
_RIM_Z_M = 1.5586744050184886
_KNOTS_MM = (
    1.7934540907542669,
    3.2410124937694036,
    4.706929127375361,
    6.271670262018915,
    8.182475964228388,
    10.74023048082995,
    14.585802952448603,
)
_SHIFT_MM = (
    0.0,
    0.08025466012319017,
    -0.42906899543082216,
    -1.05,
    -0.7812050553778889,
    -0.9356556780647315,
    0.0,
)
_SECOND_PER_MM = (
    0.35635232892181984,
    -0.48290503014369657,
    -0.0813747025137407,
    0.5782676130177935,
    -0.3492118694544234,
    0.31654877198022535,
    -0.34808273502995746,
)


def lower_lip_profile(x, z):
    """Depth offset and x/z derivatives, or None outside the authored rail."""
    p = (_RIM_Z_M - z) * 1000.0
    s = abs(x) / 0.019
    if s >= 1 or not _KNOTS_MM[0] < p < _KNOTS_MM[-1]:
        return None
    j = bisect_right(_KNOTS_MM, p) - 1
    h = _KNOTS_MM[j + 1] - _KNOTS_MM[j]
    f = (p - _KNOTS_MM[j]) / h
    a = 1 - f
    y0, y1 = _SHIFT_MM[j : j + 2]
    k0, k1 = _SECOND_PER_MM[j : j + 2]
    depth = a * y0 + f * y1 + (a * (a * a - 1) * k0 + f * (f * f - 1) * k1) * h * h / 6
    deriv = (y1 - y0) / h + (-(3 * a * a - 1) * k0 + (3 * f * f - 1) * k1) * h / 6
    radial = 1 + s * s * s * (-10 + s * (15 - 6 * s))
    radial_d = -30 * s * s * (1 - s) ** 2 / 0.019 * (-1 if x < 0 else 1)
    return 0.001 * depth * radial, 0.001 * depth * radial_d, -deriv * radial


def apply_lower_lip_rail(data, corner_normals):
    """Preserve mixed split normals and keep the rim/inner surfaces immovable."""
    from mathutils import Vector

    base = [v.co.copy() for v in data.vertices]
    regions = data.attributes["NormalRegion"]
    skin = {
        i for p in data.polygons if regions.data[p.index].value == 1 for i in p.vertices
    }
    nonskin = {
        i for p in data.polygons if regions.data[p.index].value != 1 for i in p.vertices
    }
    old = [p.normal.copy() for p in data.polygons]
    mouth = data.attributes["MouthOpenDelta"]
    original_morph = [tuple(d.vector) for d in mouth.data]
    moved = {}
    largest = 0.0
    for i in sorted(skin - nonskin):
        x, _, z = base[i]
        step = lower_lip_profile(x, z)
        if step is None:
            continue
        dy, grad_x, grad_z = step
        data.vertices[i].co.y += dy
        largest = max(largest, abs(dy))
        moved[i] = (grad_x, grad_z)

    assert 115 < len(moved) < 155 and largest < 0.0012, (
        "Unknown lower lip rail geometry"
    )
    assert all(
        v.co.x == base[v.index].x and v.co.z == base[v.index].z for v in data.vertices
    )
    data.update()
    count = 0
    extreme = 1.0
    for p, n in zip(data.polygons, old):
        if any(i in moved for i in p.vertices):
            turn = p.normal.dot(n)
            assert p.area > 1e-12 and turn > 0.80, "Lower lip rail reverses a panel"
            extreme = min(extreme, turn)
            count += 1
    for loop in data.loops:
        grad = moved.get(loop.vertex_index)
        if grad is not None:
            grad_x, grad_z = grad
            x, y, z = corner_normals[loop.index]
            corner_normals[loop.index] = Vector(
                (x - grad_x * y, y, z - grad_z * y)
            ).normalized()
    assert original_morph == [tuple(d.vector) for d in mouth.data]
    return {
        "rule": "lower-profile-curvature-rail-v1",
        "vertices": len(moved),
        "panels": count,
        "max_delta_m": largest,
        "min_panel_dot": extreme,
        "preserved_mouth_deltas": True,
    }
