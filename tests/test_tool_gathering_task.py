"""从正常触发入口验证工具识别、选中行和单次按键。"""

import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np
from ok import Box
from ok.feature.FeatureSet import FeatureSet

from src.config import config
from src.tasks.trigger.tool_gathering_task import AutoLoggingTask, AutoMiningTask

REPO_ROOT = Path(__file__).resolve().parents[1]
WORLD_SAMPLE = REPO_ROOT / "ok_templates" / "screenshot_20261127_005435.png"
KEY_ROWS = slice(559, 583)
NEXT_KEY_ROWS = slice(613, 637)
KEY_COLUMNS = slice(1083, 1104)
TOOL_SHAPES = {
    "mining": (
        ((1, 20), (2, 13), (6, 8), (11, 5), (18, 2), (22, 2), (19, 6), (13, 8), (10, 12), (5, 17), (3, 21)),
        ((10, 10), (13, 10), (25, 23), (22, 26), (11, 15)),
    ),
    "logging": (
        ((11, 7), (14, 3), (17, 4), (18, 7), (25, 8), (25, 13), (23, 17), (20, 19), (15, 18), (13, 13)),
        ((13, 7), (16, 9), (6, 25), (2, 24)),
    ),
}


def ocr_name(name, confidence=0.99):
    return Box(1208, 561, 57, 18, confidence=confidence, name=name)


