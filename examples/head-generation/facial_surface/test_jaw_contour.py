import math
import unittest
from dataclasses import dataclass
from pathlib import Path

from source_jaw_contour import adapt_jaw_contour, contour_targets


@dataclass
class Point:
    x: float
    y: float
    z: float

    def copy(self):
        return Point(self.x, self.y, self.z)

    def lerp(self, other, t):
        a = (self.x, self.y, self.z)
        b = (other.x, other.y, other.z)
        return Point(*(p + (q - p) * t for p, q in zip(a, b)))


class JawContourTests(unittest.TestCase):
    def test_endpoints_fixed_and_generated_arc_kills_backward_spike(self):
        p = [Point(0, 0, 0), Point(.2, .45, .05), Point(.4, .2, .5),
             Point(.6, .75, .36), Point(.8, .75, .72), Point(1, 1, 1)]
        out = contour_targets(p)
        self.assertEqual((out[0], out[-1]), (p[0], p[-1]))
        self.assertTrue(all(b.y > a.y and b.z > a.z for a, b in zip(out, out[1:])))
        slopes = [math.atan2(b.z-a.z, b.x-a.x) for a,b in zip(out,out[1:])]
        self.assertEqual(slopes, sorted(slopes))

    def test_left_and_right_cages_use_mirrored_coordinates(self):
        points = [Point(0, 0, 0), Point(.2, .4, .2), Point(.6, .6, .5), Point(1, 1, 1)]
        left = contour_targets([Point(-v.x, v.y, v.z) for v in points])
        right = contour_targets(points)
        self.assertEqual(left, [Point(-v.x, v.y, v.z) for v in right])

    def test_source_has_one_post_fairing_before_ear_validation(self):
        p = Path(__file__).resolve().parents[1] / "checkpoints/current/pipeline.py"
        source = adapt_jaw_contour(p.read_text())
        self.assertEqual(source.count('report["jaw_rim_curve"]'), 1)
        self.assertLess(source.index('report["jaw_rim_curve"]'), source.index('report["ear_shared_seams"]'))
        fair = source.index('report["jaw_rim_curve"]')
        atlas = source.index('uv = faceuv(v.x, v.z + 0.021)', fair)
        normals = source.index("data.normals_split_custom_set", fair)
        self.assertLess(fair, atlas)
        self.assertLess(atlas, normals)
        compile(source, str(p), "exec")

    def test_profile_selection_does_not_change_default_mouth_or_normal_guards(self):
        p = Path(__file__).resolve().parents[1] / "checkpoints/current/pipeline.py"
        on = adapt_jaw_contour(p.read_text(), sections_enabled=True)
        off = adapt_jaw_contour(p.read_text(), sections_enabled=False)
        self.assertEqual(on.replace('report["ear_root_fit"], True)', 'report["ear_root_fit"], False)'), off)



if __name__ == "__main__":
    unittest.main()
