import unittest

from source_lobe_fullness import lower_lobe_fullness


class LobeFullnessTests(unittest.TestCase):
    def test_carries_bottom_below_seam_without_moving_seam(self):
        self.assertEqual(lower_lobe_fullness(.010, .008, 0.), (.007, 0., -.003))
        for local in ((0., .008, 0.), (.035, .008, 0.), (.010, -.002, 0.),
                      (.010, .030, 0.), (.010, .008, -.010), (.010, .008, .025)):
            self.assertEqual(lower_lobe_fullness(*local), (0., 0., 0.))

    def test_shoulder_and_tip_taper(self):
        peak = lower_lobe_fullness(.010, .008, 0.)[0]
        for local in ((.002, .008, 0.), (.020, .008, 0.), (.010, .021, 0.),
                      (.010, .008, .013), (.010, .008, -.006)):
            self.assertLess(0., lower_lobe_fullness(*local)[0])
            self.assertLess(lower_lobe_fullness(*local)[0], peak)


if __name__ == "__main__":
    unittest.main()
