"""Profile correction remains local and does not add extra face contour bends."""
import unittest
from source_side_profile import side_profile_offset


class SideProfileTests(unittest.TestCase):
    def test_nose_lip_and_upper_face_are_outside_this_pass(self):
        for z in (-.001, .132, .15, .20, 1):
            self.assertEqual(side_profile_offset(z), 0.0)

    def test_has_one_broad_recession_and_no_height_station_steps(self):
        values = [side_profile_offset(i/10000) for i in range(1321)]
        peak = max(range(len(values)), key=values.__getitem__)
        self.assertGreater(values[peak], .017)
        self.assertLess(values[peak], .020)
        self.assertEqual(values[:peak], sorted(values[:peak]))
        self.assertEqual(values[peak:], sorted(values[peak:], reverse=True))
        self.assertLess(max(abs(b-a) for a,b in zip(values, values[1:])), .0001)
