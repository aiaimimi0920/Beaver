"""Separate ink on a real cheek/lobe occlusion from an internal chart seam."""

import numpy as np
from cheek_projection import near_sheet, outline, rear_view
from pinna_audit import ear_attachment, ear_mask
from quad_projection import camera


def regions(data, side):
    ear = data.faces[ear_mask(data.tags, side)]
    cheek = data.faces[
        (data.tags == 1) & (data.points[data.faces, 0] * side > 28).all(1)
    ]
    return ear, cheek


def depth_at(screen, faces, xy):
    # Bound the Cartesian product even for a rejected all-dark frame.
    return np.concatenate(
        [
            near_sheet(screen, faces, batch[:, 1], batch[:, 0]).diagonal()
            for batch in np.array_split(xy, (len(xy) + 63) // 64)
        ]
    )


def crossing(screen, ear, cheek, pixels, direction):
    """Bracket each dark sample by ear in front and bare skin behind.

    X and Y are pixel centers, depth in mm, toward the eye positive. Use
    opposite sides of the actual raster footprint, not an ear bounding box.
    """
    inward = pixels - direction
    outward = pixels + direction

    entry = depth_at(screen, ear, inward)
    exit_ear = depth_at(screen, ear, outward)
    skin = depth_at(screen, cheek, pixels)
    exit_skin = depth_at(screen, cheek, outward)
    separation = entry - skin
    if not (
        np.isfinite(separation).all()
        and (separation > 0.5).all()
        and np.isneginf(exit_ear).all()
        and np.isfinite(exit_skin).all()
    ):
        raise ValueError("Ink outside the physical ear-over-cheek crossing")
    return float(separation.min())


def profile_ink(screen, ear, cheek, samples):
    """A fixed one-pixel exterior contour is not a line on the ear surface."""
    pixels = samples[0]
    if not all(np.array_equal(p, pixels) for p in samples):
        raise ValueError("Moving inner ink in the static-camera light sweep")
    if len(np.unique(pixels[:, 0])) != len(pixels):
        raise ValueError("Thick or duplicated lobe line")
    if not len(pixels):
        return {"count": 0}
    lower = outline(screen[:, [1, 0]], ear, pixels[:, 0])
    offset = pixels[:, 1] - lower
    # The ink must be outside the triangles, within one line width plus
    # subpixel coverage, with an actual, nearer ear over the same skin.
    if not ((offset > 0) & (offset < 1.125)).all():
        raise ValueError("Ink on or away from the exported bottom silhouette")
    delta = np.array([0, 1.25])
    gap = crossing(screen, ear, cheek, pixels, delta)
    inside = pixels - delta
    behind = depth_at(screen, cheek, inside)
    front = depth_at(screen, ear, inside)
    if not (np.isfinite(behind).all() and (front > behind + 0.5).all()):
        raise ValueError("No cheek hidden under the inked lobe")
    return {
        "count": len(pixels),
        "min_step_mm": gap,
        "min_hidden_depth_mm": float((front - behind).min()),
        "exterior_offset_px": [float(offset.min()), float(offset.max())],
    }


def sweep_ink(data, yaw, samples):
    side = -1 if yaw > 0 else 1
    _, heel = ear_attachment(data.faces, data.tags, side)
    if not len(heel):
        return {"count": 0}
    screen = camera(data.points, (yaw, 0, 1.08, 0, 0), 720)
    screen[:, 2] *= np.ptp(data.points[:, 2]) * 1.08 / 720
    return profile_ink(screen, *regions(data, side), samples)


def rear_ink(data, side, yaw, pixels):
    """The reviewer's mirrored 933×835 BACK pane, at 4x MSAA."""
    if not len(pixels):
        return {"count": 0}
    p = data.points
    height = np.ptp(p[:, 2])
    origin = [0, p[:, 1].min() + 0.30 * height, (p[:, 2].min() + p[:, 2].max()) / 2]
    local = (p - origin) / height - [side * 0.375, 0.238, -0.099]
    scale = 835 * 3.26 / 1.12
    screen = rear_view(local, side, yaw, -5) * [scale, -scale, height] + [
        466.5,
        566.5,
        0,
    ]
    ear, skin = regions(data, side)
    # Diagonal stroke, partly covered pixels on either side of the edge.
    # Check every pixel, including the end where the line meets the outline.
    gap = crossing(screen, ear, skin, pixels, np.array([1.25, 1.25]))
    return {"count": len(pixels), "min_step_mm": gap}
