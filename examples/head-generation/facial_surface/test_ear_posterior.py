import unittest
from pathlib import Path

from source_ear_posterior import adapt_posterior_ear, ear_transition_offset, lower_return_weight


class PosteriorEarTests(unittest.TestCase):
    def test_weight_keeps_cheek_front_upper_ear_and_chin_outside_support(self):
        for point in ((0, -.028, -.007), (0, 0, -.033), (0, 0, .020),
                      (-.029, 0, -.007), (.038, 0, -.007)):
            with self.subTest(point=point):
                self.assertEqual(lower_return_weight(*point), 0.0)
        self.assertAlmostEqual(lower_return_weight(0, 0, -.007), 1.0)

    def test_depth_transport_keeps_order_across_the_lower_root(self):
        for lateral in (-.02, 0, .015, .03):
            for height in (-.023, -.008, 0, .013):
                depths = [d / 1000 for d in range(-32, 54)]
                moved = [d + .0108 * lower_return_weight(lateral, d, height)
                         for d in depths]
                self.assertTrue(all(b > a for a, b in zip(moved, moved[1:])))

    def test_lobe_correction_keeps_attachment_and_fades_toward_tip(self):
        root_lateral, root_depth, root_height = ear_transition_offset(0, 0, 0)
        lobe_lateral, lobe_depth, lobe_height = ear_transition_offset(.027, .023, -.001)
        self.assertGreater(root_depth, .010)
        self.assertLess(abs(root_height), .0001)
        self.assertLess(abs(root_lateral), .0002)
        self.assertLess(lobe_lateral, -.004)
        self.assertGreater(lobe_height, .002)
        for point in ((.070, .023, 0), (.027, .023, .035),
                      (-.034, 0, -.010), (0, -.033, 0)):
            self.assertEqual(ear_transition_offset(*point), (0., 0., 0.))

    def test_lobe_deformation_keeps_height_order(self):
        for lateral in (0., .012, .027, .045):
            for depth in (-.010, .010, .025, .045):
                heights = [h / 1000 for h in range(-36, 36)]
                moved = [h + ear_transition_offset(lateral, depth, h)[2]
                         for h in heights]
                self.assertTrue(all(b > a for a, b in zip(moved, moved[1:])))

    def test_native_source_insertion_does_not_replace_seam_validation(self):
        base = Path(__file__).resolve().parents[1] / "checkpoints/current"
        old = (base / "pipeline.py").read_text()
        pipeline, source = adapt_posterior_ear(old, (base / "ear_silhouette.py").read_text())
        self.assertEqual(pipeline.count('report["ear_posterior_return"]'), 1)
        self.assertLess(pipeline.index('report["ear_posterior_return"]'),
                        pipeline.index('report["ear_shared_seams"]'))
        self.assertLess(pipeline.index('report["ear_posterior_return"]'),
                        pipeline.index("data.normals_split_custom_set"))
        perimeter = pipeline.index('report["face_perimeter"]')
        reflow = pipeline.index('report["face_cheek_reflow"]')
        seam = pipeline.index('report["ear_shared_seams"]')
        self.assertLess(pipeline.index('report["ear_posterior_return"]'), perimeter)
        self.assertLess(perimeter, reflow)
        self.assertLess(reflow, seam)
        self.assertIn("def fit_ear_silhouette(data,reports):", source)
        self.assertIn("def fit_posterior_ear_return(data, reports, prior_normals):", source)
        with self.assertRaisesRegex(ValueError, "pipeline contract"):
            adapt_posterior_ear(pipeline, source)


if __name__ == "__main__":
    unittest.main()

