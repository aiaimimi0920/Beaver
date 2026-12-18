"""Trace four contiguous charts from the generated crest, never from export indices."""


def ribbon_charts(points, faces, tags, crown, creases, network, *, lower=None):
    from collections import defaultdict
    from itertools import pairwise
    from types import SimpleNamespace

    import numpy as np

    cells = crown["cells"]
    paths, _ = network(cells)
    follow = {(a, b): d for x, b, y in paths for a, d in ((x, y), (y, x))}
    links, neighbors = defaultdict(set), defaultdict(set)
    edge, fold, crest = (defaultdict(set) for _ in range(3))
    for k in np.flatnonzero(np.isin(tags, [1, 2])):
        a, b, d = map(int, faces[k])
        for i, j in ((a, b), (b, d), (d, a)):
            links[i, j].add(k)
    for cell in cells:
        for i, j in pairwise(cell + cell[:1]):
            neighbors[i].add(j)
            neighbors[j].add(i)
    for i, j in links:
        if len(links[i, j]) != 1:
            raise ValueError("Non-manifold face skin")
        if (j, i) not in links:
            edge[i].add(j)
            edge[j].add(i)
        elif tags[next(iter(links[i, j]))] != tags[next(iter(links[j, i]))]:
            fold[i].add(j)
            fold[j].add(i)
    for i, j in creases:
        crest[i].add(j)
        crest[j].add(i)

    def walk(row, n, graph=None):
        out = list(row)
        while len(out) < n:
            if graph is None:
                nxt = follow[tuple(out[-2:])]
            else:
                (nxt,) = graph[out[-1]] - set(out)
            out.append(nxt)
        if len(set(out)) != n:
            raise ValueError("Looped face rail")
        return out

    used, dropped = set(), set()
    plans = []

    def disk(name, rim, start, **fields):
        # Trace oriented triangles, including small ears with three boundary nodes.
        perimeter = list(pairwise(rim + rim[:1]))
        boundary = {frozenset(pair) for pair in perimeter}
        if len(set(rim)) != len(rim) or len(boundary) != len(rim):
            raise ValueError(f"{name}: split rail")
        allowed = {1, 2} if name in ("mandible", "mentum") else {1}
        for sign in (1, -1):
            order = [(a, b) if sign > 0 else (b, a) for a, b in perimeter]
            if any(not links.get(pair) for pair in order):
                continue
            todo = [next(iter(links[order[0]]))]
            slots = set()
            while todo:
                k = todo.pop()
                if k in slots:
                    continue
                if k in used or tags[k] not in allowed or len(slots) > 540:
                    break
                slots.add(k)
                a, b, d = map(int, faces[k])
                for i, j in ((a, b), (b, d), (d, a)):
                    if frozenset((i, j)) not in boundary:
                        todo.extend(links.get((j, i), ()))
            else:
                if all(links[pair] <= slots for pair in order):
                    break
        else:
            raise ValueError(f"{name}: missing oriented chart")
        original = np.array(sorted(slots))
        inside = np.setdiff1d(faces[original], rim)
        if len(inside) != start or len(slots) != 2 * len(inside) + len(rim) - 2:
            raise ValueError(f"{name}: changed source disk {len(inside)}")
        removed = []
        for k, quad in enumerate(cells):
            touching = [
                i
                for a, b in pairwise(quad + quad[:1])
                for i in links.get((a, b), set()) | links.get((b, a), set())
                if i in slots and set(faces[i]) <= set(quad)
            ]
            if touching:
                if len(touching) != 4 or len(set(touching)) != 2 or k in dropped:
                    raise ValueError(f"{name}: cut across a source cell")
                removed.append(k)
        if name == "mentum" and len(slots) != 2 * len(removed) + 1:
            raise ValueError("Expected one unpaired triangle at the open jaw edge")
        dropped.update(removed)
        used.update(slots)
        plans.append(
            SimpleNamespace(
                name=name,
                side=side,
                rim=rim,
                sign=sign,
                slots=original,
                body=inside,
                **fields,
            )
        )

    for panel in crown["panels"]:
        side, rim = panel["side"], panel["rim"]
        if lower is not None:
            lower(points, crown, side, neighbors, edge, fold, walk, disk)
            continue
        front = walk(rim[32:30:-1], 35, crest)[::-1]
        if front[-11:] != rim[22:33] or len(crest[front[0]]) != 3:
            raise ValueError("Missing temple to jaw crest")
        low = front[0]
        (heel,) = [
            i
            for i in crest[low]
            if i != front[1]
            and edge.get(i) is None
            and points[i, 1] > points[low, 1] + 3
        ]
        foot = walk([low, heel], 7, crest)
        (anchor,) = crest[low] - {heel, front[1]}
        descent = walk([low, anchor], 3, crest)
        (ear,) = [i for i in edge[foot[-1]] if points[i, 2] > points[foot[-1], 2]]
        back = walk([foot[-1], ear], 37, edge)
        if back[-1] != front[-1]:
            raise ValueError("Temple and crown have different endpoints")
        disk(
            "forehead",
            rim,
            129,
            bottom=rim[:23],
            outer=rim[22:33],
            top=rim[54:31:-1],
            center=[rim[0], *rim[:53:-1]],
        )
        disk(
            "flank",
            foot + back[1:] + front[-2:0:-1],
            138,
            foot=foot,
            front=front,
            back=back,
        )

        (weave,) = [w for w in crown["malar_weave"]["panels"] if w["side"] == side]
        turn = weave["rim"]
        rail = front[15:9:-1]
        if turn[5] != rail[-1]:
            raise ValueError("Lost malar landing")
        # Follow the outer orbital column back to the first regular station.
        (toward,) = [
            i
            for i in neighbors[turn[0]]
            if (turn[0], i) in follow
            and points[i, 1] > points[turn[0], 1]
            and points[i, 2] > points[turn[0], 2]
        ]
        orbit = walk([turn[0], toward], 6)[::-1]
        disk(
            "orbit",
            rail + turn[4:2:-1] + orbit[::-1],
            10,
            rail=rail,
            orbit=orbit,
            landing=turn[4:2:-1],
        )

        top = walk(foot[::-1], 13)
        (to_chin,) = [
            i
            for i in neighbors[top[-1]]
            if (top[-1], i) in follow and points[i, 2] < points[top[-1], 2] - 3
        ]
        chin = walk([top[-1], to_chin], 6)
        (base,) = (
            neighbors[chin[-1]]
            & fold.keys()
            & {i for i in neighbors[chin[-1]] if (chin[-1], i) in follow}
        )
        sole = walk([chin[-1], base], 6)
        rear = walk([foot[-1], next(iter(edge[foot[-1]] - {ear}))], 6, edge)
        seam = walk([foot[-1]], 9, fold)
        if sole[-1] != rear[-1] or seam[-1] != base:
            raise ValueError("Broken sole boundary")
        disk(
            "mandible",
            top + chin[1:] + sole[1:] + rear[-2:0:-1],
            44,
            top=top,
            chin=chin,
            sole=sole,
            rear=rear,
            seam=seam,
            descent=descent,
        )
    return plans, np.delete(np.asarray(cells), sorted(dropped), axis=0)
