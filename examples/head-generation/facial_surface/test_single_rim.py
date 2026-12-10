import ast
from pathlib import Path
import unittest

from source_single_rim import adapt_single_rim, configure_single_rim


class SingleRimTests(unittest.TestCase):
    def test_removes_only_posterior_return_allowance(self):
        c = dict(ear_post_return_width_m=.007, ear_post_lower_return_width_m=.007,
                 ear_post_return_depth_m=.002, rear_return_enabled=True,
                 ear_under_lateral_width_m=.003)
        configure_single_rim(c)
        self.assertEqual(list(c.values()), [0.0, 0.0, 0.0, False, .003])

    def test_no_return_bands_but_adjacent_skin_and_ear_validation_remain(self):
        p = Path(__file__).resolve().parents[1] / "checkpoints/current/pipeline.py"
        source = adapt_single_rim(p.read_text())
        self.assertNotIn("add_final_return", source)
        self.assertIn("verify_ear_seams(data, report", source)
        self.assertIn("refine_local_skin(members", source)
        tree = ast.parse(source)
        assignment = next(n for n in ast.walk(tree) if isinstance(n, ast.Assign)
                          and ast.unparse(n.targets[0]) == "report['ear_post_return']")
        r = ast.literal_eval(assignment.value)
        self.assertTrue(r["open_back"])
        self.assertEqual((r["return_rows"], r["added_faces"]), (0, 0))


if __name__ == "__main__":
    unittest.main()
