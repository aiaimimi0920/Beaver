import unittest

from source_pinna_fold import lower_pinna_weight


class PinnaFoldTests(unittest.TestCase):
    def test_full_weight_is_in_the_lower_pinna_basin(self):
        self.assertEqual(lower_pinna_weight(.005, .008, .001), 1.)
        self.assertLess(lower_pinna_weight(.005, .008, .015), .5)
        self.assertGreater(lower_pinna_weight(.005, .008, .015), 0.)

    def test_height_width_and_depth_bound_the_fairing(self):
        checks = ((.005, .008, -.009), (.005, .008, .023),
                  (-.003, .008, .001), (.024, .008, .001),
                  (.005, -.003, .001), (.005, .023, .001))
        for point in checks:
            self.assertEqual(lower_pinna_weight(*point), 0.)


if __name__ == "__main__":
    unittest.main()
