import unittest
from types import SimpleNamespace as Record

from source_center_crease import mark_underside_center, underside_ridge_lift


class ChinCreaseTests(unittest.TestCase):
    def test_local_ridge_leaves_midline_and_lateral_outline_fixed(self):
        height = .236
        r = .19 * height
        f = lambda x, depth=.1: underside_ridge_lift(x, depth, height)
        self.assertEqual(f(0), 0)
        self.assertEqual(f(r), 0)
        self.assertEqual(f(r * 2), 0)
        self.assertEqual(f(-r / 4), f(r / 4))
        self.assertAlmostEqual(f(r / 4), .0065 * height)
        self.assertAlmostEqual(f(r / 4, .03), .3 * f(r / 4))
        self.assertEqual(f(r / 4, 0), 0)

    def test_chin_crease_follows_joined_underside_path_not_rear_shell(self):
        coords = [(0, 0, .1), (0, 0, 0), (0, .2, 0), (0, .4, 0), (0, .5, .2), (.1, .2, 0)]
        pairs = [(0, 1), (1, 2), (2, 3), (3, 4), (2, 5)]
        vertices = [Record(co=Record(x=x, y=y, z=z)) for x, y, z in coords]
        edges = [Record(index=i, vertices=pair) for i, pair in enumerate(pairs)]
        polygons = [Record(edge_keys=[p]) for p in (pairs[0], pairs[1], pairs[2], pairs[3])]
        polygons[1].edge_keys.append(pairs[4])
        weights = [Record(value=v) for v in (.83, 0, 0, .17, 0)]
        tags = [Record(value=v) for v in (1, 0, 0, 4, 0)]
        mesh = Record(vertices=vertices, edges=edges, polygons=polygons, attributes={
            "crease_edge": Record(data=weights), "FacialCreaseGroup": Record(data=tags)})
        class Shell(dict):
            data = mesh
        result, depth = mark_underside_center(Shell(underside_face_count=2), 1, [(0, .83)], 1)
        self.assertEqual(result, [(1, .9), (2, .9)])
        self.assertEqual(depth, .4)
        self.assertEqual([x.value for x in tags], [1, 5, 5, 4, 0])
        self.assertEqual([x.value for x in weights], [.83, .9, .9, .17, 0])


if __name__ == "__main__":
    unittest.main()
