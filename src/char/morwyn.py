from src.char.base_char import BaseChar, SwitchPriority


class Morwyn(BaseChar):
    display_name = "末音"
    defer_opening = True

    POST_SKILL_DELAY = 0.35
    POST_BURST_DELAY = 0.45

    def get_switch_priority(self, current_char: BaseChar | None = None) -> int:
        """队友各完成一次行动后轮到末音，下一轮从她这次行动结束重新计起。"""
        return (SwitchPriority.HIGH if self.combat.allies_acted_since(self, self.last_perform_end)
                else SwitchPriority.LOW)

    def do_perform(self) -> None:
        # 入场触发星携技的同时施放奇波技 Q
        self.cast_skill("q")
        if self.skill_ready("r"):
            self._perform_burst_rotation()
        else:
            self._perform_sustain_rotation()

    def _perform_burst_rotation(self) -> None:
        """有大招爆发轴：Q -> A*3 -> E -> A*3 -> R(重置1层E) -> E -> A*3。"""
        if not self.normal_attack(3):
            return
        if self.cast_skill_once("e", settle=self.POST_SKILL_DELAY).sent and not self.normal_attack(3):
            return
        if self.cast_skill("r"):
            if not self.wait_action(self.POST_BURST_DELAY):
                return
            if self.cast_skill_once("e", settle=self.POST_SKILL_DELAY).sent:
                self.normal_attack(3)

    def _perform_sustain_rotation(self) -> None:
        """无大招续航轴：Q -> A*2 -> (E -> A*2)*2 -> A*5。"""
        if not self.normal_attack(2):
            return
        for _ in range(2):
            if self.cast_skill_once("e", settle=self.POST_SKILL_DELAY).sent and not self.normal_attack(2):
                return
        self.normal_attack(5)
