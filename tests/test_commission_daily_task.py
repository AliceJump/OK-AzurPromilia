import gettext
import logging
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import cv2
from ok import Box
from ok.feature.Box import find_boxes_by_name
from ok.feature.FeatureSet import FeatureSet
from onnxocr.onnx_paddleocr import ONNXPaddleOcr

from src.config import config
from src.data.feature_list import FeatureList
from src.tasks.onetime.commission_daily_task import (
    COMMISSION_LABEL_BOX,
    COMMISSION_NAME_KEYS,
    COMMISSION_PAGES,
    COMMISSION_TITLE_BOX,
    CommissionDailyTask,
)

SCREENSHOTS = Path(__file__).resolve().parents[1] / "ok_templates"
FIXTURES = Path(__file__).parent / "fixtures" / "commission"
SCREEN_PAIRS = {
    "CN": (SCREENSHOTS / "screenshot_20260924_232613.png", SCREENSHOTS / "screenshot_20260925_001334.png"),
    # 日文实机样本保留原分辨率下的目标按钮和相邻按钮。
    "JP": (FIXTURES / "ja_start_buttons.png", FIXTURES / "ja_result_buttons.png"),
}


class TestCommissionButtons(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        options = config["template_matching"]
        cls.templates = FeatureSet(
            False, options["coco_feature_json"], options["default_horizontal_variance"],
            options["default_vertical_variance"], options["default_threshold"],
        )
        cls.auto_off = cv2.imread(str(SCREENSHOTS / "screenshot_20260924_233956.png"))
        cls.battle = cv2.imread(str(SCREENSHOTS / "screenshot_20260924_235313.png"))
        cls.listing = cv2.imread(str(SCREENSHOTS / "screenshot_20260923_223434.png"))

    def replay(self, start, result, size=(1920, 1080)):
        executor = Mock(feature_set=self.templates, pause_start=None)
        executor.method.width, executor.method.height = size
        executor.device_manager.supported_ratio = 16 / 9

        def frames():
            for frame in (start, self.auto_off, self.auto_off, self.battle, self.auto_off, result, self.listing):
                executor.frame = cv2.resize(frame, size)
                yield executor.frame

        executor.next_frame.side_effect = frames()
        task = CommissionDailyTask(executor, Mock())
        task.config = {"使用游戏内自动战斗": True}
        task.ui_ensure = Mock()
        task.ocr = Mock(return_value=[])
        task.sleep = Mock()
        task.click = Mock()
        task.send_key = Mock()
        with patch("src.tasks.onetime.commission_daily_task.Combat") as combat:
            task.run_once()
            combat.assert_not_called()
        task.send_key.assert_called_once_with("f1")
        return [call.args[0] for call in task.click.call_args_list]

    def test_clicks_start_and_return_in_each_locale(self):
        for locale, pair in SCREEN_PAIRS.items():
            start, result = (cv2.imread(str(path)) for path in pair)
            for width, height in ((1920, 1080), (2560, 1440)):
                with self.subTest(locale=locale, size=(width, height)):
                    clicks = self.replay(start, result, (width, height))
                    self.assertEqual(len(clicks), 2)
                    button_bounds = ((1382, 917, 1771, 972), (1153, 919, 1411, 969))
                    for box, bounds in zip(clicks, button_bounds, strict=True):
                        x, y = box.center()
                        left, top, right, bottom = bounds
                        self.assertTrue(left <= x * 1920 / width <= right and top <= y * 1080 / height <= bottom)

    def test_team_list_and_retry_do_not_trigger_clicks(self):
        start, result = (cv2.imread(str(path)) for path in SCREEN_PAIRS["JP"])
        # 抹掉目标按钮文字，保留按钮底色及相邻的「チームリスト」和「再挑戦」。
        start[930:958, 1500:1650] = start[944, 1490]
        result[930:958, 1240:1325] = result[944, 1230]
        self.assertEqual(self.replay(start, result), [])

    def test_auto_combat_state_on_dungeon_and_menu_screens(self):
        executor = Mock(feature_set=self.templates, pause_start=None)
        executor.method.width, executor.method.height = 1920, 1080
        executor.device_manager.supported_ratio = 16 / 9
        task = CommissionDailyTask(executor, Mock())
        for frame, expected in ((self.battle, True), (self.auto_off, False), (self.listing, None)):
            with self.subTest(expected=expected):
                self.assertIs(task._game_auto_combat_enabled(frame), expected)


class TestCommissionCombat(unittest.TestCase):
    def test_default_fights_only_with_auto_off_and_waits_for_chest(self):
        for initially_on in (False, True):
            with self.subTest(initially_on=initially_on):
                self.replay_combat(initially_on)

    def replay_combat(self, initially_on):
        executor = Mock(pause_start=None)
        executor.method.width, executor.method.height = 1920, 1080
        executor.device_manager.supported_ratio = 16 / 9
        task = CommissionDailyTask(executor, Mock())
        task.config = {}
        task.ui_ensure = Mock()
        task.sleep = Mock()
        task.ui_page_appear = lambda page: task.frame == "board"
        task.find_button = lambda box, *, frame, thresholds: "return" if frame == "result" else None
        states = {
            "entry": initially_on, "before": initially_on, "investigate": False,
            "wave1": False, "gap": False, "wave2": False, "chest": False,
            "claim": False, "auto": True, "opening": False,
        }
        frames = iter(("entry", "before", "hidden", "investigate", "wave1", "gap", "wave2",
                       "chest", "claim", "auto", "opening", "result", "board"))

        def advance(timeout):
            for frame in frames:
                executor.frame = frame
                yield frame
            self.fail("The commission did not return to the board")

        task.loop = advance
        task._game_auto_combat_enabled = lambda frame: states.get(frame)
        labels = {"investigate": "前往调查 0/1", "gap": "击败敌人波次 1/2", "chest": "宝箱を開けて、クエスト報酬を受け取る"}
        task.ocr = lambda box, frame: [Box(0, 0, 1, 1, name=labels.get(frame, ""))]
        events = []
        task.send_key = lambda key, **kwargs: events.append((task.frame, key))
        task.click = lambda button: events.append((task.frame, button))

        def combat_once(*, raise_if_not_found):
            self.assertIs(states.get(task.frame), False)
            if task.frame in ("wave1", "wave2"):
                events.append((task.frame, "fight"))
                return True
            return False

        with patch("src.tasks.onetime.commission_daily_task.Combat") as combat:
            combat.return_value.combat_once.side_effect = combat_once
            task.run_once()

        expected = [("before", "f1")] if initially_on else []
        expected.extend([("investigate", "w"), ("wave1", "fight"), ("wave2", "fight"),
                         ("claim", "f1"), ("result", "return")])
        self.assertEqual(events, expected)


class TestCommissionNames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ocr = ONNXPaddleOcr(logger=logging.getLogger(__name__), use_angle_cls=False, use_npu=False, use_openvino=True)

    def make_task(self, width=1920, height=1080):
        executor = Mock(config=config, locale="zh_CN", pause_start=None, text_fix={}, ocr_po_translation=None)
        executor.method.width, executor.method.height = width, height
        executor.device_manager.supported_ratio = 16 / 9
        executor.blocked_by_pause.return_value = False
        executor.ocr_lib.return_value = self.ocr
        task = CommissionDailyTask(executor, Mock())
        task.config = {"选择委托": "银光闪闪"}
        return task

    def test_japanese_menu_and_ocr_agree_on_every_stage(self):
        task = self.make_task()
        translations = gettext.translation("ok", localedir=SCREENSHOTS.parent / "i18n", languages=["ja_JP"])
        stages = task.sub_task_config_type["选择委托"]["options"]
        self.assertEqual(len(stages), 20)
        labels = [Box(0, 0, 1, 1, name=translations.gettext(stage)) for stage in stages]
        for stage, label in zip(stages, labels, strict=True):
            with self.subTest(stage=stage):
                self.assertNotEqual(label.name, stage)
                key = COMMISSION_NAME_KEYS[task.commission_types[stage]][stage]
                names = task.lang.commission.matchers_for_all_locales(key)
                self.assertIn(stage, names)
                self.assertEqual(find_boxes_by_name([*labels, Box(0, 0, 1, 1, name="")], names), [label])

    def test_material_list_and_selected_title_on_screenshots(self):
        samples = (
            (SCREENSHOTS / "screenshot_20260923_223434.png", "银光闪闪"),
            (FIXTURES / "ja_material_labels.png", "银光闪闪"),
        )
        for path, selected in samples:
            frame = cv2.imread(str(path))
            height, width = frame.shape[:2]
            task = self.make_task(width, height)
            task.executor.frame = frame
            task.find_one = Mock(return_value=None)
            with self.subTest(path=path.name, region="page"):
                for group, page in COMMISSION_PAGES.items():
                    self.assertEqual(task.ui_page_appear(page), group == "daily_material")
                button = task._single_challenge_button(frame)
                self.assertIsNotNone(button)
                x, y = button.center()
                self.assertGreater(x / width, 0.84)
                self.assertAlmostEqual(y / height, 0.82 if path.name.startswith("ja_") else 0.73, delta=0.02)
            centers = []
            for stage, key in COMMISSION_NAME_KEYS["daily_material"].items():
                with self.subTest(path=path.name, stage=stage):
                    names = task.lang.commission.matchers_for_all_locales(key)
                    cards = task.ocr(match=names, box=task.box_of_screen(*COMMISSION_LABEL_BOX), frame=frame)
                    self.assertEqual(len(cards), 1)
                    centers.append(cards[0].center()[0])
                    title = task.ocr(match=names, box=task.box_of_screen(*COMMISSION_TITLE_BOX), frame=frame)
                    self.assertEqual(bool(title), stage == selected)
            self.assertEqual(centers, sorted(set(centers)))

    def test_each_run_uses_the_current_account_stage_in_both_regions(self):
        task = self.make_task()
        task.ui_ensure = Mock()
        task.ui_page_appear = Mock(return_value=True)
        task.sleep = Mock()
        task.click = Mock()
        task.find_button = Mock(return_value=None)
        task._single_challenge_button = Mock(return_value=Box(100, 100, 15, 10))
        task.find_one = lambda feature, frame: frame == "combat" and feature == FeatureList.auto_combat_setting
        task.loop = lambda timeout: iter(("list", "detail", "combat") if timeout == 120 else ("done",))
        task.detect_with_scroll = lambda detector, **_: task._resolve_detector(detector).detect("cards")
        task.ocr = lambda match, frame, **_: find_boxes_by_name(labels_by_frame[frame], match)
        for group, stage, label in (("daily_boss", "凋零的挽歌", "凋落の挽歌"), ("daily_equipment", "长风之护", "大気の護り")):
            with self.subTest(stage=stage):
                target = Box(10, 20, 50, 10, name=label)
                other = Box(80, 20, 50, 10, name="銀の輝き")
                labels_by_frame = {"list": [other], "cards": [other, target], "detail": [target]}
                task._account_override_provider = Mock(return_value={"选择委托": stage, "使用游戏内自动战斗": True})
                task.click.reset_mock()
                task.run_once()
                task.ui_ensure.assert_called_with(COMMISSION_PAGES[group])
                self.assertEqual(task.click.call_count, 2)
                self.assertIs(task.click.call_args_list[0].args[0].box, target)
                self.assertEqual(task.config["选择委托"], "银光闪闪")
