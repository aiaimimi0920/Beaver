"""Original front-center crease profile for stylized six-slot faces."""

# In normalized face height. The checkpoint fades the crease to zero at the
# forehead and chin; both ends should now continue the left/right fold.
CENTER_PROFILE = (
    (0.0, 0.82), (0.12, 0.86), (0.26, 1.0), (0.38, 0.95),
    (0.60, 0.89), (0.82, 0.94), (1.02, 0.92),
)


def apply_profile(calibration):
    calibration["face_center_crease_profile"] = [list(row) for row in CENTER_PROFILE]


def instrument_pipeline(source):
    anchor = 'from eye_socket import fit_pocket_clearance'
    if source.count(anchor) != 1:
        raise ValueError("Center crease probe lost its subdivision anchor")
    probe = """center_group = shell.data.attributes["FacialCreaseGroup"]
center_edges = [entry for entry in new_crease_edges if center_group.data[entry[0]].value == 1]
center_heights = [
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

"""
    return source.replace(anchor, probe + anchor, 1)
