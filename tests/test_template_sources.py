import json
import unittest
from pathlib import Path

import cv2
import numpy as np


class TestTemplateSources(unittest.TestCase):
    def test_annotated_screenshots_are_present(self):
        templates = Path(__file__).resolve().parents[1] / "ok_templates"
        coco = json.loads((templates / "coco_annotations.json").read_text(encoding="utf-8"))
        self.assertTrue(coco["images"])
        for image in coco["images"]:
            with self.subTest(file_name=image["file_name"]):
                self.assertTrue((templates / image["file_name"]).is_file())

    def test_gathering_icons_keep_the_source_scene_and_match_the_export(self):
        root = Path(__file__).resolve().parents[1]
        source_dir = root / "ok_templates"
        export_dir = root / "assets"
        catalogs = {
            directory: json.loads((directory / "coco_annotations.json").read_text(encoding="utf-8"))
            for directory in (source_dir, export_dir)
        }
        for name in ("interact_mining", "interact_logging"):
            with self.subTest(template=name):
                patches = {}
                for directory, catalog in catalogs.items():
                    category = next(item for item in catalog["categories"] if item["name"] == name)
                    (annotation,) = [item for item in catalog["annotations"] if item["category_id"] == category["id"]]
                    image = next(item for item in catalog["images"] if item["id"] == annotation["image_id"])
                    path = directory / image["file_name"]
                    pixels = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
                    self.assertIsNotNone(pixels, str(path))
                    height, width = pixels.shape[:2]
                    self.assertEqual((width, height), (image["width"], image["height"]), str(path))
                    x, y, w, h = annotation["bbox"]
                    self.assertTrue(0 <= x < x + w <= width and 0 <= y < y + h <= height, str(path))
                    patches[directory] = pixels[y:y + h, x:x + w]
                    if directory == source_dir:
                        # 两个野外交互都在屏幕中下部。检查提示行上方的场景，防止裁片补纯色冒充源图。
                        scene = pixels[:y // 2]
                        self.assertTrue(np.any(scene != scene[0, 0]), f"{path}: 提示行上方是纯色")
                np.testing.assert_array_equal(patches[source_dir], patches[export_dir])
