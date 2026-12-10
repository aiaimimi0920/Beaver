"""Refine the front chin crown independently of the approved rear rim."""


def front_chin_lift(x, y, z, center, height):
    from math import exp

    def ease(t):
        t = min(1.0, max(0.0, t))
        return t * t * (3.0 - 2.0 * t)

    # Symmetric convex dome: center stays at its current height, rounded
    # shoulders rise, and the lift dies out upward and toward the open back.
    x_support = 1.0 - exp(-((x / (0.081 * height)) ** 2))
    z_support = 1.0 - ease((z - center.z) / (0.104 * height))
    y_support = 1.0 - ease((y - center.y) / (0.200 * height))
    return height * 0.044 * x_support * z_support * y_support


def shape_front_chin(coords, skin_ids, rim_ids, height):
    center = min((coords[i] for i in skin_ids if abs(coords[i].x) < 1e-7),
                 key=lambda p: p.z)
    result = {}
    for i in skin_ids - rim_ids:
        p = coords[i]
        amount = front_chin_lift(p.x, p.y, p.z, center, height)
        if amount > 1e-7:
            q = p.copy()
            q.z += amount
            result[i] = q
    return result
