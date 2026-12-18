"""Read the actual Face primitive (including sparse morph targets), never write a GLB."""

import json
import struct
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np


def primitive(path):
    raw = Path(path).read_bytes()
    magic, version, size, length, tag = struct.unpack_from("<4s4I", raw)
    if (magic, version, size, tag) != (b"glTF", 2, len(raw), 0x4E4F534A):
        raise ValueError("Not a binary glTF 2.0 file")
    doc = json.loads(raw[20 : 20 + length])
    length2, name = struct.unpack_from("<I4s", raw, 20 + length)
    data = memoryview(raw)[28 + length :]
    if name != b"BIN\0" or len(data) != length2:
        raise ValueError("Expected a single embedded BIN chunk")
    (mesh,) = doc["meshes"]
    (face,) = mesh["primitives"]
    if face.get("mode", 4) != 4:
        raise ValueError("Expected a triangle list")

    def read(key, kind, n, width):
        block = doc["bufferViews"][key["bufferView"]]
        if block["buffer"] != 0 or "byteStride" in block:
            raise ValueError("Unexpected buffer layout")
        start = block.get("byteOffset", 0)
        dtype = {5123: "<u2", 5125: "<u4", 5126: "<f4"}[kind]
        view = data[start : start + block["byteLength"]]
        return np.frombuffer(view, dtype, n * width, key.get("byteOffset", 0)).reshape(
            n, width
        )

    def attr(i):
        a = doc["accessors"][i]
        k, n = a["componentType"], a["count"]
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[a["type"]]
        if a.get("normalized") or n > 100000:
            raise ValueError("Unexpected face accessor")
        values = (
            read(a, k, n, width).copy() if "bufferView" in a else np.zeros((n, width))
        )
        if "sparse" in a:
            s = a["sparse"]
            where = s["indices"]
            ids = read(where, where["componentType"], s["count"], 1).ravel().astype(int)
            if np.any(np.diff(ids) <= 0):
                raise ValueError("Unordered sparse indices")
            values[ids] = read(s["values"], k, s["count"], width)
        if not np.isfinite(values).all():
            raise ValueError("Non-finite attribute")
        return values

    def coord(a):
        return attr(a)[:, [0, 2, 1]] * [1.0, -1.0, 1.0]

    attributes = face["attributes"]
    xyz, normals = (coord(attributes[key]) for key in ("POSITION", "NORMAL"))
    tri = attr(face["indices"]).reshape(-1, 3)
    names = mesh.get("extras", {}).get("targetNames", [])
    poses = {
        name: (coord(t["POSITION"]), coord(t["NORMAL"]))
        for name, t in zip(names, face.get("targets", []), strict=True)
    }
    uv = [attr(attributes[f"TEXCOORD_{j}"]) for j in range(3)] if poses else []
    return xyz, tri, normals, poses, uv


def rim(xyz, triangles, side):
    edges = Counter(
        tuple(sorted((a, b))) for f in triangles for a, b in zip(f, (*f[1:], f[0]))
    )
    adj = defaultdict(set)
    for (a, b), n in edges.items():
        if n == 1:
            adj[a].add(b)
            adj[b].add(a)
    low = min(xyz[i, 2] for i in adj)
    seed = max(
        (i for i in adj if abs(xyz[i, 0]) < 0.15 and xyz[i, 2] < low + 31),
        key=lambda i: xyz[i, 1],
    )
    (first,) = [j for j in adj[seed] if side * xyz[j, 0] > 0.15]
    path = [seed, first]
    while side * xyz[path[-1], 0] < 64:
        (nxt,) = adj[path[-1]] - {path[-2]}
        if nxt in path or side * (xyz[nxt, 0] - xyz[path[-1], 0]) <= 0:
            raise ValueError("Invalid jaw perimeter")
        path.append(nxt)
    pts = xyz[path]
    a, b = pts[-2:]
    pts[-1] = a + (b - a) * ((64 * side - a[0]) / (b[0] - a[0]))
    return pts


def local_chords(line, lengths, xs, span):
    """Evaluate equal-X windows without integrating from the far end of the jaw."""
    lateral = np.abs(line[:, 0])
    # Arc length is at least lateral distance. The chord to x-span cannot
    # start before this segment. Rebase here so that a change near the fold
    # has *bitwise zero* effect on an unchanged window at the other end.
    starts = np.maximum(0, np.searchsorted(lateral, xs - span, side="right") - 1)
    sample = np.empty((len(xs), 3, 3))
    for start in np.unique(starts):
        mask = starts == start
        arc = np.r_[0, np.cumsum(lengths[start:])]
        center = np.interp(xs[mask], lateral[start:], arc)
        grid = center[:, None] + [-span, 0, span]
        sample[mask] = np.stack(
            [np.interp(grid, arc, values) for values in line[start:].T], axis=-1
        )
    return np.diff(sample, axis=1).transpose(1, 0, 2)


