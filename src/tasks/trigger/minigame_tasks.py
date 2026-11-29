"""Foreground-only automatic entry points for minigames."""

import numpy as np
import win32gui
from ok import CaptureException, TriggerTask
from ok.util.logger import Logger

from src.icons import Icons
from src.tasks.onetime.auto_jenga_task import AutoJengaTask
from src.tasks.onetime.auto_rhythm_task import AutoRhythmTask
from src.tasks.onetime.treasure_unlock_task import TreasureUnlockTask

logger = Logger.get_logger(__name__)


class _MinigameTrigger:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.description = self.tr("开启后，手动进入对应小游戏即可自动接管。")
        self.icon = Icons.Trigger
        self.trigger_interval = 0.1
        self._stalled_frame = None

    def _is_ready(self, hwnd):
        executor = self.executor
        return (
            self.enabled
            and not executor.paused
            and executor.exclusive_owner is None
            and not executor.exit_event.is_set()
            and executor.interaction is not None
            and hwnd
            and getattr(self.hwnd, "hwnd", None) == hwnd
            and win32gui.GetForegroundWindow() == hwnd
        )

    def run(self):
        hwnd = getattr(self.hwnd, "hwnd", None)
        if not self._is_ready(hwnd):
            return
        frame = self.executor.nullable_frame()
        if frame is None:
            return
        try:
            sample = self._active_sample(frame)
            if sample is None:
                self._stalled_frame = None
                return
            # Wait for motion or a different scene after playback sees a frozen frame.
            if self._stalled_frame is not None:
                stalled_hwnd, stalled_sample = self._stalled_frame
                if stalled_hwnd == hwnd and np.array_equal(stalled_sample, sample):
                    return
            if not self._is_ready(hwnd):
                return
            self._stalled_frame = None
            stalled_sample = self._play_minigame(hwnd)
            if stalled_sample is not None:
                self._stalled_frame = (hwnd, stalled_sample)
        except CaptureException as error:
            logger.warning(f"Minigame capture interrupted: {error}")


class AutoJengaTriggerTask(_MinigameTrigger, AutoJengaTask, TriggerTask):
    def _active_sample(self, frame):
        if self._jenga_detector.is_active(frame):
            return frame[::8, ::8, :3]


class AutoRhythmTriggerTask(_MinigameTrigger, AutoRhythmTask, TriggerTask):
    def _active_sample(self, frame):
        if self._rhythm_detector.is_active(frame):
            return self._rhythm_detector.track_band(frame)


class TreasureUnlockTriggerTask(_MinigameTrigger, TreasureUnlockTask, TriggerTask):
    def _active_sample(self, frame):
        if not self._find_treasure_icon(frame):
            return
        self._reset_detection_cache()
        if self._find_treasure_key(frame) and self._detector().find(frame, self._roi()):
            return self._track_sample(frame)

    def _track_sample(self, frame):
        return self._key_box().crop_frame(frame)[::4, ::4, :3]

    def _play_minigame(self, hwnd):
        self._trigger_hwnd = hwnd
        try:
            TreasureUnlockTask.run(self)
        except TimeoutError:
            logger.warning("Treasure unlock attempt timed out")
        finally:
            self._trigger_hwnd = None
        frame = self.executor.nullable_frame()
        if frame is not None and self._is_ready(hwnd):
            return self._track_sample(frame).copy()

    def _step(self, frame):
        if not self._is_ready(self._trigger_hwnd):
            self._reset()
            return
        # Recheck the entry conditions on the fresh frame used to start calibration.
        if self._state == self.WAIT_TREASURE and self._active_sample(frame) is None:
            return
        super()._step(frame)

    def _click_band(self, band):
        frame = self.executor.nullable_frame()
        if frame is not None and self._find_treasure_icon(frame) and self._is_ready(self._trigger_hwnd):
            super()._click_band(band)
