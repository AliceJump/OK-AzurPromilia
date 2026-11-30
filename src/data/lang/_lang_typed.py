# -*- coding: utf-8 -*-
# ruff: noqa: RUF002
"""由 tools/gen_lang_stubs.py 自动生成，请勿手改。

为 self.lang.<模块>.<key> 提供静态类型提示：
  - 自动补全：输入 self.lang.<模块>. 时列出全部 key
  - 悬浮提示：hover 显示该 key 在基准语言下的对应值

string 节点 -> str（运行时按当前 UI 语言取值，docstring 显示基准值）；
pattern 节点 -> re.Pattern[str]（docstring 显示文本）。
"""
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from . import LangModule as _LangModuleBase
    _LangModuleBaseT = _LangModuleBase
else:
    _LangModuleBaseT = object

class CommissionModule(_LangModuleBaseT):
    """commission — OCR 语言节点（值取自 zh_CN）"""

    investigate_objective: re.Pattern[str]
    """前往调查"""

    reward_objective: re.Pattern[str]
    """宝箱|领取任务奖励"""

    silver_glimmer: str
    """银光闪闪"""

    crystal_extraction: str
    """结晶萃取"""

    hundredfold_tempering: str
    """千锤百炼"""

    fearless_anvil: str
    """无惧之战砧"""

    withering_elegy: str
    """凋零的挽歌"""

    gentle_thunder: str
    """温和的雷鸣"""

    deep_nest_nightmare: str
    """深巢梦魇"""

    forest_dream: str
    """林间幻梦"""

    devouring_abyss: str
    """吞噬之渊"""

    scorching_domain: str
    """焚灼之域"""

    azure_thunder_guard: str
    """苍雷之卫"""

    blazing_flame_guard: str
    """烈炎之佑"""

    evergreen_shelter: str
    """常青之庇"""

    torrent_guard: str
    """湍流之守"""

    hill_frontier: str
    """丘薮之陲"""

    gale_guard: str
    """长风之护"""

    stone_shield: str
    """厚岩之盾"""

    frost_barrier: str
    """严寒之屏"""

    sun_moon_guard: str
    """日月之捍"""

    searing_guard: str
    """急炽之御"""



class ExampleModule(_LangModuleBaseT):
    """example — OCR 语言节点（值取自 zh_CN）"""

    confirm_button: str
    """确认"""

    cancel_button: str
    """取消"""



class HomeModule(_LangModuleBaseT):
    """home — OCR 语言节点（值取自 zh_CN）"""

    little_bobo: re.Pattern[str]
    """小份波波饼$"""



class ResourceGatheringModule(_LangModuleBaseT):
    """resource_gathering — OCR 语言节点（值取自 zh_CN）"""

    blocked_label: re.Pattern[str]
    """伐木[场場]|元素祭[坛壇]|[寻尋][觅覓][潜潛][影景]|修[复復]|坐[骑騎]挑[战戰]|奇波[变變]身|建造|星[辉輝][矿礦][场場]|[采採]石[场場]|[采採]集小屋|[调調][查査]|城[镇鎮]商店|[阅閱][读讀]"""




class _LangAccessorTyped:
    """self.lang 的类型化声明（仅类型提示，运行时由 __getattr__ 动态加载）"""
    commission: CommissionModule
    example: ExampleModule
    home: HomeModule
    resource_gathering: ResourceGatheringModule
