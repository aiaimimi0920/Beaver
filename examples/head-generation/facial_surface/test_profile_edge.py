import unittest

from source_profile_edge import lower_outline_offset


class LowerOutlineTests(unittest.TestCase):
    def test_deformation_is_local_and_protects_the_chin_tip_and_front_face(self):
        untouched = ((.25, -.21, .16), (.05, -.08, .16), (.23, -.10, .045),
                     (.24, 0., .38), (.24, .15, .16), (.23, 0., .28))
        for point in untouched:
            self.assertEqual(lower_outline_offset(*point), (0., 0., 0.))
        jaw = lower_outline_offset(.25, -.06, .16)
        self.assertEqual((jaw[0], jaw[2]), (0., 0.))
        self.assertAlmostEqual(jaw[1], .010)
        self.assertLess(lower_outline_offset(.22, -.09, .106)[0], -.002)
        self.assertGreater(lower_outline_offset(.36, .06, .287)[2], .001)

    def test_ear_notch_patch_extends_the_cheek_towards_the_pinna(self):
        # Pure junction sample: no jaw, shoulder or outer lobe influence.
        outward, rear, height = lower_outline_offset(.290, .052, .285)
        self.assertAlmostEqual(outward, .0007)
        self.assertAlmostEqual(rear, .0016)
        self.assertAlmostEqual(height, -.00085)
        for point in ((.245, .052, .285), (.325, .130, .285),
                      (.290, .009, .285), (.290, .083, .285),
                      (.290, .052, .324)):
            self.assertEqual(lower_outline_offset(*point), (0., 0., 0.))

    def test_outline_field_preserves_depth_and_height_order(self):
        for width in (.15, .2, .26, .32, .40):
            for level in (.085, .109, .16, .196, .26, .286, .31):
                ds = [i / 1000 for i in range(-190, 135)]
                moved = [d * .234 + lower_outline_offset(width, d, level)[1] for d in ds]
                self.assertTrue(all(a < b for a, b in zip(moved, moved[1:])))
            for depth in (-.14, -.07, 0., .062, .100):
                zs = [i / 1000 for i in range(59, 365)]
                moved = [z * .234 + lower_outline_offset(width, depth, z)[2] for z in zs]
                self.assertTrue(all(a < b for a, b in zip(moved, moved[1:])))


if __name__ == "__main__":
    unittest.main()
