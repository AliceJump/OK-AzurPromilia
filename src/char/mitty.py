from src.char.base_char import BaseChar, SwitchPriority


class Mitty(BaseChar):
    display_name = "米蒂"
    # 蓄力至 3 段才会产生雷印记，按实机攻速可微调此按住时长（单位：秒）
    HOLD_ATTACK_TIME = 1.4
    HOLD_SETTLE_TIME = 0.25

    def get_switch_priority(self, current_char: BaseChar | None = None) -> int:
        """让其他先手辅助（如米砂）先行动，米蒂再上场蓄力叠雷印记并把离场技留给主 C。"""
        ready = self.combat.allies_acted_since(self, self.last_perform_end, predicate=lambda ally: not ally.defer_opening)
        return SwitchPriority.NORMAL if ready else SwitchPriority.LOW

    def do_perform(self) -> None:
        # 先 E/Q + 按住普攻蓄力 3 段叠加雷印记，再开 R 给全队超限会心，最后切人触发离场技
        self.cast_skill("e")
        self.cast_skill("q")
        self.hold_attack(self.HOLD_ATTACK_TIME, settle=self.HOLD_SETTLE_TIME)
        self.cast_skill("r")
