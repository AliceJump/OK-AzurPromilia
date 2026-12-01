from src.char.base_char import BaseChar


class Metsa(BaseChar):
    display_name = "米砂"
    HEAVY_DOWN_TIME = 0.65
    HEAVY_SETTLE_TIME = 0.35

    def do_perform(self) -> None:
        # 顺序与 BaseChar.cast_rotation() 一致：R(回血+风印记) -> E(聚怪+减防) -> Q(奇波技)
        self.cast_rotation()
        self.hold_attack(self.HEAVY_DOWN_TIME, settle=self.HEAVY_SETTLE_TIME)
