"""Build a sparse lower-face cage rather than decimating the delivered mesh."""

import inspect
from source_mouth_templates import replace_once


def lower_columns(cols):
    assert cols >= 5 and cols % 2 == 1
    bands = (cols + 1) // 3
    return tuple(round(i * (cols - 1) / bands) for i in range(bands + 1))


def lower_front_band(row, cols, transition):
    """Connect sparse quads to the intact mouth ring without a T junction."""
    result = []
    a, b = row * cols, (row + 1) * cols
    columns = lower_columns(cols)
    for segment, (i, j) in enumerate(zip(columns, columns[1:])):
        if not transition:
            result.append((a+i, a+j, b+j, b+i))
        elif j - i == 3:
            # One centered quad receiving the high row; both corners get
            # their own triangle rather than pulling all fine edges downhill.
            result.extend(((a+i, a+j, b+i+2, b+i+1),
                           (a+i, b+i+1, b+i),
                           (a+j, b+j, b+i+2)))
        elif segment % 2 == 0:
            result.append((a+i, a+j, b+i+1, b+i))
            result.extend((a+j, b+k+1, b+k) for k in range(i+1, j))
        else:
            result.append((a+i, a+j, b+j, b+j-1))
            result.extend((a+i, b+k+1, b+k) for k in range(i, j-1))
    return result


def build_chin_sweep(verts, rows, outer):
    """Continue the sparse chin rows directly into the cheek rail."""
    assert len(rows) == len(outer) >= 3 and rows[0][-1] == outer[0]
    underside, cheek = [], []
    stations = list(range(0, len(rows), 2))
    if stations[-1] != len(rows) - 1:
        stations.append(len(rows) - 1)

    # Keep the seam to the already accepted posterior collar byte-for-byte.
    # Only the foremost band is re-routed: its front side vertex used to
    # feed both the cap and a separate strip, concentrating the curvature.
    for lo, hi in zip(stations, stations[1:]):
        near, far = rows[lo], rows[hi]
        for j in range(len(near) - 2):
            underside.append((near[j+1], near[j], far[j], far[j+1]))
        if lo == 0 and hi == 2:
            shoulder = outer[1]
            cheek.extend(((near[-1], near[-2], far[-2], shoulder),
                          (far[-2], far[-1], outer[2], shoulder)))
            # The first side station is no longer needed, but the next
            # station is still the exact outer rail of the posterior collar.
        else:
            if hi - lo == 2:
                mid = rows[lo+1][-1]
                underside.extend(((near[-1], near[-2], far[-2], mid),
                                  (mid, far[-2], far[-1])))
            else:
                underside.append((near[-1], near[-2], far[-2], far[-1]))
            for k in range(lo, hi):
                cheek.append((rows[k][-1], rows[k+1][-1], outer[k+1], outer[k]))
    # Give the inner station a little of the same sweep without touching
    # points used by the preserved lower rim or midline.
    row = rows[stations[1]]
    center, side = verts[row[0]], verts[row[-1]]
    for j, i in enumerate(row[1:-1], 1):
        t = j / (len(row) - 1)
        q = t*t*(2-t)
        old = verts[i]
        target = (side[0] * t, center[1] + q*(side[1]-center[1]),
                  center[2] + q*(side[2]-center[2]))
        verts[i] = tuple(a + .32*(b-a) for a,b in zip(old,target))
    return underside, cheek


def orient_chin_transition(verts, cheek):
    """Classify the single bent strip by its actual dominant outward axis."""
    down, side = [], []
    for face in cheek:
        # Projected signed area (Newell normal). Existing pipeline checks
        # validate the same face's final orientation after boundary fairing.
        yz = xy = 0.0
        for a, b in zip(face, face[1:] + face[:1]):
            x, y, z = verts[a]
            u, v, w = verts[b]
            yz += y*w - z*v
            xy += x*v - y*u
        if max(yz, -xy) <= 1e-12:
            raise ValueError(f"Inward chin transition face {face}: x={yz}, z={xy}")
        (down if -xy >= yz else side).append(face)
    return down, side


def underside_bands(rows):
    """Omit every other interior depth row; preserve all lateral rim points."""
    faces = []
    start = 0
    while start < len(rows) - 1:
        end = min(start + 2, len(rows) - 1)
        near, far = rows[start], rows[end]
        last = len(near) - 2
        for i in range(len(near) - 1):
            if end - start == 2 and i == last:
                rim = rows[start+1][-1]
                faces.extend(((near[i+1], near[i], far[i], rim), (rim, far[i], far[i+1])))
            else:
                faces.append((near[i+1], near[i], far[i], far[i+1]))
        start = end
    return faces


