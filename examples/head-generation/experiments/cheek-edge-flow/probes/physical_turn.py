"""Equal-length chord comparisons on actual piecewise-linear edge paths."""

import numpy as np


def arc_turns(points, lines, spans=(2, 4, 6, 8), count=257, *, knots=False):
    """Peak 3D turn between two adjacent windows measured in millimetres."""
    result = []
    for row in points[lines]:
        length = np.linalg.norm(np.diff(row, axis=0), axis=1)
        arc = np.r_[0, np.cumsum(length)]
        if length.min() <= 0 or arc[-1] < 2 * max(spans):
            raise ValueError("Degenerate or incomplete comparison line")
        turns = []
        for span in spans:
            centers = np.linspace(span, arc[-1] - span, count)
            if knots:
                # The leading, central and trailing sample can each cross
                # a corner between uniform samples. Include every such event.
                events = arc[:, None] + [-span, 0, span]
                valid = (events >= span) & (events <= arc[-1] - span)
                centers = np.unique(np.r_[centers, events[valid]])
            samples = centers[:, None] + [-span, 0, span]
            pts = np.stack([np.interp(samples, arc, x) for x in row.T], axis=-1)
            a, b = np.moveaxis(np.diff(pts, axis=1), 1, 0)
            sine = np.linalg.norm(np.cross(a, b), axis=1)
            turns.append(np.degrees(np.arctan2(sine, (a * b).sum(1))).max())
        result.append(turns)
    return np.array(result)


def follow(paths, lines, before, after):
    """Extend in either direction only through unambiguous opposite-edge pairs."""
    links = {}
    for i, j, k in paths:
        for a, b in ((i, k), (k, i)):
            if links.setdefault((a, j), b) != b:
                raise ValueError("Ambiguous station")
    out = []
    for line in lines:
        chain = list(line)
        if not all(links.get((a, b)) == c for a, b, c in zip(line, line[1:], line[2:])):
            raise ValueError("Not a continuous four-way line")
        for count in (before, after):
            chain.reverse()
            for _ in range(count):
                chain.append(links[tuple(chain[-2:])])
        assert len(set(chain)) == len(chain)
        out.append(chain)
    return np.array(out)
