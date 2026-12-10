"""Original face and chin-bottom crease for stylized six-slot faces."""

import inspect

# In normalized face height. The checkpoint fades the crease to zero at the
# forehead and chin; both ends should now continue the left/right fold.
CENTER_PROFILE = (
    (0.0, 0.82), (0.12, 0.86), (0.26, 1.0), (0.38, 0.95),
    (0.60, 0.89), (0.82, 0.94), (1.02, 0.92),
)


def apply_profile(calibration):
    calibration["face_center_crease_profile"] = [list(row) for row in CENTER_PROFILE]


def underside_ridge_lift(x, depth_ratio, height):
    """Raise only the center-side collar; leave the ridge and outer rim in place."""
    u = abs(x) / (0.19 * height)
    if not 0 < u < 1:
        return 0.0
    ramp = min(1.0, max(0.0, depth_ratio / 0.10))
    return height * 0.0065 * ramp * u * (1 - u)**3 * (256 / 27)


def adapt_underside(source):
    anchor = "def upper_boundary_offset(y, q):"
    source = once(source, anchor, inspect.getsource(underside_ridge_lift) + "\n\n" + anchor)
    return once(
        source,
        "                    chin_underside_height(lift, q),",
        "                    chin_underside_height(lift, q) + underside_ridge_lift(half_width * q, back, H),",
    )


def once(source, anchor, replacement):
    if source.count(anchor) != 1:
        raise ValueError("Center crease probe lost its anchor: " + anchor[:60])
    return source.replace(anchor, replacement, 1)


def mark_underside_center(shell, front_count, front_edges, height):
    mesh = shell.data
    crease = mesh.attributes["crease_edge"]
    groups = mesh.attributes["FacialCreaseGroup"]
    underside = range(front_count, front_count + shell["underside_face_count"])
    keys = {tuple(sorted(ab)) for i in underside for ab in mesh.polygons[i].edge_keys}
    selected = []
    degrees = {}
    for e in mesh.edges:
        a, b = [mesh.vertices[i].co for i in e.vertices]
        if (tuple(sorted(e.vertices)) not in keys or max(abs(a.x), abs(b.x)) >= 1e-7
                or abs(a.y - b.y) <= 0.002 * height):
            continue
        assert groups.data[e.index].value == 0, "Underside midline overlaps an existing crease"
        crease.data[e.index].value = 0.9
        groups.data[e.index].value = 5
        selected.append((e.index, crease.data[e.index].value))
        for i in e.vertices:
            degrees[i] = degrees.get(i, 0) + 1
    endpoints = {i for i, d in degrees.items() if d == 1}
    front_ids = {i for idx, _ in front_edges for i in mesh.edges[idx].vertices}
    assert len(selected) >= 2 and max(degrees.values()) == 2 and len(endpoints) == 2
    assert len(endpoints & front_ids) == 1, "Chin-bottom crease must join front crease"
    depth = [mesh.vertices[i].co.y for i in endpoints]
    return selected, abs(depth[1] - depth[0])


def instrument_pipeline(source):
    binding = "sub = shell.modifiers.new"
    init = inspect.getsource(mark_underside_center) + """
center_group = shell.data.attributes["FacialCreaseGroup"]
center_edges = [entry for entry in new_crease_edges if center_group.data[entry[0]].value == 1]
underside_edges, underside_depth = mark_underside_center(shell, front_count, center_edges, H)
new_crease_edges.extend(underside_edges)
crease_counts["underside_center"] = len(underside_edges)
"""
    source = once(source, binding, init + binding)
    anchor = 'from eye_socket import fit_pocket_clearance'
    probe = """center_heights = [
    (shell.data.vertices[vertex].co.z - Y0) / H
    for index, _ in center_edges
    for vertex in shell.data.edges[index].vertices
]
assert min(center_heights) <= 0.12 and max(center_heights) >= 0.90, "Incomplete front center crease"
report["facial_crease"]["front_center"] = {
    "attribute": "crease_edge",
    "edges": len(center_edges),
    "height_range": [min(center_heights), max(center_heights)],
    "weight_range": [min(w for _, w in center_edges), max(w for _, w in center_edges)],
    "isolated_evaluated_effect": measure_crease_effect(shell, center_edges),
}
report["facial_crease"]["underside_center"] = {
    "attribute": "crease_edge",
    "edges": len(underside_edges),
    "depth_span_m": underside_depth,
    "connected_to_front": True,
    "isolated_evaluated_effect": measure_crease_effect(shell, underside_edges),
}

"""
    return once(source, anchor, probe + anchor)
