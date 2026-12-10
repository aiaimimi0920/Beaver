import unittest
from pathlib import Path

from source_ear_posterior import adapt_posterior_ear, lower_return_weight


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

    def test_native_source_insertion_does_not_replace_seam_validation(self):
        base = Path(__file__).resolve().parents[1] / "checkpoints/current"
        old = (base / "pipeline.py").read_text()
        pipeline, source = adapt_posterior_ear(old, (base / "ear_silhouette.py").read_text())
        self.assertEqual(pipeline.count('report["ear_posterior_return"]'), 1)
        self.assertLess(pipeline.index('report["ear_posterior_return"]'),
                        pipeline.index('report["ear_shared_seams"]'))
        self.assertLess(pipeline.index('report["ear_posterior_return"]'),
                        pipeline.index("data.normals_split_custom_set"))
        self.assertIn("def fit_ear_silhouette(data,reports):", source)
        self.assertIn("def fit_posterior_ear_return(data, reports):", source)
        with self.assertRaisesRegex(ValueError, "pipeline contract"):
            adapt_posterior_ear(pipeline, source)


if __name__ == "__main__":
    unittest.main()

