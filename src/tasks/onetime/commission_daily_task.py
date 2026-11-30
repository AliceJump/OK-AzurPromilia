from __future__ import annotations

from ok import CannotFindException, find_boxes_by_name

from src.combat import META, Combat
from src.core.account_override_mixin import AccountOverrideMixin
from src.core.base_game_task import BaseGameTask
from src.core.detector.ocr_detector import OcrDetector
from src.data.feature_list import FeatureList
from src.data.page import (
    Page,
    page_commission_daily_boss,
    page_commission_daily_equipment,
    page_commission_daily_material,
    page_main,
)
from src.icons import Icons
from src.image.button_detector import ButtonThresholds

# 中文名用于持久化配置，语义键对应 assets/lang/commission.json 的游戏内名称。
COMMISSION_NAME_KEYS = {
    "daily_material": {
        "银光闪闪": "silver_glimmer",
        "结晶萃取": "crystal_extraction",
        "千锤百炼": "hundredfold_tempering",
    },
    "daily_boss": {
        "无惧之战砧": "fearless_anvil",
        "凋零的挽歌": "withering_elegy",
        "温和的雷鸣": "gentle_thunder",
        "深巢梦魇": "deep_nest_nightmare",
        "林间幻梦": "forest_dream",
        "吞噬之渊": "devouring_abyss",
        "焚灼之域": "scorching_domain",
    },
    "daily_equipment": {
        "苍雷之卫": "azure_thunder_guard",
        "烈炎之佑": "blazing_flame_guard",
        "常青之庇": "evergreen_shelter",
        "湍流之守": "torrent_guard",
        "丘薮之陲": "hill_frontier",
        "长风之护": "gale_guard",
        "厚岩之盾": "stone_shield",
        "严寒之屏": "frost_barrier",
        "日月之捍": "sun_moon_guard",
        "急炽之御": "searing_guard",
    },
}
ALL_COMISSIONS = {group: list(stages) for group, stages in COMMISSION_NAME_KEYS.items()}

COMMISSION_PAGES = {
    'daily_material': page_commission_daily_material,
    'daily_boss': page_commission_daily_boss,
    'daily_equipment': page_commission_daily_equipment,
}

COMMISSION_COSTS = {
    'daily_material': 30,
    'daily_boss': 30,
    'daily_equipment': 40,
}

# 卡片名称随卡面高低错落，详情标题的高度也随界面布局变化。
COMMISSION_LABEL_BOX = (0.082, 0.52, 0.645, 0.743)
COMMISSION_TITLE_BOX = (0.681, 0.219, 0.981, 0.320)
# 副本内左上角的当前目标，下面另列的三星条件在战斗期间也会显示。
COMMISSION_OBJECTIVE_BOX = (0.012, 0.110, 0.350, 0.150)
# 两种布局中「单人挑战」都位于「多人匹配」右侧。
COMMISSION_SOLO_BOXES = ((0.863, 0.716, 0.953, 0.746), (0.837, 0.800, 0.956, 0.838))
COMMISSION_SOLO_BUTTON = ButtonThresholds.for_dark_button(
    require_backdrop=True, min_backdrop_ratio=0.78, center_x_range=(0.1, 0.9), box_name="commission_solo",
)

# 取按钮内侧避开圆角，中央检测区域为不同语言的文字留出宽度。
COMMISSION_START_BOX = (0.728, 0.851, 0.914, 0.897)
COMMISSION_START_BUTTON = ButtonThresholds.for_button(
    text_hsv=((8, 65, 35), (36, 255, 155)),
    backdrop_hsv=((18, 60, 195), (35, 255, 255)),
    name="commission_start",
    center_x_range=(0.15, 0.85),
    min_backdrop_ratio=0.80,
)
# 结算页两个深灰按钮并排，「返回」在「再次挑战」左侧。
COMMISSION_RETURN_BOX = (0.608, 0.853, 0.727, 0.894)
COMMISSION_RETURN_BUTTON = ButtonThresholds.for_dark_button(
    require_backdrop=True,
    min_backdrop_ratio=0.80,
    center_x_range=(0.15, 0.85),
    box_name="commission_return",
)


