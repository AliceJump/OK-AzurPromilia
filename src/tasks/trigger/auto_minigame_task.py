"""按启用开关识别前台的小游戏，并交给对应玩法处理。"""

import threading

from ok import CaptureException, TriggerTask

from src.core.base_game_task import BaseGameTask
from src.core.config_migration import migrate_minigame_config
from src.core.game_window import matches_window_sample
from src.icons import Icons
from src.tasks.trigger.auto_jenga_task import JengaGameplayMixin
from src.tasks.trigger.auto_rhythm_task import RhythmGameplayMixin
from src.tasks.trigger.treasure_unlock_task import TreasureUnlockGameplayMixin


class AutoMinigameTask(JengaGameplayMixin, RhythmGameplayMixin, TreasureUnlockGameplayMixin, BaseGameTask, TriggerTask):
    games = ("祖赞卡之梯", "音游", "宝箱开锁")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = self.tr("自动小游戏")
        self.description = self.tr("检测到已启用的小游戏时，自动完成祖赞卡之梯、音游或宝箱开锁。")
        self.icon = Icons.Trigger
        self.trigger_interval = 0.1
        self.default_config.update(dict.fromkeys(self.games, False))
        self.config_type.update({
            "音游": {"sub_configs": {True: ["输入延迟 (ms)"]}},
            "宝箱开锁": {"sub_configs": {True: ["画调试框"]}},
        })
        self._active_game = None
        self._last_game = None
        self._stalled_frame = None
        self._destroyed = False
        self._key_lock = threading.RLock()
        self._init_jenga()
        self._init_rhythm()
        self._init_treasure()

    def load_config(self):
        migrate_minigame_config()
        super().load_config()

    def _can_input(self, hwnd):
        return (not self._destroyed
                and (self._active_game is None or self.config[self._active_game])
                and self.can_input_in_foreground(hwnd))

    def run(self):
        if not any(self.config[game] for game in self.games):
            self._stalled_frame = None
            return
        hwnd = getattr(self.hwnd, "hwnd", None)
        try:
            frame = self.executor.nullable_frame()
            if frame is None or not self._can_input(hwnd):
                return
            if self.config["祖赞卡之梯"] and self._jenga_detector.is_active(frame):
                game, sample, play = "祖赞卡之梯", frame[::8, ::8, :3], self._place_totems
            elif self.config["音游"] and self._rhythm_detector.is_active(frame):
                game, sample, play = "音游", self._rhythm_detector.track_band(frame), self._play_song
            elif self.config["宝箱开锁"] and self._lock_visible(frame):
                game, sample, play = "宝箱开锁", self._track_sample(frame), self._unlock_chest
            else:
                self._stalled_frame = None
                return
            # 不同玩法使用不同的画面区域判断卡帧，只比较同一玩法上次留下的样本。
            if self._last_game == game and matches_window_sample(self._stalled_frame, hwnd, sample):
                return
            self._last_game = self._active_game = game
            self._stalled_frame = None
            if self._can_input(hwnd):
                play(hwnd)
        except CaptureException as error:
            self.logger.warning(f"Capture interrupted: {error}")
        finally:
            self._active_game = None

    def _release_game_keys(self):
        try:
            self._release_key()
        finally:
            self._release_keys()

    def disable(self):
        self._session_generation += 1
        self._cancel.set()
        try:
            super().disable()
        finally:
            self._release_game_keys()

    def on_destroy(self):
        self._destroyed = True
        self._cancel.set()
        try:
            self._release_game_keys()
        finally:
            super().on_destroy()
