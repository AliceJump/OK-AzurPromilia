import json
import unittest
from pathlib import Path

import cv2
import numpy as np
from ok.feature.FeatureSet import FeatureSet, crop_filename
from PIL import Image

from src.config import config
from src.data.feature_list import FeatureList

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT / "ok_templates"
SOURCE_COCO = SOURCE_DIR / "coco_annotations.json"


class TestTemplateSources(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.coco = json.loads(SOURCE_COCO.read_text(encoding="utf-8"))

    def test_source_images_are_full_size_game_frames(self):
        min_width, min_height = config["supported_resolution"]["min_size"]
        sizes = {}
        for path in SOURCE_DIR.iterdir():
            if path == SOURCE_COCO:
                continue
            with self.subTest(file=path.name):
                self.assertEqual(path.suffix, ".png")
                with Image.open(path) as image:
                    self.assertEqual(image.format, "PNG")
                    self.assertNotIn("ok_compressed", image.info, "源目录混入了框架导出图")
                    self.assertGreaterEqual(image.width, min_width)
                    self.assertGreaterEqual(image.height, min_height)
                    sizes[path.name] = image.size
                    image.verify()

        self.assertTrue(self.coco["images"])
        for record in self.coco["images"]:
            with self.subTest(file=record["file_name"]):
                self.assertEqual(sizes.get(record["file_name"]), (record["width"], record["height"]))

    def test_split_templates_match_all_source_annotations(self):
        images = {image["id"]: image for image in self.coco["images"]}
        names = {category["id"]: category["name"] for category in self.coco["categories"]}
        annotations = self.coco["annotations"]
        self.assertCountEqual(names.values(), [entry.value for entry in FeatureList])
        # 插件反查原图时，每个模板名必须能唯一定位到一条源标注。
        self.assertCountEqual([names[a["category_id"]] for a in annotations], names.values())

        matching = config["template_matching"]
        export_dir = ROOT / matching["template_folder"]
        self.assertEqual(export_dir, ROOT / "assets" / "templates")
        self.assertFalse((export_dir.parent / "coco_annotations.json").exists(), "插件会自动发现旧运行时图集")
        features = FeatureSet(debug=False, coco_json=None, **matching)
        expected_files = set()
        for annotation in annotations:
            name = names[annotation["category_id"]]
            source = images[annotation["image_id"]]
            with self.subTest(template=name, source=source["file_name"]):
                frame = cv2.imread(str(SOURCE_DIR / source["file_name"]))
                self.assertIsNotNone(frame)
                height, width = frame.shape[:2]
                x, y, w, h = annotation["bbox"]
                left, top, right, bottom = round(x), round(y), round(x + w), round(y + h)
                self.assertTrue(0 <= left < right <= width and 0 <= top < bottom <= height)
                expected_files.add(crop_filename(name, width, height, left, top))

                box = features.get_box_by_name(frame, name)
                self.assertIsNotNone(box)
                self.assertEqual((box.x, box.y, box.width, box.height), (left, top, right - left, bottom - top))
                crop = frame[top:bottom, left:right]
                if name.startswith("box_"):
                    crop = np.full_like(crop, 255)
                else:
                    hits = features.find_feature(frame, name, threshold=0.99)
                    self.assertIn((left, top), [(hit.x, hit.y) for hit in hits])
                np.testing.assert_array_equal(features.get_feature_by_name(frame, name).mat, crop)

                if name in ("interact_mining", "interact_logging"):
                    # 野外提示上方应保留场景，防止把裁片补纯色当作源图。
                    scene = frame[:top // 2]
                    self.assertTrue(np.any(scene != scene[0, 0]))

        self.assertEqual({path.name for path in export_dir.iterdir()}, expected_files)

    def test_toolkit_can_address_source_annotations_and_the_enum(self):
        toolkit = json.loads((ROOT / "ok-script-toolkit.json").read_text(encoding="utf-8"))
        self.assertEqual(ROOT / toolkit["templates"]["directory"], SOURCE_DIR)
        self.assertEqual(toolkit["labelEnum"]["name"], FeatureList.__name__)
        self.assertEqual(toolkit["labelEnum"]["path"], FeatureList.__module__.replace(".", "/") + ".py")
        # 插件用数值 ID 关联整图和类别，跳回编辑器时按标注 ID 聚焦。
        for collection in ("images", "categories", "annotations"):
            with self.subTest(collection=collection):
                ids = [entry["id"] for entry in self.coco[collection]]
                self.assertTrue(all(type(value) is int for value in ids))
                self.assertEqual(len(ids), len(set(ids)))