def turns(line):
    delta = np.diff(line, axis=0)
    lengths = np.linalg.norm(delta, axis=1)
    arc = np.r_[0, np.cumsum(lengths)]
    count = round(arc[-1] / 2)
    grid = arc[-1] * np.arange(1, count) / count

    def sample(u):
        return np.stack([np.interp(u, arc, q) for q in line.T], axis=-1)

    def angles(a, b):
        return np.degrees(
            np.arctan2(np.linalg.norm(np.cross(a, b), axis=-1), (a * b).sum(axis=-1))
        )

    def stats(v):
        return [float(np.sort(v)[round(0.9 * (len(v) - 1))]), float(max(v))]

    raw = angles(delta[:-1], delta[1:])
    result = {
        "corners": stats(raw),
        "interval_mm": [float(min(lengths)), float(max(lengths))],
    }
    both = []
    for span in (4, 8):
        stations = grid[(grid > span) & (grid < arc[-1] - span)]
        p = sample(stations)
        v = angles(p - sample(stations - span), sample(stations + span) - p)
        result[str(span)] = stats(v)
        result[f"peak_x_{span}"] = float(abs(p[np.argmax(v), 0]))
        result[f"stations_{span}"] = np.column_stack((np.abs(p[:, 0]), v)).tolist()
        # The regular arc stations move slightly after a rebuild. Also compare
        # overlapping windows at exactly the same lateral positions on both rims.
        xs = np.arange(span, 64 - span + 0.01, 0.25)
        local = angles(*local_chords(line, lengths, xs, span))
        result[f"windows_{span}"] = {
            str(start): stats(local[(xs >= start) & (xs <= start + 8)])
            for start in range(span, 64 - span - 7, 4)
        }
        both.extend(v)
    result["pooled"] = stats(both)
    return result


def skin_hinges(v, f, region, loop_normals, creased):
    """Unmarked lower-cheek edges; separate real bends from split-normal seams."""
    sides = {"-1": [], "1": []}
    uses = defaultdict(list)
    for j in np.flatnonzero(np.isin(region, (1, 2))):
        for k in range(3):
            a, b = int(f[j, k]), int(f[j, (k + 1) % 3])
            ids = [k, (k + 1) % 3]
            if a > b:
                ids.reverse()
            uses[min(a, b), max(a, b)].append((j, ids))
    a, b, c = np.moveaxis(v[f], 1, 0)
    cross = np.cross(b - a, c - a)
    z0 = min(v[:, 2])
    for edge, pair in uses.items():
        if len(pair) != 2 or edge in creased:
            continue
        p, q = v[list(edge)]
        x, y, z = (p + q) * 0.5
        if not (20 <= abs(x) <= 60 and z - z0 < 48):
            continue
        (i, u), (j, w) = pair
        ni, nj = cross[i], cross[j]
        angle = np.degrees(np.arctan2(np.linalg.norm(np.cross(ni, nj)), ni @ nj))
        jump = np.linalg.norm(loop_normals[i, u] - loop_normals[j, w], axis=1)
        sides[str(int(np.sign(x)))].append(
            {
                "edge": edge,
                "degrees": float(angle),
                "length_mm": float(np.linalg.norm(p - q)),
                "mid_xyz_mm_above_chin": [x, y, z - z0],
                "max_normal_split": float(max(jump)),
            }
        )
    return {
        side: {
            "count": len(rows),
            "p90_deg": float(np.percentile([r["degrees"] for r in rows], 90)),
            "steepest": sorted(rows, key=lambda r: -r["degrees"])[:5],
            "longest_over_20deg": max(
                (r for r in rows if r["degrees"] > 20),
                key=lambda r: r["length_mm"],
                default=None,
            ),
        }
        for side, rows in sides.items()
    }


def reference(path, height_mm):
    points, faces, _, _, _ = primitive(path)
    points *= height_mm / np.ptp(points[:, 2])
    # Merge only exact split attributes, not nearby stations.
    xyz, inverse = np.unique(points, axis=0, return_inverse=True)
    triangles = inverse.reshape(-1)[faces]
    return {str(side): turns(rim(xyz, triangles, side)) for side in (-1, 1)}
