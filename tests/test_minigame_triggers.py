"""Exercise the automatic entry points with real frames and simulated input."""

import json
import threading
import unittest
from itertools import count, product
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call, patch

import cv2
from ok import CaptureException, TriggerTask, og
from ok.core.task_manager import TaskManager
from ok.feature.FeatureSet import FeatureSet
from ok.util.config import Config

from src.config import config
from src.tasks.trigger.auto_minigame_task import AutoMinigameTask

FIXTURES = Path(__file__).parent / "fixtures"
TREASURE_FRAME = FIXTURES.parents[1] / "ok_templates" / "screenshot_20260917_232643.png"
JENGA = "jenga/new_hud.png"
RHYTHM = "rhythm/blue_red.png"
WORLD = "rhythm/world.png"
GAME_SCENES = (
    ("祖赞卡之梯", JENGA, "jenga/forest_jp_retry.png"),
    ("音游", RHYTHM, "rhythm/hit_effect.png"),
)


def screenshot(name):
    return cv2.imread(str(FIXTURES / name))


class TestMinigameTriggers(unittest.TestCase):
    def setUp(self):
        self.executor = MagicMock(paused=False, exclusive_owner=None, exit_event=threading.Event())
        self.executor.device_manager.hwnd_window = SimpleNamespace(hwnd=42)
        self.app = SimpleNamespace(tr=str, debug=False, locale="zh_CN")

    def minigame_task(self, *games):
        task = AutoMinigameTask(self.executor, self.app)
        task.config = dict(task.default_config)
        task.enable()
        task.ensure_in_front = Mock()
        for game in games:
            task.config[game] = True
        return task

    def treasure_task(self):
        frame = cv2.imread(str(TREASURE_FRAME))
        self.assertIsNotNone(frame)
        matching = config["template_matching"]
        self.executor.feature_set = FeatureSet(
            debug=False,
            coco_json=matching["coco_feature_json"],
            default_horizontal_variance=matching["default_horizontal_variance"],
            default_vertical_variance=matching["default_vertical_variance"],
            default_threshold=matching["default_threshold"],
        )
        self.executor.device_manager.supported_ratio = 16 / 9
        self.executor.method.height, self.executor.method.width = frame.shape[:2]
        self.executor.nullable_frame.return_value = frame
        return self.minigame_task("宝箱开锁"), frame

    def load_tasks(self):
        TaskManager(self.executor, self.app,
                    onetime_tasks=config["onetime_tasks"], trigger_tasks=config["trigger_tasks"])
        return {type(task): task for task in self.executor.trigger_tasks}

    def test_minigames_share_one_persistent_trigger(self):
        with (
            TemporaryDirectory() as folder,
            patch.object(Config, "config_folder", folder),
            patch.object(og, "config", {}),
        ):
            tasks = self.load_tasks()
            games = tasks[AutoMinigameTask]
            self.assertEqual(games.name, "自动小游戏")
            self.assertIsInstance(games, TriggerTask)
            self.assertFalse(games.enabled)
            self.assertEqual([t for t in self.executor.trigger_tasks if t.name == games.name], [games])
            self.assertNotIn(games.name, [t.name for t in self.executor.onetime_tasks])
            removed = {"AutoJengaTask", "AutoRhythmTask", "TreasureUnlockTask"}
            self.assertTrue(removed.isdisjoint(cls.__name__ for cls in tasks))
            self.assertFalse(games.config["祖赞卡之梯"])
            self.assertFalse(games.config["音游"])
            self.assertFalse(games.config["宝箱开锁"])
            self.assertIn("输入延迟 (ms)", games.config_type["音游"]["sub_configs"][True])
            games.enable()
            games.config["音游"] = True
            games.config["宝箱开锁"] = True
            games.config["输入延迟 (ms)"] = 83
            tasks = self.load_tasks()
            games = tasks[AutoMinigameTask]
            self.assertTrue(games.enabled)
            self.assertFalse(games.config["祖赞卡之梯"])
            self.assertTrue(games.config["音游"])
            self.assertTrue(games.config["宝箱开锁"])
            self.assertEqual(games.config["输入延迟 (ms)"], 83)

    def test_upgrade_keeps_trigger_settings_and_falls_back_to_manual_settings(self):
        with (
            TemporaryDirectory() as folder,
            patch.object(Config, "config_folder", folder),
            patch.object(og, "config", {}),
        ):
            for name, settings in (
                ("AutoRhythmTask", {"输入延迟 (ms)": 75}),
                ("AutoRhythmTriggerTask", {"_enabled": True, "输入延迟 (ms)": 83}),
                ("AutoJengaTask", {"_input_lead_ms": 37}),
                ("TreasureUnlockTriggerTask", {"_enabled": False, "画调试框": False}),
            ):
                Path(folder, f"{name}.json").write_text(json.dumps(settings), encoding="utf-8")

            tasks = self.load_tasks()
            games = tasks[AutoMinigameTask]
            self.assertTrue(games.enabled)
            self.assertTrue(games.config["音游"])
            self.assertEqual(games.config["输入延迟 (ms)"], 83)
            self.assertFalse(games.config["祖赞卡之梯"])
            self.assertEqual(games.config["_input_lead_ms"], 37)
            self.assertFalse(games.config["宝箱开锁"])
            self.assertFalse(games.config["画调试框"])

            games.disable()
            games.config["音游"] = False
            games.config["祖赞卡之梯"] = True
            games.config["输入延迟 (ms)"] = 60
            games = self.load_tasks()[AutoMinigameTask]
            self.assertFalse(games.enabled)
            self.assertFalse(games.config["音游"])
            self.assertTrue(games.config["祖赞卡之梯"])
            self.assertEqual(games.config["输入延迟 (ms)"], 60)

    @patch("win32gui.GetForegroundWindow", return_value=42)
    def test_polls_the_matching_gameplay_screen_only(self, foreground):
        for game, active, retry in GAME_SCENES:
            with self.subTest(game=game):
                task = self.minigame_task(game)
                task.next_frame = Mock(return_value=screenshot(WORLD))
                for name in (WORLD, "jenga/complete.png", RHYTHM if active == JENGA else JENGA):
                    self.executor.nullable_frame.return_value = screenshot(name)
                    task.run()
                self.executor.nullable_frame.return_value = None
                task.run()
                task.next_frame.assert_not_called()
                for name in (active, retry):
                    self.executor.nullable_frame.return_value = screenshot(name)
                    self.assertIsNone(task.run())
                self.assertEqual(task.next_frame.call_count, 2)
                task.ensure_in_front.assert_not_called()

    @patch("win32gui.GetForegroundWindow", return_value=42)
    def test_enabled_games_dispatch_independently_on_the_same_task(self, foreground):
        task, chest_frame = self.treasure_task()
        task._place_totems = Mock()
        task._play_song = Mock()
        task._unlock_chest = Mock()
        scenes = {"祖赞卡之梯": screenshot(JENGA), "音游": screenshot(RHYTHM), "宝箱开锁": chest_frame}
        handlers = {"祖赞卡之梯": task._place_totems, "音游": task._play_song, "宝箱开锁": task._unlock_chest}
        for flags in product((False, True), repeat=3):
            task.config.update(zip(scenes, flags, strict=True))
            for scene, frame in scenes.items():
                with self.subTest(flags=flags, scene=scene):
                    self.executor.nullable_frame.return_value = frame
                    self.assertIsNone(task.run())
                    for game, handler in handlers.items():
                        self.assertEqual(handler.call_count, int(game == scene and task.config[game]))
                        handler.reset_mock()

    @patch("win32gui.GetForegroundWindow", return_value=42)
    def test_disabling_a_game_before_its_session_frame_blocks_input(self, foreground):
        task, chest_frame = self.treasure_task()
        for game, frame in (("祖赞卡之梯", screenshot(JENGA)), ("音游", screenshot(RHYTHM)), ("宝箱开锁", chest_frame)):
            with self.subTest(game=game):
                task.config[game] = True
                self.executor.nullable_frame.return_value = frame
                # The executor can pause and resume while a new frame is pending.
                def next_frame(game=game, frame=frame):
                    task.config[game] = False
                    return frame

                task.next_frame = Mock(side_effect=next_frame)
                self.executor.interaction.reset_mock()
                with patch.object(task, "click") as click:
                    task.run()
                task.next_frame.assert_called_once()
                click.assert_not_called()
                self.executor.interaction.send_key_down.assert_not_called()

    @patch("win32gui.GetForegroundWindow")
    def test_absent_or_changed_foreground_never_starts_playback(self, foreground):
        for game, active, _ in GAME_SCENES:
            with self.subTest(game=game):
                task = self.minigame_task(game)
                task.next_frame = Mock(return_value=screenshot(WORLD))
                self.executor.nullable_frame.return_value = screenshot(active)
                foreground.return_value = 99
                task.run()
                foreground.side_effect = [42, 99]
                task.run()
                foreground.side_effect = None
                foreground.return_value = 42
                with patch.object(self.executor, "paused", True):
                    task.run()
                task.disable()
                task.run()
                task.next_frame.assert_not_called()
                task.ensure_in_front.assert_not_called()

    @patch("win32gui.GetForegroundWindow", return_value=42)
    def test_frozen_frame_yields_until_motion_and_capture_failure_can_retry(self, foreground):
        for game, active, resumed in GAME_SCENES:
            with self.subTest(game=game):
                task = self.minigame_task(game)
                frame = screenshot(active)
                world = screenshot(WORLD)
                task.next_frame = Mock(side_effect=[frame] * 20 + [world])
                self.executor.nullable_frame.return_value = frame
                with (
                    patch("time.perf_counter", side_effect=count(100, 0.05)),
                    patch("src.tasks.trigger.auto_rhythm_task.threading.Thread"),
                ):
                    task.run()
                captures = task.next_frame.call_count
                self.assertGreater(captures, 1)
                self.assertLess(captures, 21)
                self.executor.nullable_frame.return_value = frame.copy()
                task.run()
                self.assertEqual(task.next_frame.call_count, captures)

                self.executor.nullable_frame.return_value = screenshot(resumed)
                task.next_frame.side_effect = [CaptureException("lost capture"), world]
                task.run()
                self.assertTrue(task.enabled)
                task.run()
                self.assertEqual(task.next_frame.call_count, captures + 2)

    @patch("src.tasks.trigger.auto_jenga_task.JengaPlayer")
    @patch("win32gui.GetForegroundWindow", return_value=42)
    def test_jenga_runs_the_drop_and_stops_at_completion(self, foreground, player_type):
        task = self.minigame_task("祖赞卡之梯")
        frame = screenshot("jenga/start.png")
        self.executor.nullable_frame.return_value = frame
        task.next_frame = Mock(side_effect=[frame, frame, screenshot("jenga/complete.png")])
        task._wait_placement = Mock(return_value="good")
        player = player_type.return_value
        player.horizontal_geometry = None
        player.release_delay = 0
        player.update.return_value = True
        self.executor.interaction.reset_mock()
        task.run()

        self.assertEqual(self.executor.interaction.method_calls, [
            call.send_key_down("f", activate=False),
            call.send_key_up("f"),
        ])
        player.confirm_placement.assert_called_once()
        self.assertTrue(task.enabled)
        task.ensure_in_front.assert_not_called()

    @patch("src.tasks.trigger.auto_rhythm_task.threading.Thread")
    @patch("src.tasks.trigger.auto_rhythm_task.RhythmPlayer")
    @patch("win32gui.GetForegroundWindow", return_value=42)
    def test_rhythm_dispatch_releases_held_key_if_focus_changes(self, foreground, player_type, watcher):
        task = self.minigame_task("音游")
        frame = screenshot(RHYTHM)
        self.executor.nullable_frame.return_value = frame
        task.next_frame = Mock(return_value=frame)

        def update(*_):
            if player.update.call_count == 1:
                return ("a",), None
            foreground.return_value = 99
            return ("a", "d"), None

        player = player_type.return_value
        player.update.side_effect = update
        player.next_deadline.return_value = float("inf")
        self.executor.interaction.reset_mock()
        task.run()

        self.assertEqual(self.executor.interaction.method_calls, [
            call.send_key_down("a", activate=False),
            call.send_key_up("a"),
        ])
        self.assertFalse(task._held_keys)
        self.assertTrue(task.enabled)
        task.ensure_in_front.assert_not_called()

    @patch("win32gui.GetForegroundWindow", return_value=42)
    def test_treasure_requires_icon_key_and_bands_and_waits_after_timeout(self, foreground):
        task, frame = self.treasure_task()
        missing_key = frame.copy()
        task._find_treasure_key(frame).crop_frame(missing_key)[:] = 0
        missing_bands = frame.copy()
        task._roi().crop_frame(missing_bands)[:] = 0
        task.config["_单次运行时长上限(秒)"] = 0
        with patch.object(task, "loop", wraps=task.loop) as play:
            for other in (screenshot(WORLD), missing_key, missing_bands):
                self.executor.nullable_frame.return_value = other
                task.run()
            play.assert_not_called()

            self.executor.nullable_frame.return_value = frame
            task.run()
            self.assertTrue(task.enabled)
            task.run()
            play.assert_called_once()

            self.executor.nullable_frame.return_value = missing_bands
            task.run()
            self.executor.nullable_frame.return_value = frame
            task.run()
            self.assertEqual(play.call_count, 2)

    @patch("win32gui.GetForegroundWindow", return_value=42)
    def test_treasure_rechecks_fresh_frame_and_foreground_before_click(self, foreground):
        task, frame = self.treasure_task()
        world = screenshot(WORLD)

        def next_frame():
            self.executor.nullable_frame.return_value = world
            return world

        task.next_frame = next_frame
        task.click = Mock()
        task.run()
        self.assertEqual(task._state, task.WAIT_TREASURE)
        task.click.assert_not_called()
        self.executor.nullable_frame.return_value = frame

        band = task._detector().find(frame, task._roi())[0]
        with patch.object(task, "wait_expectation", return_value=False):
            foreground.return_value = 99
            task._click_band(band, 42)
            task.click.assert_not_called()
            foreground.return_value = 42
            self.executor.nullable_frame.return_value = world
            task._click_band(band, 42)
            task.click.assert_not_called()
            self.executor.nullable_frame.return_value = frame
            task._click_band(band, 42)
            task.click.assert_called_once_with(band)
