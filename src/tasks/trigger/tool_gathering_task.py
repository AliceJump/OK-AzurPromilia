"""启用后，在选中资源交互行时单次发送 F。"""

from weakref import ref

from ok import Box, Logger, TriggerTask

from src.core.base_game_task import BaseGameTask
from src.data.feature_list import FeatureList
from src.data.page import page_main
from src.icons import Icons
from src.image.gathering_detector import GatheringTool, detect_gathering_tool
from src.tasks.trigger.auto_pickup_task import COLLECT_KEY

logger = Logger.get_logger(__name__)

# 1920x1080 参考坐标。F 可随选中行下移，内容区相对 F 提示的位置固定。
KEY_REGION = (1075, 545, 35, 335)
ICON_REGION = (57, -22, 45, 44)
NAME_REGION = (104, -20, 285, 40)


def _scaled_box(region, scale, *, origin_x=0, origin_y=0) -> Box:
    x, y, width, height = region
    return Box(origin_x + x * scale, origin_y + y * scale, width * scale, height * scale)


class _ToolGatheringTask(BaseGameTask, TriggerTask):
    tool: GatheringTool

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = Icons.Trigger
        self.trigger_interval = 0.10
        self._last_frame = None
        self._candidate = None
        self._acted_on = None
        self._absent_frames = 0

    def _read_name(self, frame, name_region: Box) -> str | None:
        blocked = self.lang.resource_gathering.blocked_label
        if blocked is None:
            return None
        names = self.ocr(box=name_region, frame=frame, threshold=0.25, target_height=2160)
        if len(names) != 1 or names[0].confidence < 0.80:
            return None
        name = " ".join(names[0].name.split())
        compact_name = name.replace(" ", "")
        if not any(character.isalpha() for character in name) or blocked.search(name) or blocked.search(compact_name):
            return None
        return name

    def run(self):
        frame = self.frame
        if frame is None:
            self._candidate = None
            self._absent_frames = 0
            return False
        if self._last_frame is not None and frame is self._last_frame():
            return False
        self._last_frame = ref(frame)

        if not self.feature_exists(FeatureList.interact_collect_key):
            self._candidate = None
            self._absent_frames = 0
            return False

        scale = frame.shape[0] / 1080
        keys = self.find_feature(
            FeatureList.interact_collect_key, box=_scaled_box(KEY_REGION, scale),
            frame=frame, use_gray_scale=True, limit=2,
        )
        if not keys and self._acted_on is None:
            self._candidate = None
            return False
        if self.find_one(page_main.check_feature, frame=frame, **page_main.check_kwargs) is None:
            self._candidate = None
            self._absent_frames = 0
            return False

        if len(keys) != 1:
            self._candidate = None
            self._absent_frames = 0 if keys else self._absent_frames + 1
            if self._absent_frames >= 2:
                self._acted_on = None
            return False

        self._absent_frames = 0
        key_x, key_y = keys[0].center()
        icon_region = _scaled_box(ICON_REGION, scale, origin_x=key_x, origin_y=key_y)
        icon = icon_region.crop_frame(frame)
        if detect_gathering_tool(icon) != self.tool:
            self._candidate = None
            return False

        name_region = _scaled_box(NAME_REGION, scale, origin_x=key_x, origin_y=key_y)
        name = self._read_name(frame, name_region)
        if name is None:
            self._candidate = None
            return False

        # 以交互列表行和名称稳定地标记选中项，容忍模板中心在同一行内的小幅抖动。
        row = round((key_y / scale - 570) / 54)
        prompt = (row, name.replace(" ", "").casefold())
        if prompt != self._candidate:
            self._candidate = prompt
            return False
        if prompt == self._acted_on or not self.send_key(COLLECT_KEY):
            return False

        self._acted_on = prompt
        logger.info(f"{self.name} - {name}")
        return True


class AutoMiningTask(_ToolGatheringTask):
    tool = GatheringTool.MINING

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "自动挖矿"
        self.description = "确认选中了可挖矿的资源后按一次 F，等待交互提示变化。"


class AutoLoggingTask(_ToolGatheringTask):
    tool = GatheringTool.LOGGING

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "自动砍树"
        self.description = "确认选中了可砍伐的树木后按一次 F，等待交互提示变化。"
