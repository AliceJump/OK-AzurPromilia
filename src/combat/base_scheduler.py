from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.combat.combat import Combat


class BaseScheduler(ABC):
    """一场战斗的调度器，队伍就绪后由 Combat 创建并调用。"""

    _dispatched: bool = False

    def __init__(self, combat: Combat) -> None:
        self.combat = combat

    @abstractmethod
    def run(self) -> None:
        """执行本场调度，返回后由 Combat 收尾。"""
        raise NotImplementedError("Inherit DefaultScheduler to use the default combat loop")