class CommissionDailyTask(BaseGameTask):
    """委托每日任务：消耗体力反复刷选定的每日委托。

    独立运行；也可由 ``DailyFeature`` 包装后接入一键日常（日常不继承本类）。
    """

    # ── 子任务参数（供 DailyFeature 接入日常时复用） ──
    # 账号覆盖存储挂的任务名；参数配置文件即 configs/<sub_task_config_name>.json，
    # 由框架加载进本实例的 self.config。
    sub_task_config_name = "CommissionDailyTask"
    # 参数声明：{配置键: 默认值}。声明后：
    #   1. 本任务面板可编辑（_init_commission_daily_config 注册）
    #   2. 被日常执行时经 _sub_task_cfg 读取（多账号覆盖 → 自身配置 → 默认值）
    #   3. 「账号配置」页可按账号覆盖（account_config_tab 收集声明了参数的子任务）
    sub_task_default_config: dict = {
        "选择委托": "银光闪闪",
        "使用游戏内自动战斗": False,
    }
    # 与 sub_task_default_config 同键的说明文案
    sub_task_config_description: dict = {
        "使用游戏内自动战斗": "关闭时由脚本战斗，通关后开启游戏内自动战斗领取奖励。",
    }
    # 与 sub_task_default_config 同键的控件类型
    sub_task_config_type: dict = {
        "选择委托": {
            "type": "drop_down",
            "options": [stage for stages in ALL_COMISSIONS.values() for stage in stages],
            "option_groups": {
                "每日委托-基础材料": ALL_COMISSIONS["daily_material"],
                "每日委托-首领挑战": ALL_COMISSIONS["daily_boss"],
                "每日委托-武备获取": ALL_COMISSIONS["daily_equipment"],
            },
        },
    }
    # 运行时由 DailyFeature 注入：宿主的账号覆盖查询 fn(config_name) -> dict。
    # 独立运行时为 None，参数直接读自身配置。
    _account_override_provider = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "委托每日"
        self.icon = Icons.Task
        self.description = "完成委托家园每日任务，需要在游戏设置中打开“自动托管领取原初之流宝箱”并且至少通关过副本一遍解锁自动战斗。"
        # 注册子任务参数声明（含控件类型）
        self._init_commission_daily_config()

        self.commission_types = {name: group for group, stages in COMMISSION_NAME_KEYS.items() for name in stages}

    def _init_commission_daily_config(self):
        """把参数声明注册进本任务的 default_config / config_description / config_type。"""
        self.default_config.update(self.sub_task_default_config)
        self.config_description.update(self.sub_task_config_description)
        if not hasattr(self, "config_type") or self.config_type is None:
            self.config_type = {}
        self.config_type.update(self.sub_task_config_type)

    def _sub_task_cfg(self, key, default=None):
        """子任务参数取值。业务代码读参数一律走本方法，不要直接 self.config。

        解析顺序：
        1. 多账号覆盖：由 DailyFeature 注入的宿主查询（内部已判断
           任务运行中、多账户独立配置开启、已设置当前账号），命中时
           以自身配置值为基准做类型校正；
        2. 自身配置（框架已加载 configs/<任务名>.json），缺键回落默认值。
        """
        declared_default = self.sub_task_default_config.get(key, default)
        provider = self._account_override_provider
        if provider is not None:
            try:
                overrides = provider(self.sub_task_config_name) or {}
            except Exception:
                overrides = {}
            if key in overrides:
                base = self.config.get(key, declared_default)
                return AccountOverrideMixin._coerce_override_value(base, overrides.get(key))
        return self.config.get(key, declared_default)

    @property
    def commission_name(self):
        return self._sub_task_cfg("选择委托")

    @property
    def commission_type(self):
        return self.commission_types[self.commission_name]

    @property
    def scroll_box(self):
        return self.box_of_screen(*COMMISSION_LABEL_BOX)

    def _single_challenge_button(self, frame):
        for bounds in COMMISSION_SOLO_BOXES:
            if button := self.find_button(self.box_of_screen(*bounds), frame=frame, thresholds=COMMISSION_SOLO_BUTTON):
                return button
        return None

    def ui_page_appear(self, page):
        if super().ui_page_appear(page):
            return True
        # 部分布局的页签图标偏离模板位置，可用挑战按钮和该分类下的关卡标题确认页面。
        page = Page.get(page)
        group = next((group for group, target in COMMISSION_PAGES.items() if target == page), None)
        if group is None:
            return False
        frame = self.frame
        if frame is None or not self._single_challenge_button(frame):
            return False
        box = self.box_of_screen(*COMMISSION_TITLE_BOX)
        keys = COMMISSION_NAME_KEYS[group].values()
        names = [name for key in keys for name in self.lang.commission.matchers_for_all_locales(key)]
        return bool(names and self.ocr(match=names, box=box, frame=frame))

    def _get_power(self):
        for _ in self.loop(3, raise_if_time_out=CannotFindException('Failed to get power.')):
            boxes = self.ocr(box=self.box_of_screen(0.8635, 0.0417, 0.9187, 0.0593))
            if not boxes or not (result := boxes[0].name):
                continue
            if result.count('/') != 1:
                continue
            return int(result.split('/')[0])

    def _game_auto_combat_enabled(self, frame) -> bool | None:
        if self.find_one(FeatureList.auto_combat_setting, frame=frame):
            return True
        if self.find_one(FeatureList.auto_combat_check, frame=frame):
            return False
        return None

    def _fight_commission(self):
        combat = Combat(self, META)
        time_out = 480
        deadline = self.active_time() + time_out
        combat.combat_end_condition = lambda: self.active_time() >= deadline
        objective_box = self.box_of_screen(*COMMISSION_OBJECTIVE_BOX)
        investigate = self.lang.commission.matchers_for_all_locales("investigate_objective")
        reward = self.lang.commission.matchers_for_all_locales("reward_objective")
        for frame in self.loop(time_out):
            enabled = self._game_auto_combat_enabled(frame)
            if enabled is None:
                continue
            if enabled:
                self.send_key('f1')
                self.sleep(self.once_sleep_time)
                continue
            if combat.combat_once(raise_if_not_found=False):
                # 换波和演出也可能短暂脱战，下一帧再核对委托目标。
                continue
            objective = self.ocr(box=objective_box, frame=frame)
            if find_boxes_by_name(objective, reward):
                return
            if find_boxes_by_name(objective, investigate):
                self.send_key('w', down_time=0.6)

    def run_once(self):
        stage = self.commission_name
        use_game_auto = self._sub_task_cfg("使用游戏内自动战斗")
        group = self.commission_types[stage]
        page = COMMISSION_PAGES[group]
        key = COMMISSION_NAME_KEYS[group][stage]
        names = self.lang.commission.matchers_for_all_locales(key) or [stage]
        self.ui_ensure(page)
        scroll_box = self.scroll_box
        title_box = self.box_of_screen(*COMMISSION_TITLE_BOX)
        listing = OcrDetector(match=names, box=scroll_box)

        for frame in self.loop(120):
            initial_auto = self._game_auto_combat_enabled(frame)
            if initial_auto is not None:
                break

            if box := self.find_button(
                self.box_of_screen(*COMMISSION_START_BOX), frame=frame, thresholds=COMMISSION_START_BUTTON,
            ):
                self.click(box)
                self.sleep(0.1)
                continue

            if self.ocr(match=names, box=title_box, frame=frame) and (button := self._single_challenge_button(frame)):
                self.click(button)
                self.sleep(self.once_sleep_time)
                continue

            if self.ui_page_appear(page) and (result := self.detect_with_scroll(
                detector=listing,
                box=scroll_box,
                scroll_count=10,
                raise_if_not_found=False,
            )):
                self.click(result)
                self.sleep(0.1)
                continue

        if not use_game_auto:
            self._fight_commission()

        auto_confirmed = use_game_auto and initial_auto
        for frame in self.loop(480):
            enabled = self._game_auto_combat_enabled(frame)
            if enabled is not None:
                if enabled:
                    auto_confirmed = True
                elif not auto_confirmed:
                    self.send_key('f1')
                # 游戏在开箱动画中会自行关闭托管，此时只需等结算。
                self.sleep(self.once_sleep_time)
                continue
            if box := self.find_button(
                self.box_of_screen(*COMMISSION_RETURN_BOX), frame=frame, thresholds=COMMISSION_RETURN_BUTTON,
            ):
                self.click(box)
                self.sleep(0.1)
                continue
            if any(self.ui_page_appear(page) for page in COMMISSION_PAGES.values()):
                break

    def run(self):
        self.ui_ensure(COMMISSION_PAGES[self.commission_type])
        while self._get_power() >= COMMISSION_COSTS[self.commission_type]:
            self.run_once()
        self.ui_ensure(page_main)
