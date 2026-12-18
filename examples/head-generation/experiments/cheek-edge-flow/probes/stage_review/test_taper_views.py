"""Exercise the fixed-view detector independently of any character assets."""

import unittest
from xml.etree import ElementTree

import numpy as np
from check_taper_views import compare_profiles, profile
from taper_sheet import PANE, SIDES, VIEWS, render, sources, window


class TaperScreens(unittest.TestCase):
    def test_detect_the_bulge_and_a_displaced_corner(self):
        def panel(outset):
            y = np.arange(810)
            edge = 160 + y * 0.3 - outset
            bg = np.arange(PANE) < edge[:, None]
            rgb = np.where(bg[..., None], [53, 66, 83], [165, 181, 190]).astype("uint8")
            # A band of unlit clay looks dark, but is still inside the profile.
            rgb[~bg & (np.arange(PANE) < edge[:, None] + 9)] = [66, 81, 100]
            return rgb

        target, old, new = panel(0), panel(7), panel(2)
        self.assertEqual(profile(target)[0], 253)
        result = compare_profiles(new, old, target)
        self.assertAlmostEqual(result["new"]["mean_px"], 2)
        self.assertAlmostEqual(result["old"]["mean_px"], 7)
        with self.assertRaisesRegex(ValueError, "did not improve"):
            compare_profiles(old, new, target)
        # A narrow notch improves both peak and mean error over the old
        # constant bias but creates a sharp turn at a new position.
        dent = np.zeros(810)
        dent[481] = 6
        with self.assertRaisesRegex(ValueError, "sharp shoulder"):
            compare_profiles(panel(dent), old, target)
        with self.assertRaisesRegex(ValueError, "clipped"):
            profile(np.zeros_like(target))

    def test_default_rows_are_same_right_ear_camera_in_all_three_columns(self):
        page = render()
        doc = ElementTree.fromstring(page.split("\n", 1)[1])
        self.assertEqual(
            [x.get("id") for x in doc.findall(".//input[@checked]")], ["right", "pair"]
        )
        for side in SIDES:
            for key in ["pair", *VIEWS]:
                panel = doc.find(f".//section[@class='{side} {key}']")
                self.assertIn(f"#{side}:checked~#{key}:checked~.{side}.{key}", page)
                self.assertEqual(len(panel.findall("figure")), 3)
                for col, fig in enumerate(panel.findall("figure")):
                    views = ("taper_clay", "taper") if key == "pair" else (key,)
                    for camera, link in zip(views, fig.findall("a"), strict=True):
                        x, y, w, h = window(side, camera)
                        first, second = sources(side, camera)
                        path = "审核示例/" + (second if col == 2 else first) + ".png"
                        self.assertEqual(link.get("href"), path)
                        self.assertEqual(link.find(".//{*}image").get("href"), path)
                        expected = [x + PANE * bool(col), y, w, h]
                        box = link.find("{*}svg").get("viewBox").split()
                        self.assertEqual(list(map(int, box)), expected)
                        self.assertTrue(17 <= x <= 950 - w and 149 <= y <= 984 - h)


if __name__ == "__main__":
    unittest.main()
