"""Authored coupled nasal profile, axes are Blender x/right, y/depth, z/up."""


def _bump(t, radius):
    """Return compact C2 kernel and derivative per meter."""
    s = t / radius
    if abs(s) >= 1:
        return (0.0, 0.0)
    q = 1.0 - s * s
    return (q * q * q, -6.0 * s * q * q / radius)


def _profile(x, z, apex_z, lift, lead, recess):
    radial, dradial = _bump(x, 0.020)
    if not radial:
        return (0.0,) * 6
    r = z - apex_z
    up, dup = _bump(r, 0.0255 if r < 0 else 0.022)
    tip, dtip = _bump(r, 0.011)
    lower, dlower = _bump(r + 0.0154, 0.0082)
    y = -lead * tip + recess * lower
    zp = lift * up
    return (
        y * radial,
        zp * radial,
        y * dradial,
        (-lead * dtip + recess * dlower) * radial,
        zp * dradial,
        lift * dup * radial,
    )


def coupled_profile_delta(x, z, apex_z, *, lift=0.00285, lead=0.00042, recess=0.00165):
    """Only depth and height change; horizontal rails are preserved."""
    return _profile(x, z, apex_z, lift, lead, recess)[:2]


def transport_normal(n, gradient):
    """Analytic inverse-transpose transport holds existing split/crease normals."""
    ay, bz, cy, dz = gradient
    assert 1.0 + dz > 0.75
    nz = (n[2] - bz * n[1]) / (1.0 + dz)
    nx = n[0] - ay * n[1] - cy * nz
    length = (nx * nx + n[1] * n[1] + nz * nz) ** 0.5
    return (nx / length, n[1] / length, nz / length)


def apply_coupled_nose(data, corner_normals, apex_z):
    from mathutils import Vector

    regions = data.attributes.get("NormalRegion")
    assert regions is not None, "Missing exterior skin ownership"
    skin = {
        i for p in data.polygons if regions.data[p.index].value == 1 for i in p.vertices
    }
    old = [v.co.copy() for v in data.vertices]
    face_normals = [p.normal.copy() for p in data.polygons]
    mouth = data.attributes["MouthOpenDelta"]
    before = [tuple(d.vector) for d in mouth.data]
    moved = {}
    maximum = 0.0
    for i in sorted(skin):
        v = data.vertices[i]
        dy, dz, *grad = _profile(v.co.x, v.co.z, apex_z, 0.00285, 0.00042, 0.00165)
        if not (dy or dz):
            continue
        assert v.co.z > apex_z - 0.025501 and abs(v.co.x) < 0.020
        v.co.y += dy
        v.co.z += dz
        moved[i] = grad
        maximum = max(maximum, (dy * dy + dz * dz) ** 0.5)
    assert moved and maximum < 0.00325
    data.update()
    for p, n in zip(data.polygons, face_normals):
        if any(i in moved for i in p.vertices):
            assert p.area > 1.0e-12 and p.normal.dot(n) > 0.78, (
                "Nasal profile reverses a source panel"
            )
    assert all(
        (v.co - old[v.index]).length < 1.0e-10
        for v in data.vertices
        if v.index not in moved
    )
    assert all(v.co.x == old[v.index].x for v in data.vertices)
    assert before == [tuple(d.vector) for d in mouth.data]
    # At x=0 the radial derivative is zero. Keep the preexisting differing
    # left/right loop normals instead of averaging across the central fold.
    for loop in data.loops:
        grad = moved.get(loop.vertex_index)
        if grad is not None:
            idx = loop.index
            corner_normals[idx] = Vector(transport_normal(corner_normals[idx], grad))
    return {
        "rule": "coupled-nasal-break-v1",
        "apex_before_m": apex_z,
        "candidate_vertices": len(moved),
        "maximum_delta_m": maximum,
        "preserved_x_topology_and_non_skin": True,
        "preserved_mouth_deltas": True,
        "bounds_relative_to_original_apex_m": [-0.0255, 0.022],
        "split_normals": "original loop normals analytically transported",
        "reference_data_embedded": False,
    }
