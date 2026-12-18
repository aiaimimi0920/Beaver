"""Fit the assembled upper skin to the frozen crown before UV2 and shading."""


def fit_crown(mesh):
    from math import hypot

    # Metres in the recovered assembly frame. The width-dependent profile
    # follows the neck axis instead of projecting individual vertices to locks.
    # Keep the entire moving brow support (up to 1.65821 m) out of
    # the fit. Its blink weight depends on the basis position.
    start, end = 1.661, 1.737
    axis = 0.010
    changed = 0
    regions = mesh.attributes["NormalRegion"].data
    skin = {i for f in mesh.polygons if regions[f.index].value == 1 for i in f.vertices}
    for i in sorted(skin):
        v = mesh.vertices[i]
        x, y, z = v.co
        if z <= start:
            continue
        r = hypot(x, y - axis)
        t = min(1.0, (z - start) / (end - start))
        inset = (0.013 - 0.006 * (x / r) ** 4) * t * t * (3 - 2 * t)
        scale = 1 - inset / r
        v.co = x * scale, axis + (y - axis) * scale, z
        changed += 1
    mesh.update()
    if not changed:
        raise ValueError("No upper crown in assembly coordinates")
    return {"stations": changed, "start": start, "end": end}
