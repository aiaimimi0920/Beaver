"""Experimental local eyelid closure; neutral mesh and non-eye geometry stay fixed."""

from contour_warp import upper_shape, lower_shape


def adaptive_blink_lower_share(c):
    a = (c["eye_upper_arch"] + c["eye_lower_arch"]) / (2.0 * c["eye_half_width"])
    return 0.14 + 0.14 * max(0.0, min(1.0, (a - 0.42) / 0.18))


def blink_lower_share(c):
    if "blink_lower_share" not in c:
        return None
    v = c["blink_lower_share"]
    return adaptive_blink_lower_share(c) if (v is None or v == 0) else float(v)


def _q(u):
    u = max(0.0, min(1.0, u))
    return 1.0 - u * u * u * (10.0 + u * (-15.0 + 6.0 * u))


def _ap(t, c):
    h = c["height_m"]
    ce = c["origin_y_m"] + h * (
        c["eye_corner_y"] + c["eye_corner_slope"] * max(-1.0, min(1.0, t))
    )
    if abs(t) >= 1.0:
        return ce, ce, ce
    up = ce + h * c["eye_upper_arch"] * (
        upper_shape(t, c)
        if c.get("eye_upper_asymmetry", 0) or c.get("eye_upper_angularity", 0)
        else max(0, 1 - abs(t) ** c["eye_horizontal_power"]) ** c["eye_upper_power"]
    )
    lo = ce - h * c["eye_lower_arch"] * (
        lower_shape(t, c)
        if c.get("eye_lower_shoulder", 0)
        else max(0, 1 - abs(t) ** c["eye_lower_horizontal_power"])
        ** c["eye_lower_power"]
    )
    return ce, up, lo


def closure_delta(x, y, kind, c):
    if kind == "lateral":
        return c.get("lateral_blink_follow", 0.85) * closure_delta(x, y, "skin", c)
    h = c["height_m"]
    t = (abs(x) / h - c["eye_center_x"]) / c["eye_half_width"]
    sh = blink_lower_share(c)
    if sh is None:
        if abs(t) >= 1.0:
            return 0.0
        ce, up, lo = _ap(t, c)
        se = ce - 0.0015 * (1 - t * t)
    else:
        c0, u0, l0 = _ap(0.0, c)
        d0 = c0 - (l0 + sh * (u0 - l0))
        cd = min(0.0065, 0.80 * max(0.0, d0 - 0.0018)) if d0 > 0 else 0.0
        if abs(t) >= 1.0:
            if cd <= 0.0:
                return 0.0
            rt = (
                min(0.70, max(0.0, (c["eye_center_x"] / c["eye_half_width"] - 1.0) * 0.5))
                if t < 0
                else 0.80
            )
            if rt <= 0.0 or abs(t) >= 1.0 + rt:
                return 0.0
            hw = _q((abs(t) - 1.0) / rt)
            ce, _, _ = _ap(t, c)
            if kind in ("upper", "lower"):
                return -cd * hw
            if kind == "upper_ink":
                return (ce - y - cd) * hw
            if kind != "skin":
                return 0.0
            return -cd * hw * 0.98 * _q(abs(y - ce) / (0.024 if y >= ce else 0.018))
        ce, up, lo = _ap(t, c)
        if d0 > 0:
            se = ce - cd - (d0 - cd) * (1 - t * t)
        else:
            b = ce - min(0.0015 * (1 - t * t), 0.25 * (ce - lo))
            se = b + (lo + sh * (up - lo) - b) * (1 - t * t)
    if kind == "upper_ink":
        return se - y
    if kind == "upper":
        return se - up
    if kind == "lower":
        return se - lo
    if kind != "skin":
        return 0.0
    if lo < y < up:
        return (se - y) * 0.98
    if y >= up:
        return (se - up) * 0.98 * _q(max(0, y - up) / 0.024)
    return (se - lo) * 0.98 * _q(max(0, lo - y) / 0.018)


