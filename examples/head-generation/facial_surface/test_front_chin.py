import unittest
from dataclasses import dataclass

from source_front_chin import front_chin_lift, shape_front_chin
from source_lower_topology import lower_front_band


@dataclass
class Point:
    x: float
    y: float
    z: float

    def copy(self):
        return Point(self.x, self.y, self.z)


class RoundedChinTests(unittest.TestCase):
    def test_rounding_keeps_center_upper_face_and_back_fixed(self):
        center = Point(0, -.33, 0)
        self.assertEqual(front_chin_lift(0, -.33, 0, center, 1), 0)
        self.assertEqual(front_chin_lift(.10, -.33, .104, center, 1), 0)
        self.assertEqual(front_chin_lift(.10, -.129, 0, center, 1), 0)
        a = front_chin_lift(.05, -.33, .01, center, 1)
        self.assertGreater(a, 0)
        self.assertEqual(a, front_chin_lift(-.05, -.33, .01, center, 1))

    def test_controlled_vertices_preserve_the_open_edge_and_x_y(self):
        coords = [Point(0, -.33, 0), Point(.05, -.31, .01), Point(.04, -.30, .015)]
        changed = shape_front_chin(coords, {0, 1, 2}, {2}, 1)
        self.assertEqual(set(changed), {1})
        self.assertEqual((changed[1].x, changed[1].y), (.05, -.31))
        self.assertGreater(changed[1].z, coords[1].z)

    def test_fine_bridge_splits_the_fan_at_both_ends(self):
        self.assertEqual(lower_front_band(0, 13, True)[:3],
                         [(0, 3, 15, 14), (0, 14, 13), (3, 16, 15)])


if __name__ == "__main__":
    unittest.main()
