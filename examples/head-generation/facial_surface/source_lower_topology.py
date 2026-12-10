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


def adapt_lower_topology(source):
    anchor = "def build_face():"
    functions = (lower_columns, lower_front_band, underside_bands, compact_cage)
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
        "    shell_faces.extend(underside_bands(bottom_rows))\n"
        "    underside_count = len(shell_faces) - front_count",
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
    return replace_once(
        source,
        '        "chin_underside_quads": underside_count,',
        '        "chin_underside_quads": sum(len(f) == 4 for f in shell_faces[front_count:front_count+underside_count]),\n'
        '        "lower_face_topology": {"half_columns_before": cols, "half_columns_after": len(base),\n'
        '                                "mouth_rim_preserved": True,\n'
        '                                "lower_front_rows": mj0},',
    )
