"""用真实交互图标验证自动挖矿和砍树的按键流程。"""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np
from ok import Box
from ok.feature.FeatureSet import FeatureSet

from src.config import config
from src.data.feature_list import FeatureList
from src.tasks.trigger.auto_pickup_task import AutoPickupTask

REPO_ROOT = Path(__file__).resolve().parents[1]
WORLD_SAMPLE = REPO_ROOT / "ok_templates" / "screenshot_20261127_005435.png"
GATHERING_FIXTURES = REPO_ROOT / "tests" / "fixtures" / "gathering"


class TestToolGatheringTask(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = cv2.imread(str(WORLD_SAMPLE))
        tm = config["template_matching"]
        cls.templates = FeatureSet(
            debug=False, coco_json=tm["coco_feature_json"],
            default_horizontal_variance=tm["default_horizontal_variance"],
            default_vertical_variance=tm["default_vertical_variance"],
            default_threshold=tm["default_threshold"], template_folder=None,
        )
        cls.double_ore = cv2.imread(str(GATHERING_FIXTURES / "two_dust_ore.png"))
        cls.tree = cv2.imread(str(GATHERING_FIXTURES / "red_fruit.png"))

    def build_task(self, option):
        executor = mock.MagicMock()
        executor.debug = False
        executor.feature_set = self.templates
        executor.method.width = 1920
        executor.method.height = 1080
        task = AutoPickupTask(executor, SimpleNamespace(tr=str))
        task.config = dict(task.default_config, 拾取=False, 拾取黑名单="尘石，红果")
        task.config[option] = True
        task.send_key = mock.Mock(return_value=True)
        task.ocr = mock.Mock(return_value=[Box(0, 0, 30, 10, name="低木枝", confidence=0.95)])
        task.active_time = mock.Mock(return_value=0.0)
        return task

    def prompt_frame(self, crop):
        # 只保留 F 和图标两列，名称和主界面图标全都不可见。
        frame = np.zeros_like(self.world)
        frame[541:646, 1064:1204] = crop[:, :140]
        return frame

    def test_tools_are_options_of_one_registered_task(self):
        task = self.build_task("挖矿")
        self.assertEqual(task.name, "自动收集")
        self.assertEqual(task.default_config, {
            "_enabled": False, "挖矿": False, "砍树": False, "拾取": True,
            "挖矿黑名单": "", "砍树黑名单": "", "拾取黑名单": "",
        })
        registered = [name for _, name in config["trigger_tasks"]]
        self.assertEqual(registered.count("AutoPickupTask"), 1)
        self.assertNotIn("AutoMiningTask", registered)
        self.assertNotIn("AutoLoggingTask", registered)

    def test_selected_tool_is_collected_until_prompt_disappears(self):
        for option, other, crop in [
            ("挖矿", "砍树", self.double_ore),
            ("砍树", "挖矿", self.tree),
        ]:
            two = self.prompt_frame(crop)
            if option == "砍树":
                # 录屏里只有单行树木；把同一图标补到下一行。
                two[595:646, 1140:1204] = two[541:592, 1140:1204]
            one = two.copy()
            one[595:646] = 0
            for width, height in [(1920, 1080), (2560, 1440)]:
                with self.subTest(option=option, width=width):
                    both = cv2.resize(two, (width, height))
                    remaining = cv2.resize(one, (width, height))
                    for enabled in (option, other, "拾取"):
                        task = self.build_task(enabled)
                        task.executor.method.width = width
                        task.executor.method.height = height
                        task.executor.frame = both
                        task.next_frame = mock.Mock(side_effect=[remaining, np.zeros_like(remaining)])
                        if enabled == option:
                            self.assertTrue(task.run())
                            self.assertEqual(task.send_key.call_args_list, [mock.call("f", after_sleep=0.1)] * 2)
                        else:
                            self.assertFalse(task.run())
                            task.send_key.assert_not_called()

    def test_each_category_uses_only_its_own_regular_expressions(self):
        cases = [
            ("拾取", self.world, "营地商店", "^不存在$\n商店"),
            ("挖矿", self.prompt_frame(self.double_ore), "尘石", "^尘.{1,2}$"),
            ("砍树", self.prompt_frame(self.tree), "红果树", "苹果|红果"),
        ]
        for option, frame, name, pattern in cases:
            with self.subTest(option=option):
                task = self.build_task(option)
                for category, _, _, _ in cases:
                    task.config[category] = True
                    task.config[f"{category}黑名单"] = ".*"
                own_rules = f"{option}黑名单"
                task.config[own_rules] = ""
                task.ocr = mock.Mock(return_value=[Box(0, 0, 30, 10, name=name, confidence=0.96)])
                self.assertTrue(task._can_collect(frame))
                task.config[own_rules] = pattern
                self.assertFalse(task._can_collect(frame))
                task.config[own_rules] = "^其他$"
                self.assertTrue(task._can_collect(frame))
                task.config[own_rules] = "("
                self.assertFalse(task._can_collect(frame))
                self.assertEqual(task.ocr.call_count, 3 if option == "拾取" else 2)
                task.config[option] = False
                self.assertFalse(task._can_collect(frame))

    def test_bundled_blacklist_only_filters_the_pickup_icon(self):
        for option, frame in (("拾取", self.world), ("挖矿", self.prompt_frame(self.double_ore)),
                              ("砍树", self.prompt_frame(self.tree))):
            task = self.build_task(option)
            for custom_rule in ("", "^其他$"):
                with self.subTest(option=option, custom_rule=custom_rule):
                    task.config[f"{option}黑名单"] = custom_rule
                    task.ocr = mock.Mock(return_value=[Box(0, 0, 30, 10, name="城镇商 店", confidence=0.96)])
                    self.assertEqual(task._can_collect(frame), option != "拾取")
                    self.assertEqual(task.ocr.call_count, int(option == "拾取" or bool(custom_rule)))

    def test_f_on_lower_tree_row_does_not_select_the_ore_above_it(self):
        frame = self.prompt_frame(self.double_ore)
        frame[541:595, 1064:1120] = 0
        frame[595:649, 1064:1204] = self.tree[:54, :140]
        for option in ("砍树", "挖矿"):
            self.assertEqual(self.build_task(option)._can_collect(frame), option == "砍树")

    def test_recorded_dust_ore_single_double_single_transition(self):
        # 同一次录像的 17.74、18.14、18.78 秒。双矿的第二个镐头向右 8、向下 55 像素。
        strip = cv2.imread(str(GATHERING_FIXTURES / "dust_ore_transition.png"))
        before, both, after = [self.prompt_frame(crop) for crop in np.vsplit(strip, 3)]
        task = self.build_task("挖矿")
        task.executor.frame = before
        task.next_frame = mock.Mock(side_effect=[both, after, np.zeros_like(after)])
        self.assertTrue(task.run())
        self.assertEqual(task.send_key.call_args_list, [mock.call("f", after_sleep=0.1)] * 3)

        # 录像里 F 始终在上行。模拟切换到下行，保留录到的下行镐头位置。
        lower = both.copy()
        lower[613:637, 1083:1104] = both[559:583, 1083:1104]
        lower[559:583, 1083:1104] = 0
        self.assertTrue(task._can_collect(lower))
        lower[595:646, 1140:1204] = 0
        self.assertFalse(task._can_collect(lower))

    def test_ordinary_pickup_wrong_row_multiple_f_and_missing_templates(self):
        ore = self.prompt_frame(self.double_ore)
        ore[595:] = 0
        wrong_row = ore.copy()
        wrong_row[613:637, 1083:1104] = ore[559:583, 1083:1104]
        ambiguous = wrong_row.copy()
        wrong_row[559:583, 1083:1104] = 0
        for option, feature in (("挖矿", FeatureList.interact_mining), ("砍树", FeatureList.interact_logging)):
            task = self.build_task(option)
            for frame in (self.world, wrong_row, ambiguous, None):
                self.assertFalse(task._can_collect(frame))
            for unavailable in (FeatureList.interact_collect_key, feature):
                task.feature_exists = mock.Mock(side_effect=lambda name, missing=unavailable: name != missing)
                self.assertFalse(task._can_collect(ore))
