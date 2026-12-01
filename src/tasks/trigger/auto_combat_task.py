from ok import TriggerTask

from src.combat import META, Combat
from src.core.base_game_task import BaseGameTask
from src.icons import Icons


class AutoCombatTask(BaseGameTask, TriggerTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = self.tr("自动战斗")
        self.description = self.tr("检测到进入战斗时自动战斗。")
        self.icon = Icons.Trigger
        self.combat = Combat(self, META)

    def run(self):
        self.combat.combat_once(raise_if_not_found=False)
