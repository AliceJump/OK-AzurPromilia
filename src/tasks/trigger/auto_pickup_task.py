"""只在采集图标与 F 提示处于同一行时自动拾取。"""

from ok import Box, Logger, TriggerTask

from src.core.base_game_task import BaseGameTask
from src.data.feature_list import FeatureList
from src.icons import Icons

logger = Logger.get_logger(__name__)

COLLECT_KEY = "f"
COLLECT_AFTER_SLEEP = 0.1
COLLECT_TIMEOUT = 10.0


class AutoPickupTask(BaseGameTask, TriggerTask):
    """确认当前选中的是采集行后按 F。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "自动拾取"
        self.description = "检测到可拾取提示时自动连按 F，直到提示消失。"
        self.icon = Icons.Trigger

    def _can_collect(self, frame) -> bool:
        if frame is None:
            return False
        icon = self.find_one(FeatureList.interact_collect, frame=frame)
        if icon is None or not self.feature_exists(FeatureList.interact_collect_key):
            return False
        # F 显示在选中行的图标左侧，按图标大小换算搜索范围。
        key_region = Box(icon.x - 3 * icon.width, icon.y, 2 * icon.width, icon.height)
        key = self.find_one(
            FeatureList.interact_collect_key, box=key_region, frame=frame, use_gray_scale=True,
        )
        return key is not None

    def handle_collect(self):
        """持续按 F，直到选中的交互不再是采集。"""
        self.send_key(COLLECT_KEY, after_sleep=COLLECT_AFTER_SLEEP)
        for frame in self.loop(COLLECT_TIMEOUT, raise_if_time_out=False):
            if not self._can_collect(frame):
                break
            self.send_key(COLLECT_KEY, after_sleep=COLLECT_AFTER_SLEEP)

    def run(self):
        if self._can_collect(self.frame):
            logger.info("检测到可拾取目标，开始自动拾取")
            self.handle_collect()
            return True
