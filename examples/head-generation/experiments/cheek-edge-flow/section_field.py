"""Join the subdivided field to the fitted chin return in local edge frames."""


def _field_system(p, edges, directions):
    """Signed hinge angles and their derivative in each station's normal direction."""
    import numpy as np

    def dot(u, v):
        return np.sum(u * v, axis=-1)

    a, b, c, d = np.moveaxis(p[edges], 1, 0)
    tangent = b - a
    length = np.linalg.norm(tangent, axis=1)
    tangent /= length[:, None]
    u, v = c - a, d - a
    left, right = np.cross(tangent, u), np.cross(v, tangent)
    lh, rh = np.linalg.norm(left, axis=1), np.linalg.norm(right, axis=1)
    if min(lh.min(), rh.min()) < 1e-8:
        raise ValueError("Flat support triangle")
    left /= lh[:, None]
    right /= rh[:, None]
    angle = np.arctan2(dot(tangent, np.cross(right, left)), dot(left, right))
    # Opposite corners rotate around the edge with inverse altitude.
    # Barycentric projection accounts for motion of the edge itself.
    dc, dd = left / lh[:, None], right / rh[:, None]
    db = (
        -(dc * dot(u, tangent)[:, None] + dd * dot(v, tangent)[:, None])
        / length[:, None]
    )
    da = -dc - dd - db
    gradient = dot(np.stack([da, db, dc, dd], axis=1), directions[edges])
    matrix = np.zeros((len(edges), len(p)))
    matrix[np.arange(len(edges))[:, None], edges] = gradient
    return angle, matrix


def fit_field(bm, mask, region, delta, side):
    import numpy as np

    domain = {f for f in bm.faces if f[mask] and side * f.verts[0].co.x > 0}
    vertices = {v for f in domain for v in f.verts}
    crease = bm.edges.layers.float.get("crease_edge")

    def protected(e):
        return not e.is_manifold or not e.smooth or e.seam or (crease and e[crease] > 0)

    free = sorted(
        (
            v
            for v in vertices
            if set(v.link_faces) <= domain
            and not any(protected(e) for e in v.link_edges)
        ),
        key=lambda v: v.index,
    )
    faces = {f for v in free for f in v.link_faces}
    if not free or any(f[region] not in (1, 2) for f in faces):
        raise ValueError("Invalid skin field")
    hinges = {e for f in faces for e in f.edges if not protected(e)}
    outer = {v for e in hinges for f in e.link_faces for v in f.verts}
    ordered = free + sorted(outer - set(free), key=lambda v: v.index)
    index = {v: i for i, v in enumerate(ordered)}
    rows = []
    for edge in hinges:
        a, b = edge.verts
        c, d = [next(v for v in f.verts if v != a and v != b) for f in edge.link_faces]
        rows.append([index[v] for v in (a, b, c, d)])
    edges = np.array(rows)
    bm.normal_update()
    n = len(free)
    p = np.array([tuple(v.co) for v in ordered]) * 1000
    motion = np.array([tuple(v[delta]) for v in ordered]) * 1000
    normals = np.array([tuple(v.normal) for v in ordered])
    # Work in mm. Keep a weak positional tether to the fitted multi-view
    # surface. A degree of freedom is shared by neutral and open mouth.
    shift = np.zeros(len(p))

    def system(x):
        pos = p + normals * x[:, None]
        return [_field_system(q, edges, normals) for q in (pos, pos + motion)]

    def objective(x):
        return sum(np.sum(a * a) for a, j in system(x)) + 0.01 * (x @ x)

    start = objective(shift)
    for _ in range(8):
        terms = system(shift)
        A = np.vstack([j[:, :n] for a, j in terms] + [0.1 * np.eye(n)])
        r = np.concatenate([a for a, j in terms] + [0.1 * shift[:n]])
        step = np.linalg.solve(A.T @ A, -A.T @ r)
        if np.max(abs(step)) < 1e-4:
            break
        trial = shift.copy()
        trial[:n] += step
        if not objective(trial) < r @ r:
            break
        shift = trial
    for i, v in enumerate(free):
        v.co = (p[i] + normals[i] * shift[i]) / 1000
    joins = [v.index for v in free if {f[region] for f in v.link_faces} == {1, 2}]
    return {
        "stations": n,
        "hinges": len(edges),
        "mm": float(max(abs(shift))),
        "cost": [float(start), float(objective(shift))],
        "joins": joins,
    }