def compact_cage(verts, faces):
    retained = sorted({i for face in faces for i in face})
    remap = {i: new for new, i in enumerate(retained)}
    return [verts[i] for i in retained], [tuple(remap[i] for i in f) for f in faces], remap


def adapt_lower_topology(source, sweep_enabled=True):
    anchor = "def build_face():"
    chin_functions = (build_chin_sweep, orient_chin_transition) if sweep_enabled else (underside_bands,)
    functions = (lower_columns, lower_front_band, *chin_functions, compact_cage)
    source = replace_once(
        source, anchor, "\n\n".join(inspect.getsource(f) for f in functions) + "\n\n" + anchor,
    )
    source = replace_once(
        source,
        "    shell_faces = []\n    for j in range(rows - 1):",
        "    shell_faces = []\n"
        "    assert mj0 >= 2\n"
        "    for j in range(rows - 1):\n"
        "        if j < mj0:\n"
        "            shell_faces.extend(lower_front_band(j, cols, j == mj0 - 1))\n"
        "            continue",
    )
    source = replace_once(
        source,
        "    base = [verts[i] for i in range(cols)]\n    previous = list(range(cols))",
        "    previous = list(lower_columns(cols))\n    base = [verts[i] for i in previous]\n    bottom_rows = [previous]",
    )
    source = replace_once(source, "            q = i / (cols - 1)", "            q = i / (len(base) - 1)")
    if "outline_trace['underside'].append" in source:
        source = replace_once(
            source,
            "            if i == cols - 1:\n                outline_trace['underside']",
            "            if i == len(base) - 1:\n                outline_trace['underside']",
        )
    source = replace_once(
        source,
        "        for i in range(cols - 1):\n"
        "            shell_faces.append((previous[i + 1], previous[i], current[i], current[i + 1]))\n"
        "        previous = current\n"
        "        side_path.append(current[-1])\n"
        "    underside_count = len(shell_faces) - front_count",
        "        bottom_rows.append(current)\n"
        "        side_path.append(current[-1])\n"
        + ("" if sweep_enabled else "    shell_faces.extend(underside_bands(bottom_rows))\n")
        + "    underside_count = len(shell_faces) - front_count",
    )
    if sweep_enabled:
        source = replace_once(
            source,
            "    underside_count = len(shell_faces) - front_count\n"
            "    outer = [j * cols + cols - 1 for j in range(len(side_path))]\n"
            "    shell_faces.append((outer[0], side_path[1], outer[1]))\n"
            "    for j in range(1, len(side_path) - 1):\n"
            "        shell_faces.append((side_path[j], side_path[j + 1], outer[j + 1], outer[j]))",
            "    outer = [j * cols + cols - 1 for j in range(len(side_path))]\n"
            "    underside, cheek = build_chin_sweep(verts, bottom_rows, outer)\n"
            "    down, cheek = orient_chin_transition(verts, cheek)\n"
            "    underside.extend(down)\n"
            "    shell_faces.extend(underside)\n"
            "    underside_count = len(underside)\n"
            "    shell_faces.extend(cheek)\n"
            "    side_path = [side_path[0], *side_path[2:]]",
        )
    source = replace_once(
        source,
        '    face = mesh("Face shell editable half", verts, shell_faces, SKIN, mirror=True)',
        "    verts, shell_faces, remap = compact_cage(verts, shell_faces)\n"
        "    rear_ids = [remap[i] for i in rear_ids]\n"
        + (
            "    outline_trace['vertex_ids'] = [remap[i] for i in trace_ids]\n"
            if "outline_trace['vertex_ids']" in source else ""
        )
        + '    face = mesh("Face shell editable half", verts, shell_faces, SKIN, mirror=True)',
    )
    if sweep_enabled:
        source = replace_once(
            source,
            '        "chin_side_quads": len(side_path) - 2,\n        "chin_side_triangles": 1,',
            '        "chin_side_quads": sum(len(f) == 4 for f in cheek),\n'
            '        "chin_side_triangles": sum(len(f) == 3 for f in cheek),',
        )
    return replace_once(
        source,
        '        "chin_underside_quads": underside_count,',
        '        "chin_underside_quads": sum(len(f) == 4 for f in shell_faces[front_count:front_count+underside_count]),\n'
        '        "lower_face_topology": {"half_columns_before": cols, "half_columns_after": len(base),\n'
        '                                "mouth_rim_preserved": True,\n'
        + ('                                "continuous_chin_sweep": True,\n' if sweep_enabled else '')
        + '                                "lower_front_rows": mj0},',
    )
