"""Visibility, occlusion ordering and identical-camera guarantees without assets."""

import unittest
from xml.etree import ElementTree

import numpy as np
from check_contour_views import distances, hidden, reveal_width
from contour_sheet import PANE, SIDES, VIEWS, render


class ContourScreens(unittest.TestCase):
    def test_hide_preserves_the_middle_and_both_ear_regions_are_required(self):
        full = np.zeros((984, PANE, 3), np.uint8)
        skin = full.copy()
        full[560:700, 130:200] = 150
        with self.assertRaisesRegex(ValueError, "missed"):
            hidden(full, skin)
        full[560:700, -200:-130] = 180
        self.assertEqual(hidden(full, skin), 19600)
        full[620, 416] = 170
        with self.assertRaisesRegex(ValueError, "changed"):
            hidden(full, skin)

    def test_reveal_is_signed_and_a_missing_or_clipped_row_cannot_pass(self):
        bare = np.zeros((732, PANE, 3), np.uint8)
        bare[:, 400:] = [73, 86, 102]
        face = bare.copy()
        face[679:, 432:485] = 180
        np.testing.assert_array_equal(reveal_width(face, bare), 32)
        face[679:, 384:432] = 180
        np.testing.assert_array_equal(reveal_width(face, bare), -16)
        face[705] = bare[705]
        with self.assertRaisesRegex(ValueError, "Missing lobe"):
            reveal_width(face, bare)
        face[705] = 200
        bare[705] = 0
        with self.assertRaisesRegex(ValueError, "clipped"):
            reveal_width(face, bare)

    def test_a_good_mean_cannot_hide_a_single_large_bulge(self):
        ref = np.arange(53)
        good = ref.copy()
        good[-1] += 1
        self.assertEqual(distances(good, ref + 3, ref)["new"]["peak_px"], 1)
        good[-1] += 4
        with self.assertRaisesRegex(ValueError, "peak"):
            distances(good, ref + 3, ref)

    def test_all_three_columns_use_the_same_viewport_and_the_correct_source(self):
        text = render()
        root = ElementTree.fromstring(text.split("\n", 1)[1])
        self.assertEqual(
            [x.get("id") for x in root.findall(".//input[@checked]")], ["right", "pair"]
        )
        for side in SIDES:
            for key in VIEWS:
                panel = root.find(f".//section[@class='{side} {key}']")
                self.assertIn(f"#{side}:checked~#{key}:checked~.{side}.{key}", text)
                self.assertEqual(len(panel.findall("figure")), 3)
                for col, fig in enumerate(panel.findall("figure")):
                    links = fig.findall("a")
                    self.assertEqual(len(links), 2 if key == "pair" else 1)
                    if key == "pair":
                        expected = [
                            "contour_silver_skin" if col == 2 else "contour_front_skin",
                            f"reveal_{side}" + ("_silver" if col == 2 else "") + "_tri",
                        ]
                        self.assertEqual(
                            [a.get("href") for a in links],
                            [f"审核示例/{k}.png" for k in expected],
                        )
                    boxes = []
                    for link in links:
                        self.assertEqual(
                            link.find(".//{*}image").get("href"), link.get("href")
                        )
                        x, y, w, h = map(
                            int, link.find("{*}svg").get("viewBox").split()
                        )
                        x -= PANE * bool(col)
                        self.assertTrue(17 <= x <= 950 - w and 149 <= y <= 984 - h)
                        boxes.append((x, y, w, h))
                    if not col:
                        first = boxes
                    else:
                        self.assertEqual(boxes, first)


if __name__ == "__main__":
    unittest.main()
