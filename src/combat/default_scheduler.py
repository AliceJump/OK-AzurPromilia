from __future__ import annotations

from typing import TYPE_CHECKING

from src.char.base_char import SwitchPriority
from src.combat.base_scheduler import BaseScheduler

if TYPE_CHECKING:
    from src.char.base_char import BaseChar
    from src.combat.combat import Combat


class DefaultScheduler(BaseScheduler):
    """逐帧执行角色动作与轮换，优先响应首领破盾提示。"""

    def __init__(self, combat: Combat) -> None:
        super().__init__(combat)
        self._opening = True
        self._last_break_press = -float("inf")

    def run(self) -> None:
        previous = self.combat.frame_action
        self.combat.frame_action = self.try_break_shield
        try:
            for _ in self.combat.frames():
                self.step()
        finally:
            self.combat.frame_action = previous

    def try_break_shield(self) -> bool:
        if not self.combat.state.boss.can_break_shield:
            return False
        # 按键后提示会短暂保留；若第一次输入被技能动作挡住，仍可在窗口内重试。
        now = self.combat.task.active_time()
        if now - self._last_break_press >= 0.35:
            self._last_break_press = now
            self.combat.task.send_key("f")
        return True

    def step(self) -> None:
        combat = self.combat
        current = combat.get_current_char()
        if current is None:
            combat.raise_not_in_combat("cannot find current char")
        if self._opening:
            self._opening = False
            opener = self.choose_opener(current)
            if opener is not current:
                combat.switch_to(opener)
                return
        current.perform()
        if not combat.state.active or combat.get_current_char() is not current:
            return
        target = self.choose_switch_target(current)
        if target is None:
            combat.sleep(0.1)
        else:
            combat.switch_to(target)

    def choose_opener(self, current: BaseChar) -> BaseChar:
        """只在本场第一次行动前选首发；固定配队可直接返回 require_char() 的结果。"""
        if current.defer_opening:
            target = self.choose_switch_target(current)
            if target is not None and not target.defer_opening:
                return target
        return current

    def choose_switch_target(self, current: BaseChar) -> BaseChar | None:
        """优先级最高的一组中优先选冷却已结束、最久未上场的角色，平局按槽位。"""
        candidates = []
        for char in self.combat.chars:
            if char is current:
                continue
            priority = char.get_switch_priority(current_char=current)
            if priority > SwitchPriority.NO:
                rank = (-priority, self.combat.on_switch_cooldown(char), char.last_switch_in_time, char.index)
                candidates.append((rank, char))
        return min(candidates, key=lambda candidate: candidate[0])[1] if candidates else None
