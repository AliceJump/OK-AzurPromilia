"""自动拾取触发式任务单元测试。"""

from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np
from ok import Box
from ok.feature.FeatureSet import FeatureSet

from src.config import config as app_config
from src.data.feature_list import FeatureList
from src.icons import Icons
from src.tasks.trigger.auto_pickup_task import (
    COLLECT_AFTER_SLEEP,
    COLLECT_KEY,
    COLLECT_TIMEOUT,
    AutoPickupTask,
    _blacklist_patterns,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SINGLE_COLLECT_SCREENSHOT = REPO_ROOT / "ok_templates" / "screenshot_20261127_005435.png"
MULTI_COLLECT_SCREENSHOT = REPO_ROOT / "ok_templates" / "screenshot_20261127_005441.png"
INITIAL_FRAME = mock.Mock(shape=(1080, 1920, 3))
COLLECT_ICON = Box(1154, 552, 32, 32)


def _build_task(frame=INITIAL_FRAME, feature_set=None):
    executor = mock.MagicMock()
    executor.debug = False
    executor.frame = frame
    executor.pause_start = None
    if feature_set is None:
        executor.feature_set.feature_exists.return_value = True
    else:
        executor.feature_set = feature_set
    if isinstance(frame, np.ndarray):
        height, width = frame.shape[:2]
        executor.method.width = width
        executor.method.height = height
    else:
        executor.method.width = 1920
        executor.method.height = 1080
    task = AutoPickupTask(executor, SimpleNamespace(tr=str))
    task.config = task.default_config.copy()
    task.ocr = mock.Mock(return_value=[Box(0, 0, 30, 10, name="低木枝", confidence=0.95)])
    if feature_set is None:
        task.find_feature = mock.Mock(return_value=[Box(1087, 562, 12, 17)])
    return task


class TestAutoPickupTask(unittest.TestCase):
    def test_blacklist_commas_keep_regex_quantifiers_character_classes_and_escapes(self):
        rules = r"商店, 调查，野花、^矿.{1,3}$､树[,，]枝﹐需\,保留﹑A{,4}،B{2,}" + "\n低木，，"
        self.assertEqual([pattern.pattern for pattern in _blacklist_patterns(rules)], [
            "商店", "调查", "野花", "^矿.{1,3}$", "树[,，]枝", r"需\,保留", "A{,4}", "B{2,}", "低木",
        ])
        grouped = _blacklist_patterns("^(甲,(乙，丙))$，(?#含(逗号,备注)^商店$")
        self.assertEqual(len(grouped), 2)
        self.assertIsNotNone(grouped[0].fullmatch("甲,乙，丙"))
        self.assertIsNotNone(grouped[1].fullmatch("商店"))

    def test_metadata_and_registration(self):
        task = _build_task()
        self.assertEqual(task.name, "自动收集")
        self.assertEqual(task.icon, Icons.Trigger)
        self.assertIs(getattr(task, "needs_frame", True), True)
        self.assertIs(task.visible, True)
        self.assertEqual(task.default_config["_enabled"], False)
        self.assertEqual(COLLECT_KEY, "f")
        self.assertAlmostEqual(COLLECT_AFTER_SLEEP, 0.1)
        self.assertIn(
            ["src.tasks.trigger.auto_pickup_task", "AutoPickupTask"],
            app_config["trigger_tasks"],
        )

    def test_run_does_nothing_when_interact_collect_not_found(self):
        task = _build_task()
        task.find_one = mock.Mock(return_value=None)
        task.send_key = mock.Mock()
        task.next_frame = mock.Mock()

        result = task.run()

        self.assertFalse(result)
        task.find_one.assert_called_once_with(FeatureList.interact_collect, box=mock.ANY, frame=INITIAL_FRAME, use_gray_scale=False)
        task.send_key.assert_not_called()
        task.next_frame.assert_not_called()

    def test_run_skips_when_new_template_is_unavailable(self):
        task = _build_task()
        task.executor.feature_set.feature_exists.return_value = False
        task.find_one = mock.Mock(return_value=COLLECT_ICON)
        task.send_key = mock.Mock()

        self.assertFalse(task.run())
        task.find_one.assert_not_called()
        task.send_key.assert_not_called()

    def test_run_presses_f_once_when_icon_disappears_immediately(self):
        task = _build_task()
        frame_after = mock.Mock(shape=INITIAL_FRAME.shape)
        events: list[tuple] = []

        def fake_find_one(feature, *, frame, **kwargs):
            events.append(("find", feature, frame))
            return COLLECT_ICON if frame is INITIAL_FRAME else None

        def fake_send_key(key, after_sleep=0):
            events.append(("send_key", key, after_sleep))
            return True

        def fake_next_frame():
            events.append(("next_frame",))
            return frame_after

        task.find_one = mock.Mock(side_effect=fake_find_one)
        task.send_key = mock.Mock(side_effect=fake_send_key)
        task.next_frame = mock.Mock(side_effect=fake_next_frame)
        task.active_time = mock.Mock(side_effect=[0.0, 0.1])

        result = task.run()

        self.assertTrue(result)
        self.assertEqual(
            events,
            [
                ("find", FeatureList.interact_collect, INITIAL_FRAME),
                ("send_key", "f", 0.1),
                ("next_frame",),
                ("find", FeatureList.interact_collect, frame_after),
            ],
        )

    def test_run_repeats_f_with_delay_until_interact_collect_disappears(self):
        task = _build_task()
        frame1, frame2, frame3 = [mock.Mock(shape=INITIAL_FRAME.shape) for _ in range(3)]
        task.find_one = mock.Mock(side_effect=[COLLECT_ICON] * 3 + [None])
        task.send_key = mock.Mock(return_value=True)
        task.next_frame = mock.Mock(side_effect=[frame1, frame2, frame3])
        task.active_time = mock.Mock(side_effect=[0.0, 0.1, 0.2, 0.3])

        result = task.run()

        self.assertTrue(result)
        self.assertEqual(task.send_key.call_count, 3)
        self.assertEqual(
            task.send_key.call_args_list,
            [
                mock.call("f", after_sleep=0.1),
                mock.call("f", after_sleep=0.1),
                mock.call("f", after_sleep=0.1),
            ],
        )
        self.assertEqual(
            [(call.args[0], call.kwargs["frame"]) for call in task.find_one.call_args_list],
            [
                (FeatureList.interact_collect, INITIAL_FRAME),
                (FeatureList.interact_collect, frame1),
                (FeatureList.interact_collect, frame2),
                (FeatureList.interact_collect, frame3),
            ],
        )

    def test_run_stops_cleanly_when_next_frame_returns_none(self):
        task = _build_task()
        task.find_one = mock.Mock(return_value=COLLECT_ICON)
        task.send_key = mock.Mock(return_value=True)
        task.next_frame = mock.Mock(return_value=None)
        task.active_time = mock.Mock(side_effect=[0.0, 0.1])

        result = task.run()

        self.assertTrue(result)
        task.send_key.assert_called_once_with("f", after_sleep=0.1)
        task.find_one.assert_called_once()

    def test_run_exits_cleanly_when_loop_times_out(self):
        task = _build_task()
        frame1 = mock.Mock(shape=INITIAL_FRAME.shape)
        task.find_one = mock.Mock(return_value=COLLECT_ICON)
        task.send_key = mock.Mock(return_value=True)
        task.next_frame = mock.Mock(return_value=frame1)
        task.active_time = mock.Mock(side_effect=[0.0, 0.5, COLLECT_TIMEOUT + 0.1])

        result = task.run()

        self.assertTrue(result)
        self.assertEqual(task.send_key.call_count, 2)


    def test_editable_blacklist_checks_selected_name_before_each_press(self):
        task = _build_task()
        task.find_one = mock.Mock(return_value=COLLECT_ICON)
        task.config["拾取黑名单"] = "^野花.{0,2}$\n商店"
        task.active_time = mock.Mock(return_value=0.0)
        task.send_key = mock.Mock(return_value=True)
        task.next_frame = mock.Mock(return_value=INITIAL_FRAME)
        task.ocr = mock.Mock(side_effect=[
            [Box(0, 0, 30, 10, name="低木枝", confidence=0.95)],
            [Box(0, 0, 30, 10, name="营地商 店管理员", confidence=0.96)],
        ])
        self.assertTrue(task.run())
        task.send_key.assert_called_once_with("f", after_sleep=0.1)
        for matches in (
            [], [Box(0, 0, 30, 10, name="低木", confidence=0.5)],
            [Box(0, 0, 30, 10, name="野花丛", confidence=0.95)],
        ):
            task.ocr = mock.Mock(return_value=matches)
            self.assertFalse(task._can_collect(INITIAL_FRAME))
        task.config["拾取黑名单"] = ""
        task.ocr.reset_mock()
        self.assertTrue(task._can_collect(INITIAL_FRAME))
        task.ocr.assert_called_once()


class TestAutoPickupRealScreenshots(unittest.TestCase):
    """使用仓库截图及真实 FeatureSet 验证选中行与按键流程。"""

    @classmethod
    def setUpClass(cls):
        tm = app_config["template_matching"]
        cls.feature_set = FeatureSet(
            debug=False,
            coco_json=tm["coco_feature_json"],
            default_horizontal_variance=tm["default_horizontal_variance"],
            default_vertical_variance=tm["default_vertical_variance"],
            default_threshold=tm["default_threshold"],
            template_folder=tm.get("template_folder", str(REPO_ROOT / "assets" / "templates")),
        )

    @unittest.skipUnless(SINGLE_COLLECT_SCREENSHOT.exists(), "本地缺少单目标拾取截图样本")
    def test_collect_stops_and_does_not_restart_when_f_moves_to_another_row(self):
        frame = cv2.imread(str(SINGLE_COLLECT_SCREENSHOT))
        key = self.feature_set.get_box_by_name(frame, FeatureList.interact_collect_key)
        self.assertIsNotNone(key)
        x, y, width, height = key.x, key.y, key.width, key.height
        original_row = slice(y, y + height)
        lower_row = slice(y + 54, y + 54 + height)
        columns = slice(x, x + width)
        other_row = frame.copy()
        other_row[original_row, columns] = frame[lower_row, columns]
        other_row[lower_row, columns] = frame[original_row, columns]

        task = _build_task(frame=frame, feature_set=self.feature_set)
        # 采集图标仍可识别，真实的 F 裁图已移到下一行。
        self.assertIsNotNone(task.find_one(FeatureList.interact_collect, frame=other_row))
        self.assertIsNotNone(task.find_one(
            FeatureList.interact_collect_key, frame=other_row,
            box=Box(x, y + 54, width, height), use_gray_scale=True,
        ))
        task.send_key = mock.Mock(return_value=True)
        task.next_frame = mock.Mock(return_value=other_row)
        task.active_time = mock.Mock(side_effect=[0.0, 0.1])

        self.assertTrue(task.run())
        task.send_key.assert_called_once_with("f", after_sleep=0.1)

        task.executor.frame = other_row
        task.send_key.reset_mock()
        task.next_frame.reset_mock()
        self.assertFalse(task.run())
        task.send_key.assert_not_called()
        task.next_frame.assert_not_called()

    @unittest.skipUnless(
        SINGLE_COLLECT_SCREENSHOT.exists() and MULTI_COLLECT_SCREENSHOT.exists(),
        "本地缺少拾取交互截图样本",
    )
    def test_real_screenshots_trigger_repeated_f_until_cleared(self):
        multi_frame = cv2.imread(str(MULTI_COLLECT_SCREENSHOT))
        single_frame = cv2.imread(str(SINGLE_COLLECT_SCREENSHOT))
        blank_frame = np.zeros_like(single_frame)
        self.feature_set.check_size(multi_frame)

        task = _build_task(frame=multi_frame, feature_set=self.feature_set)
        task.send_key = mock.Mock(return_value=True)
        task.next_frame = mock.Mock(side_effect=[single_frame, blank_frame])
        task.active_time = mock.Mock(side_effect=[0.0, 0.1, 0.2])

        result = task.run()

        self.assertTrue(result)
        self.assertEqual(
            task.send_key.call_args_list,
            [
                mock.call("f", after_sleep=0.1),
                mock.call("f", after_sleep=0.1),
            ],
        )


if __name__ == "__main__":
    unittest.main()