class TestToolGatheringTask(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = cv2.imread(str(WORLD_SAMPLE))
        template_settings = config["template_matching"]
        cls.templates = FeatureSet(
            debug=False,
            coco_json=template_settings["coco_feature_json"],
            default_horizontal_variance=template_settings["default_horizontal_variance"],
            default_vertical_variance=template_settings["default_vertical_variance"],
            default_threshold=template_settings["default_threshold"],
            # 单独验证发行用的 COCO 图集包含 F 提示。
            template_folder=None,
        )

    def frame_with_tool(self, kind):
        frame = self.world.copy()
        icon = frame[551:586, 1152:1192]
        icon[:] = 245
        for outline in TOOL_SHAPES[kind]:
            points = np.array(outline, np.int32)
            points += (4, 3)
            cv2.fillPoly(icon, [points], (171, 114, 98))
        return frame

    def build_task(self, task_class, *, name="资源", locale="zh_CN"):
        executor = mock.MagicMock()
        executor.debug = False
        executor.feature_set = self.templates
        executor.locale = locale
        executor.pause_start = None
        executor.method.width = 1920
        executor.method.height = 1080
        task = task_class(executor, mock.MagicMock())
        task.send_key = mock.Mock(return_value=True)
        task.ocr = mock.Mock(return_value=[ocr_name(name)])
        return task

    def observe(self, task, frame, *, fresh=True):
        task.executor.frame = frame.copy() if fresh else frame
        return task.run()

    def test_both_triggers_are_registered_visible_and_disabled_by_default(self):
        for task_class, name in [(AutoMiningTask, "自动挖矿"), (AutoLoggingTask, "自动砍树")]:
            with self.subTest(task=task_class.__name__):
                task = self.build_task(task_class)
                self.assertEqual(task.name, name)
                self.assertIs(task.default_config["_enabled"], False)
                self.assertIs(task.visible, True)
                self.assertIn([task_class.__module__, task_class.__name__], config["trigger_tasks"])

    def test_confirmed_tool_is_pressed_once_and_only_by_its_own_trigger(self):
        for enabled, other, kind in [
            (AutoMiningTask, AutoLoggingTask, "mining"),
            (AutoLoggingTask, AutoMiningTask, "logging"),
        ]:
            with self.subTest(kind=kind):
                frame = self.frame_with_tool(kind)
                task = self.build_task(enabled)
                self.assertFalse(self.observe(task, frame, fresh=False))
                self.assertFalse(self.observe(task, frame, fresh=False))
                self.assertTrue(self.observe(task, frame))
                self.assertFalse(self.observe(task, frame))
                task.send_key.assert_called_once_with("f")

                other_task = self.build_task(other)
                self.assertFalse(self.observe(other_task, frame))
                self.assertFalse(self.observe(other_task, frame))
                other_task.send_key.assert_not_called()
                other_task.ocr.assert_not_called()

    def test_ordinary_pickup_does_not_trigger_either_tool(self):
        for task_class in (AutoMiningTask, AutoLoggingTask):
            with self.subTest(task=task_class.__name__):
                task = self.build_task(task_class)
                self.assertFalse(self.observe(task, self.world))
                self.assertFalse(self.observe(task, self.world))
                task.send_key.assert_not_called()
                task.ocr.assert_not_called()

    def test_wrong_row_and_multiple_f_hints_never_send_input(self):
        mining = self.frame_with_tool("mining")
        ambiguous = mining.copy()
        ambiguous[NEXT_KEY_ROWS, KEY_COLUMNS] = mining[KEY_ROWS, KEY_COLUMNS]
        wrong_row = ambiguous.copy()
        wrong_row[KEY_ROWS, KEY_COLUMNS] = mining[NEXT_KEY_ROWS, KEY_COLUMNS]
        for label, frame in [("two F hints", ambiguous), ("other row", wrong_row)]:
            with self.subTest(case=label):
                task = self.build_task(AutoMiningTask)
                self.assertFalse(self.observe(task, frame))
                self.assertFalse(self.observe(task, frame))
                task.send_key.assert_not_called()
                task.ocr.assert_not_called()

    def test_facilities_missing_and_unreliable_names_are_skipped(self):
        for task_class, kind, locale, matches in [
            (AutoMiningTask, "mining", "zh_CN", [ocr_name("星 辉 矿 场")]),
            (AutoMiningTask, "mining", "zh_CN", [ocr_name("寻觅潜景")]),
            (AutoMiningTask, "mining", "zh_TW", [ocr_name("採石場")]),
            (AutoLoggingTask, "logging", "en_US", [ocr_name("Logging Camp")]),
            (AutoLoggingTask, "logging", "zh_CN", [ocr_name("伐木场")]),
            (AutoLoggingTask, "logging", "zh_CN", []),
            (AutoMiningTask, "mining", "zh_CN", [ocr_name("资源", 0.54)]),
            (AutoMiningTask, "mining", "zh_CN", [ocr_name("星辉"), ocr_name("矿场", 0.48)]),
        ]:
            with self.subTest(kind=kind, locale=locale, matches=matches):
                frame = self.frame_with_tool(kind)
                task = self.build_task(task_class, locale=locale)
                task.ocr.return_value = matches
                self.assertFalse(self.observe(task, frame))
                self.assertFalse(self.observe(task, frame))
                task.send_key.assert_not_called()

    def test_two_confirmed_absent_frames_rearm_but_one_miss_does_not(self):
        frame = self.frame_with_tool("mining")
        without_key = frame.copy()
        without_key[KEY_ROWS, KEY_COLUMNS] = frame[NEXT_KEY_ROWS, KEY_COLUMNS]
        task = self.build_task(AutoMiningTask)
        self.assertFalse(self.observe(task, frame))
        self.assertTrue(self.observe(task, frame))
        self.assertFalse(self.observe(task, without_key))
        self.assertFalse(self.observe(task, frame))
        self.assertFalse(self.observe(task, frame))
        task.send_key.assert_called_once_with("f")

        self.assertFalse(self.observe(task, without_key))
        self.assertFalse(self.observe(task, without_key))
        self.assertFalse(self.observe(task, frame))
        self.assertTrue(self.observe(task, frame))
        self.assertEqual(task.send_key.call_count, 2)

    def test_a_different_confirmed_name_can_trigger_a_new_action(self):
        frame = self.frame_with_tool("logging")
        task = self.build_task(AutoLoggingTask, name="树木甲")
        self.assertFalse(self.observe(task, frame))
        self.assertTrue(self.observe(task, frame))
        task.ocr.return_value = [ocr_name("树木乙")]
        self.assertFalse(self.observe(task, frame))
        self.assertTrue(self.observe(task, frame))
        self.assertFalse(self.observe(task, frame))
        self.assertEqual(task.send_key.call_count, 2)

    def test_skips_if_world_hud_or_f_template_is_unavailable(self):
        frame = self.frame_with_tool("mining")
        for method in ("find_one", "feature_exists"):
            with self.subTest(method=method):
                task = self.build_task(AutoMiningTask)
                setattr(task, method, mock.Mock(return_value=None))
                self.assertFalse(self.observe(task, frame))
                self.assertFalse(self.observe(task, frame))
                task.send_key.assert_not_called()
                task.ocr.assert_not_called()

    def test_unsent_key_does_not_mark_the_prompt_as_used(self):
        frame = self.frame_with_tool("logging")
        task = self.build_task(AutoLoggingTask)
        task.send_key.side_effect = [False, True]
        self.assertFalse(self.observe(task, frame))
        self.assertFalse(self.observe(task, frame))
        self.assertTrue(self.observe(task, frame))
        self.assertFalse(self.observe(task, frame))
        self.assertEqual(task.send_key.call_count, 2)
