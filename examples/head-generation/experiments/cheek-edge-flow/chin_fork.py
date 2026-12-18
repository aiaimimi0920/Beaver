"""Reweave two underside cells at the end of the chin's front strip."""


def install_chin_fork(shell):
    import bmesh
    from mathutils import Vector

    bm = bmesh.new()
    try:
        bm.from_mesh(shell.data)
        region = bm.faces.layers.int["NormalRegion"]
        delta = bm.verts.layers.float_vector["MouthOpenDelta"]
        (pivot,) = [
            v
            for v in bm.verts
            if len(v.link_edges) == 2
            and not v.is_boundary
            and {f[region] for f in v.link_faces} == {1, 2}
        ]
        front, base = sorted(pivot.link_faces, key=lambda f: f[region])

        def cycle(face, start):
            row = list(face.verts)
            k = row.index(start)
            return row[k:] + row[:k]

        _, near, heel, far = cycle(base, pivot)
        if cycle(front, pivot)[1::2] != [far, near]:
            raise ValueError("Unexpected chin junction winding")
        edge = bm.edges.get((near, heel))
        (next_base,) = [f for f in edge.link_faces if f != base]
        _, left, inner, end = cycle(next_base, near)
        crease = bm.edges.layers.float.get("crease_edge")
        if (
            end != heel
            or next_base[region] != 2
            or not edge.smooth
            or edge.seam
            or (crease and edge[crease])
        ):
            raise ValueError("Cannot replace a protected chin span")

        # Keep the front UV ridge; it is a boundary between opposite UV
        # orientations. Only the two bottom cells change incidence.
        layers = list(bm.loops.layers.uv.values())
        corners = {}
        for face in [base, next_base]:
            for loop in face.loops:
                row = [loop[layer].uv.copy() for layer in layers]
                if corners.setdefault(loop.vert, row) != row:
                    raise ValueError("Unexpected UV seam in chin fork")
        tag = base[region]
        material = base.material_index
        guide = [sorted(v.index for v in f.verts) for f in (front, base, next_base)]
        for f in sorted([base, next_base], key=lambda f: f.index):
            bm.faces.remove(f)
        bm.edges.remove(edge)
        # One interior trivalent junction. Neither side shares two edges
        # with its neighbour. No new station is placed on the silhouette.
        links = [near, far, inner]
        pivot.co = sum((v.co for v in links), Vector()) / 3
        pivot[delta] = sum((v[delta] for v in links), Vector()) / 3
        cells = []
        for verts in [(pivot, inner, heel, far), (pivot, near, left, inner)]:
            f = bm.faces.new(verts)
            f[region] = tag
            f.smooth = True
            f.material_index = material
            for loop in f.loops:
                for layer, value in zip(layers, corners[loop.vert], strict=True):
                    loop[layer].uv = value
            cells.append(f)
        cells.insert(1, front)
        bm.normal_update()
        for f in cells:
            for loop in f.loops:
                a = loop.vert.co
                b = loop.link_loop_next.vert.co
                c = loop.link_loop_prev.vert.co
                if (b - a).cross(c - a).dot(f.normal) <= 0:
                    raise ValueError("Non-convex chin fork")
        plan = {
            "pivot": pivot.index,
            "guide": guide,
            "cells": [[v.index for v in cycle(f, pivot)] for f in cells],
        }
        bm.to_mesh(shell.data)
        shell.data.update()
        return plan
    finally:
        bm.free()
