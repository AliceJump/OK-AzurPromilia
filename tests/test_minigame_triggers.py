"""Exercise the automatic entry points with real frames and simulated input."""

import threading
import unittest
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
from src.tasks.onetime.treasure_unlock_task import TreasureUnlockTask
from src.tasks.trigger.minigame_tasks import AutoJengaTriggerTask, AutoRhythmTriggerTask, TreasureUnlockTriggerTask

FIXTURES = Path(__file__).parent / "fixtures"
TREASURE_FRAME = FIXTURES.parents[1] / "ok_templates" / "screenshot_20260917_232643.png"
JENGA = "jenga/new_hud.png"
RHYTHM = "rhythm/blue_red.png"
WORLD = "rhythm/world.png"
TASK_SCENES = (
    (AutoJengaTriggerTask, JENGA, "jenga/forest_jp_retry.png"),
    (AutoRhythmTriggerTask, RHYTHM, "rhythm/hit_effect.png"),
)


def screenshot(name):
    return cv2.imread(str(FIXTURES / name))


class TestMinigameTriggers(unittest.TestCase):
    def setUp(self):
        self.executor = MagicMock(paused=False, exclusive_owner=None, exit_event=threading.Event())
        self.executor.device_manager.hwnd_window = SimpleNamespace(hwnd=42)
        self.app = SimpleNamespace(tr=str, debug=False, locale="zh_CN")

    def task_for(self, task_class):
        task = task_class(self.executor, self.app)
        task.config = dict(task.default_config)
        task.enable()
        task.ensure_in_front = Mock()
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
        return self.task_for(TreasureUnlockTriggerTask), frame

    def test_registered_switches_persist_separately_from_manual_tasks(self):
        def load_tasks():
            TaskManager(self.executor, self.app,
                        onetime_tasks=config["onetime_tasks"], trigger_tasks=config["trigger_tasks"])
            return {type(task).__name__: task for task in self.executor.trigger_tasks + self.executor.onetime_tasks}

        with (
            TemporaryDirectory() as folder,
            patch.object(Config, "config_folder", folder),
            patch.object(og, "config", {}),
        ):
            tasks = load_tasks()
            manual = tasks["AutoRhythmTask"]
            manual.config["输入延迟 (ms)"] = 83
            self.assertIn(manual, self.executor.onetime_tasks)
            self.assertIn(tasks["AutoJengaTask"], self.executor.onetime_tasks)
            self.assertIn(tasks["TreasureUnlockTask"], self.executor.onetime_tasks)
            for task_class in (AutoJengaTriggerTask, AutoRhythmTriggerTask, TreasureUnlockTriggerTask):
                task = tasks[task_class.__name__]
                self.assertIn(task, self.executor.trigger_tasks)
                self.assertIsInstance(task, TriggerTask)
                self.assertFalse(task.enabled)
                task.enable()

            tasks = load_tasks()
            self.assertTrue(tasks["AutoJengaTriggerTask"].enabled)
            self.assertTrue(tasks["AutoRhythmTriggerTask"].enabled)
            self.assertTrue(tasks["TreasureUnlockTriggerTask"].enabled)
            self.assertEqual(tasks["AutoRhythmTriggerTask"].config["输入延迟 (ms)"], 50)
            self.assertEqual(tasks["AutoRhythmTask"].config["输入延迟 (ms)"], 83)
            tasks["AutoJengaTriggerTask"].disable()
            self.assertFalse(load_tasks()["AutoJengaTriggerTask"].enabled)

    @patch("win32gui.GetForegroundWindow", return_value=42)
    def test_polls_the_matching_gameplay_screen_only(self, foreground):
        for task_class, active, retry in TASK_SCENES:
            with self.subTest(task=task_class.__name__):
                task = self.task_for(task_class)
                task._play_minigame = Mock(return_value=None)
                for name in (WORLD, "jenga/complete.png", RHYTHM if active == JENGA else JENGA):
                    self.executor.nullable_frame.return_value = screenshot(name)
                    task.run()
                self.executor.nullable_frame.return_value = None
                task.run()
                task._play_minigame.assert_not_called()
                for name in (active, retry):
                    self.executor.nullable_frame.return_value = screenshot(name)
                    self.assertIsNone(task.run())
                self.assertEqual(task._play_minigame.call_args_list, [call(42), call(42)])
                task.ensure_in_front.assert_not_called()

    @patch("win32gui.GetForegroundWindow")
    def test_absent_or_changed_foreground_never_starts_playback(self, foreground):
        for task_class, active, _ in TASK_SCENES:
            with self.subTest(task=task_class.__name__):
                task = self.task_for(task_class)
                task._play_minigame = Mock()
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
                task._play_minigame.assert_not_called()
                task.ensure_in_front.assert_not_called()

    @patch("win32gui.GetForegroundWindow", return_value=42)
    def test_frozen_frame_yields_until_motion_and_capture_failure_can_retry(self, foreground):
        for task_class, active, resumed in TASK_SCENES:
            with self.subTest(task=task_class.__name__):
                task = self.task_for(task_class)
                frame = screenshot(active)
                frozen_sample = task._active_sample(frame).copy()
                task._play_minigame = Mock(side_effect=[frozen_sample, CaptureException("lost capture"), None])
                self.executor.nullable_frame.return_value = frame
                task.run()
                self.executor.nullable_frame.return_value = frame.copy()
                task.run()
                task._play_minigame.assert_called_once_with(42)

                self.executor.nullable_frame.return_value = screenshot(resumed)
                task.run()
                self.assertTrue(task.enabled)
                task.run()
                self.assertEqual(task._play_minigame.call_count, 3)

    @patch("src.tasks.onetime.auto_jenga_task.JengaPlayer")
    @patch("win32gui.GetForegroundWindow", return_value=42)
    def test_jenga_runs_the_drop_and_stops_at_completion(self, foreground, player_type):
        task = self.task_for(AutoJengaTriggerTask)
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

    @patch("src.tasks.onetime.auto_rhythm_task.threading.Thread")
    @patch("src.tasks.onetime.auto_rhythm_task.RhythmPlayer")
    @patch("win32gui.GetForegroundWindow", return_value=42)
    def test_rhythm_dispatch_releases_held_key_if_focus_changes(self, foreground, player_type, watcher):
        task = self.task_for(AutoRhythmTriggerTask)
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
        with patch.object(TreasureUnlockTask, "run", side_effect=TimeoutError) as play:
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

        def play(running_task):
            band = running_task._detector().find(frame, running_task._roi())[0]
            foreground.return_value = 99
            running_task._click_band(band)
            running_task.click.assert_not_called()
            foreground.return_value = 42
            running_task._click_band(band)
            running_task.click.assert_called_once_with(band)

        with (
            patch.object(TreasureUnlockTask, "run", side_effect=play) as run,
            patch.object(task, "wait_expectation", return_value=False),
        ):
            task.run()
        run.assert_called_once_with(task)