def build_blink_shapes(
    obj, ordinals, calibration, ink_floor_closure=False, *, skin_offsets=None
):
    data = obj.data
    regions = data.attributes["NormalRegion"]
    tags = {}
    for name, ordinal in ordinals.items():
        if ink_floor_closure and name.startswith("Upper lash "):
            tags[ordinal] = "upper_ink"
        elif name.startswith(
            (
                "Upper lash ",
                "Upper skin lid ",
                "Upper swept lash tuft ",
                "Attached outer lash wing ",
                "Inner forked lash blade ",
            )
        ):
            tags[ordinal] = "upper"
        elif name.startswith(
            ("Lower lash ", "Lower skin lid ", "Lower outer lash tuft ")
        ):
            tags[ordinal] = "lower"
        elif name.startswith(
            (
                "Outer lateral eye liner ",
                "Outer companion lash ",
                "Embedded lateral child ",
            )
        ):
            tags[ordinal] = "lateral"
    memberships = [set() for _ in data.vertices]
    for polygon in data.polygons:
        region = regions.data[polygon.index].value
        kind = "skin" if region == 1 else tags.get(region % 1000)
        if kind:
            for i in polygon.vertices:
                memberships[i].add(kind)
    ink_floors = {}
    if skin_offsets is not None:
        for i in skin_offsets:
            if memberships[i] != {"skin"} or not data.vertices[i].co.x:
                raise ValueError("Blink offsets must stay on independent skin")
    for vertex in data.vertices:
        if "upper_ink" in memberships[vertex.index]:
            station = round(vertex.co.x, 8)
            ink_floors[station] = min(
                ink_floors.get(station, float("inf")), vertex.co.z + 0.021
            )
    report = {}
    for side, name in [(-1, "blink.L"), (1, "blink.R")]:
        key = obj.shape_key_add(name=name)
        changed = []
        for vertex in data.vertices:
            if side * vertex.co.x <= 0 or not memberships[vertex.index]:
                continue
            # A shared skin/lash vertex follows the explicit lid boundary.
            kinds = memberships[vertex.index]
            kind = (
                "upper_ink"
                if "upper_ink" in kinds
                else (
                    "upper"
                    if "upper" in kinds
                    else (
                        "lower"
                        if "lower" in kinds
                        else "lateral"
                        if "lateral" in kinds
                        else "skin"
                    )
                )
            )
            height = (
                ink_floors[round(vertex.co.x, 8)]
                if kind == "upper_ink"
                else vertex.co.z + 0.021
            )
            dz = closure_delta(vertex.co.x, height, kind, calibration)
            distance = abs(dz)
            if skin_offsets is not None and vertex.index in skin_offsets:
                dx, dy, lift = skin_offsets[vertex.index]
                key.data[vertex.index].co.x += dx
                key.data[vertex.index].co.y += dy
                dz += lift
                distance = float((dx * dx + dy * dy + dz * dz) ** 0.5)
            if distance > 1e-10:
                key.data[vertex.index].co.z += dz
                changed.append(distance)
        key.value = 0.0
        assert changed, "Blink did not affect any eyelid vertices"
        report[name] = {
            "moved_vertices": len(changed),
            "maximum_displacement_m": max(changed),
            "neutral_weight": 0.0,
        }
    report["continuous_orientation"] = verify_pose_orientation(obj)
    share = blink_lower_share(calibration)
    report["lower_share"] = share
    report["closure_mode"] = (
        "legacy"
        if share is None
        else ("adaptive" if calibration.get("blink_lower_share") == 0 else "explicit")
    )
    report["scope"] = (
        "Experimental independent eyelid shapes; native posed visual acceptance pending"
    )
    return report


"""Minimum of a quadratic over the closed unit square, in floating-point arithmetic."""


def quadratic_minimum(a, b, c, d, e, f):
    # a + b*x + c*y + d*x*x + e*x*y + f*y*y
    points = [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)]
    if d > 0:
        for y in (0.0, 1.0):
            x = -(b + e * y) / (2 * d)
            if 0 < x < 1:
                points.append((x, y))
    if f > 0:
        for x in (0.0, 1.0):
            y = -(c + e * x) / (2 * f)
            if 0 < y < 1:
                points.append((x, y))
    determinant = 4 * d * f - e * e
    if d > 0 and f > 0 and determinant > 0:
        x = (e * c - 2 * f * b) / determinant
        y = (e * b - 2 * d * c) / determinant
        if 0 < x < 1 and 0 < y < 1:
            points.append((x, y))
    return min(
        (a + b * x + c * y + d * x * x + e * x * y + f * y * y, x, y) for x, y in points
    )


def verify_pose_orientation(obj):
    from math import isfinite

    data = obj.data
    keys = data.shape_keys.key_blocks
    basis = [v.co.copy() for v in keys["Basis"].data]
    deltas = {
        name: [v.co - basis[i] for i, v in enumerate(keys[name].data)]
        for name in ("MouthOpen", "blink.L", "blink.R")
    }
    lowest = (float("inf"), 0, 0, -1)
    for polygon in data.polygons:
        assert len(polygon.vertices) == 3, "Pose gate requires actual triangles"
        ids = list(polygon.vertices)
        assert not (
            any(deltas["blink.L"][i].length > 1e-10 for i in ids)
            and any(deltas["blink.R"][i].length > 1e-10 for i in ids)
        ), "One triangle couples both eye controls"
        p0, p1, p2 = [basis[i] for i in ids]
        e1, e2 = p1 - p0, p2 - p0
        normal = e1.cross(e2)
        scale = normal.length_squared
        assert scale > 1e-24, "Degenerate neutral triangle"
        blink = [deltas["blink.L"][i] + deltas["blink.R"][i] for i in ids]
        mouth = [deltas["MouthOpen"][i] for i in ids]
        b1, b2 = blink[1] - blink[0], blink[2] - blink[0]
        m1, m2 = mouth[1] - mouth[0], mouth[2] - mouth[0]
        coefficients = [
            1.0,
            normal.dot(b1.cross(e2) + e1.cross(b2)) / scale,
            normal.dot(m1.cross(e2) + e1.cross(m2)) / scale,
            normal.dot(b1.cross(b2)) / scale,
            normal.dot(b1.cross(m2) + m1.cross(b2)) / scale,
            normal.dot(m1.cross(m2)) / scale,
        ]
        assert all(isfinite(v) for v in coefficients), "Nonfinite pose coefficients"
        value, blink_weight, mouth_weight = quadratic_minimum(*coefficients)
        assert value > 1e-5, (
            "Eyelid or mouth pose folds a triangle: "
            f"triangle={polygon.index}, vertices={ids}, "
            f"orientation_ratio={value:.9g}, blink={blink_weight:.9g}, "
            f"mouth={mouth_weight:.9g}"
        )
        lowest = min(lowest, (value, blink_weight, mouth_weight, polygon.index))
    return {
        "triangles": len(data.polygons),
        "minimum_orientation_ratio": lowest[0],
        "worst_blink_weight": lowest[1],
        "worst_mouth_weight": lowest[2],
        "worst_triangle": lowest[3],
        "scope": "Floating-point analytic quadratic minimum over blink and MouthOpen [0,1]; no triangle couples both eyes. Not an intersection proof.",
    }
