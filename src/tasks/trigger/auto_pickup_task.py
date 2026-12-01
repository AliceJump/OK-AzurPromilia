"""识别选中行的交互图标，按设置拾取、挖矿或砍树。"""

import re
import unicodedata
from functools import lru_cache

from ok import Box, Logger, TriggerTask

from src.core.base_game_task import BaseGameTask
from src.core.config_migration import migrate_collection_switches
from src.data.feature_list import FeatureList
from src.icons import Icons

logger = Logger.get_logger(__name__)

COLLECT_KEY = "f"
COLLECT_AFTER_SLEEP = 0.1
COLLECT_TIMEOUT = 10.0
COLLECTION_ICONS = (
    ("拾取", FeatureList.interact_collect),
    ("挖矿", FeatureList.interact_mining),
    ("砍树", FeatureList.interact_logging),
)

# 先匹配完整的正则语法单元，保留其中的标点。
_RULE_TOKENS = re.compile(
    r"\\."                         # 转义字符
    r"|\[\^?\]?(?:\\.|[^\]\\])*\]"  # 字符组
    r"|\{[0-9]*,[0-9]*\}"          # 重复次数
    r"|\(\?#(?:\\.|[^)\\])*\)"     # 正则注释
    r"|(?P<opening>\()|(?P<closing>\))|(?P<comma>[,，、､﹐﹑،])"
)


def _split_blacklist_rules(text: str):
    for line in text.splitlines():
        depth = 0
        start = 0
        for token in _RULE_TOKENS.finditer(line):
            if token.lastgroup == "opening":
                depth += 1
            elif token.lastgroup == "closing":
                depth -= 1
            elif token.lastgroup == "comma" and depth == 0:
                yield line[start:token.start()].strip()
                start = token.end()
        yield line[start:].strip()


@lru_cache(maxsize=8)
def _blacklist_patterns(text: str) -> tuple[re.Pattern, ...] | None:
    try:
        return tuple(re.compile(rule) for rule in _split_blacklist_rules(text) if rule)
    except (re.error, OverflowError, RecursionError) as error:
        logger.warning(f"收集黑名单正则无效：{error}")
        return None


class AutoPickupTask(BaseGameTask, TriggerTask):
    """确认当前选中的是采集行后按 F。"""

    view_config_while_running = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = self.tr("自动收集")
        self.description = self.tr("按已启用的类别自动拾取、挖矿或砍树。")
        self.icon = Icons.Trigger
        self.default_config.update({"挖矿": False, "砍树": False, "拾取": True})
        for key in ("挖矿黑名单", "砍树黑名单", "拾取黑名单"):
            self.default_config[key] = ""
            self.config_type[key] = {"type": "text_edit", "collapsible": True}
            self.config_description[key] = self.tr(
                "用换行、逗号或顿号分隔正则表达式。名称匹配任一规则时跳过。规则无效或名称识别不清时跳过当前目标。"
            )

    def load_config(self):
        migrate_collection_switches()
        super().load_config()

    def _match_collection(self, frame, icon_box, name_box, feature, rules: str) -> bool | None:
        """没有匹配此图标时继续尝试下一类；匹配时返回当前行是否允许收集。"""
        if not self.feature_exists(feature):
            return None
        icon = self.find_one(feature, box=icon_box, frame=frame, use_gray_scale=feature != FeatureList.interact_collect)
        if icon is None:
            return None
        patterns = _blacklist_patterns(rules)
        if patterns is None:
            return False
        if feature == FeatureList.interact_collect:
            built_in = self.lang.resource_gathering.blocked_label
            if built_in is None:
                return False
            patterns = (built_in, *patterns)
        if not patterns:
            return True
        names = self.ocr(box=name_box, frame=frame, threshold=0.25, target_height=2160)
        if len(names) != 1 or names[0].confidence < 0.80:
            return False
        name = unicodedata.normalize("NFKC", names[0].name).strip()
        compact = "".join(name.split())
        return bool(name) and not any(pattern.search(name) or pattern.search(compact) for pattern in patterns)

    def _can_collect(self, frame) -> bool:
        if frame is None or not self.feature_exists(FeatureList.interact_collect_key):
            return False
        enabled = [(option, feature) for option, feature in COLLECTION_ICONS if self.config[option]]
        if not enabled:
            return False
        # F 随选中行移动，同名资源也只检查 F 所在行。
        scale = frame.shape[0] / 1080
        keys = self.find_feature(
            FeatureList.interact_collect_key, box=Box(1075 * scale, 545 * scale, 35 * scale, 335 * scale),
            frame=frame, use_gray_scale=True, limit=2,
        )
        if len(keys) != 1:
            return False
        x, y = keys[0].center()
        icon_box = Box(x + 57 * scale, y - 22 * scale, 45 * scale, 44 * scale)
        name_box = Box(x + 104 * scale, y - 20 * scale, 285 * scale, 40 * scale)
        for option, feature in enabled:
            allowed = self._match_collection(frame, icon_box, name_box, feature, self.config[f"{option}黑名单"])
            if allowed is not None:
                return allowed
        return False

    def handle_collect(self):
        """持续按 F，直到选中的交互不再是采集。"""
        self.send_key(COLLECT_KEY, after_sleep=COLLECT_AFTER_SLEEP)
        for frame in self.loop(COLLECT_TIMEOUT, raise_if_time_out=False):
            if not self._can_collect(frame):
                break
            self.send_key(COLLECT_KEY, after_sleep=COLLECT_AFTER_SLEEP)

    def run(self):
        if self._can_collect(self.frame):
            logger.info("检测到可收集目标，开始自动收集")
            self.handle_collect()
            return True
