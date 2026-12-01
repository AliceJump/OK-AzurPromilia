from __future__ import annotations

from enum import Enum, IntEnum
from math import isfinite
from typing import TYPE_CHECKING

from ok import Logger

from src.image.combat_hud import skill_ready

if TYPE_CHECKING:
    from src.combat.combat import Combat
    from src.combat.combat_state import CombatState
    from src.core.base_game_task import BaseGameTask


class SwitchPriority(IntEnum):
    """默认调度器的切人优先级，可用 HIGH + 1 等数值细调。"""

    NO = 0
    LOW = 100
    NORMAL = 200
    HIGH = 300
    MUST = 400


class SkillCastResult(Enum):
    NOT_SENT = "not_sent"
    SENT = "sent"
    CONFIRMED = "confirmed"

    @property
    def sent(self) -> bool:
        return self is not SkillCastResult.NOT_SENT

    def __bool__(self) -> bool:
        return self.sent


class BaseChar:
    """角色的身份和专属动作。战斗信息从所属 Combat 的共享状态读取。"""

    display_name = "默认"
    defer_opening = False
    ATTACK_DOWN_TIME = 0.045
    ATTACK_INTERVAL = 0.28

    def __init__(
        self,
        combat: Combat,
        index: int,
        char_name: str | None = None,
        confidence: float = 1.0,
    ) -> None:
        self.combat = combat
        self.index = index
        self.char_name = char_name or self.__class__.__name__
        self.confidence = float(confidence)
        self.logger = Logger.get_logger(self.name)

    @property
    def task(self) -> BaseGameTask:
        return self.combat.task

    @property
    def state(self) -> CombatState:
        return self.combat.state

    @property
    def is_current_char(self) -> bool:
        return self.combat.get_current_char() is self

    @property
    def last_switch_time(self) -> float:
        return self.combat.slot_state(self).last_switch_time

    @property
    def last_switch_in_time(self) -> float:
        return self.combat.slot_state(self).last_switch_in_time

    @property
    def last_perform(self) -> float:
        return self.combat.slot_state(self).last_perform

    @property
    def last_perform_end(self) -> float:
        return self.combat.slot_state(self).last_perform_end

    @property
    def name(self) -> str:
        return self.__class__.__name__

    def __repr__(self) -> str:
        return self.name

    def __str__(self) -> str:
        return self.name

    def __eq__(self, other: object) -> bool:
        if isinstance(other, BaseChar):
            return self.char_name == other.char_name and self.name == other.name and self.index == other.index
        return False

    def perform(self) -> None:
        """记录行动起点，仍在场且完整执行专属动作时再记录终点。"""
        self.combat.record_perform(self)
        self.do_perform()
        if self.state.active and self.is_current_char:
            self.combat.slot_state(self).last_perform_end = self.task.active_time()
        self.logger.debug(f"perform finished char={self.name} index={self.index}")

    def do_perform(self) -> None:
        """用完本轮可用的技能后交回调度器。"""
        self.cast_rotation()

    def action_frames(self, time_out: float):
        """只在本角色的 HUD 可见时交付新帧。手动换人或脱战即可中断动作。"""
        for frame in self.task.loop(time_out=time_out, raise_if_time_out=False):
            self.check_combat()
            observed = self.combat.update_state(frame)
            if not self.is_current_char or not self.state.active:
                return
            if observed is self and not self.combat.handle_frame_action():
                yield frame
            self.sleep(0.06)

    def wait_action(self, duration: float = 0.0) -> bool:
        """等到时长已过且仍可输入的第一帧。零时长也会确认出战角色。"""
        if duration < 0 or not isfinite(duration):
            raise ValueError("duration must be finite and nonnegative")
        until = self.task.active_time() + duration
        for _ in self.action_frames(duration + 1.0):
            if self.task.active_time() >= until:
                return True
        return False

    def skill_ready(self, key: str, *, frame=None) -> bool:
        """查询 R/E/Q。传入现有画面时只读取该帧，不会推进全队的识别状态。"""
        if key not in ("r", "e", "q"):
            raise ValueError(f"Unknown skill: {key}")
        if frame is not None:
            visible, index, count = self.combat.team_manager.team_state(frame)
            return (self.state.active and visible and 0 <= index < count == len(self.combat.chars)
                    and index == self.index and self.combat.chars[index] is self and skill_ready(frame, key))
        for frame in self.action_frames(1.0):
            return skill_ready(frame, key)
        return False

    def cast_skill_once(self, key: str, *, settle: float = 0.35) -> SkillCastResult:
        """最多发一次键。剩余充能使图标持续就绪时，只报告已发键。"""
        if key not in ("r", "e", "q") or not isfinite(settle) or settle < 0:
            raise ValueError("Expected r/e/q and a finite nonnegative settle time")
        for frame in self.action_frames(1.0):
            if not self.skill_ready(key, frame=frame) or self.task.send_key(key) is False:
                return SkillCastResult.NOT_SENT
            break
        else:
            return SkillCastResult.NOT_SENT
        until = self.task.active_time() + settle
        result = SkillCastResult.SENT
        for frame in self.action_frames(settle + 1.0):
            if not self.skill_ready(key, frame=frame):
                result = SkillCastResult.CONFIRMED
            if self.task.active_time() >= until:
                break
        return result

    def cast_skill(self, key: str) -> bool:
        """在前一段演出结束后施放，读到充能环熄灭或冷却数字才确认成功。"""
        last_press = None
        for frame in self.action_frames(5.0):
            if not self.skill_ready(key, frame=frame):
                return last_press is not None
            now = self.task.active_time()
            if last_press is None or now - last_press >= 0.22:
                self.task.send_key(key)
                last_press = now
        return False

    def cast_rotation(self) -> bool:
        burst_cast = self.cast_skill("r")
        self.cast_skill("e")
        self.cast_skill("q")
        return burst_cast

    def normal_attack(self, count: int = 1, *, interval: float | None = None, down_time: float | None = None) -> bool:
        """按角色的攻击间隔发出指定段数，并等完末段的衔接窗口。"""
        interval = self.ATTACK_INTERVAL if interval is None else interval
        down_time = self.ATTACK_DOWN_TIME if down_time is None else down_time
        if not isinstance(count, int) or count < 0 or any(t < 0 or not isfinite(t) for t in (interval, down_time)):
            raise ValueError("Expected a nonnegative attack count and finite nonnegative timings")
        if not count:
            return True
        next_attack = self.task.active_time()
        for _ in self.action_frames(count * (interval + down_time) + 2.0):
            if self.task.active_time() < next_attack:
                continue
            if self.task.click(down_time=down_time) is False:
                return False
            count -= 1
            if not count:
                return not interval or self.wait_action(interval)
            next_attack = self.task.active_time() + interval
        return False

    def hold_attack(self, duration: float, *, settle: float = 0.0) -> bool:
        """保持左键，失去当前角色、破盾抢占或任务中断时在原来的输入设备上松开。"""
        if any(t < 0 or not isfinite(t) for t in (duration, settle)):
            raise ValueError("Hold and settle times must be finite and nonnegative")
        if not self.wait_action():
            return False
        interaction = self.task.executor.interaction
        try:
            interaction.mouse_down(key="left")
            for frame in self.task.loop(time_out=duration, raise_if_time_out=False):
                self.check_combat()
                if (self.task.executor.interaction is not interaction or not self.state.active
                        or self.combat.update_state(frame) is not self or self.combat.handle_frame_action()):
                    return False
        finally:
            interaction.mouse_up(key="left")
        return not settle or self.wait_action(settle)

    def dodge(self) -> bool:
        return self.wait_action() and self.task.send_key("lshift", down_time=0.08) is not False

    def jump(self) -> bool:
        return self.wait_action() and self.task.send_key("space", down_time=0.08) is not False

    def block(self) -> bool:
        return self.wait_action() and self.task.click(key="right", down_time=0.08) is not False

    def sleep(self, sec: float, check_combat: bool = True) -> None:
        self.combat.sleep(sec, check_combat=check_combat)

    def check_combat(self) -> None:
        self.combat.check_combat()

    def add_freeze_duration(self, start: float, duration: float = -1.0, freeze_time: float = 0.1) -> None:
        self.combat.add_freeze_duration(start, duration=duration, freeze_time=freeze_time)

    def time_elapsed_accounting_for_freeze(self, start: float) -> float:
        return self.combat.time_elapsed_accounting_for_freeze(start)

    def on_combat_end(self, chars: list[BaseChar]) -> None:
        """战斗正常结束时，当前出战角色可以在共享状态清理前执行收尾动作。"""

    def skip_combat_check(self) -> bool:
        return False

    def get_switch_priority(self, current_char: BaseChar | None = None) -> int:
        return SwitchPriority.NORMAL

    def wait_switch(self) -> bool:
        """返回 True 表示当前暂缓向该角色发送切入按键。"""
        return False
