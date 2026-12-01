"""配置键迁移：在 load_config 前将 JSON 文件中的旧 key 重命名/转换为新 key。

每个任务或 mixin 定义自己的迁移类属性，BaseEfTask.load_config 走 MRO 自动收集并调用：

- ``config_key_migrations = {旧key: 新key}``：纯键名复制（值原样同步）。
- ``config_value_migrations = {新key: 转换函数}``：值转换迁移。
  转换函数由本模块的辅助函数（如 merge_bool_options / legacy_bool_switch_to_list）
  生成，签名 ``def transform(config: dict, new_key: str) -> object``，
  返回 _NO_MIGRATION 表示无需迁移。

用法
----
class MyMixin:
    config_key_migrations = {
        "旧key": "新key",
    }
    config_value_migrations = {
        "新key": merge_bool_options({"选项A": "旧布尔键A"}),
    }
"""

from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from ok.util.config import Config
from ok.util.file import get_relative_path, read_json_file, write_json_file

# 哨兵：转换函数返回它表示「无需迁移 / 不生成新键」。
_NO_MIGRATION = object()


def migrate_trigger_task_config(task_name: str, previous_trigger_name: str) -> None:
    """旧触发开关的设置优先。目标已有 _enabled 时，框架已将其作为触发配置加载过。"""
    target = Path(get_relative_path(Config.config_folder, f"{task_name}.json"))
    current = read_json_file(target) or {}
    if not isinstance(current, dict) or "_enabled" in current:
        return
    previous = read_json_file(target.with_name(f"{previous_trigger_name}.json"))
    if isinstance(previous, dict) and "_enabled" in previous:
        with TemporaryDirectory(dir=target.parent) as folder:
            merged = Path(folder, target.name)
            write_json_file(merged, current | previous)
            merged.replace(target)


def migrate_collection_switches() -> None:
    """继承三个独立任务的开关，保留已经保存的收集设置。"""
    target = Path(get_relative_path(Config.config_folder, "AutoPickupTask.json"))
    current = read_json_file(target)
    if current is None:
        current = {}
    options = ("拾取", "挖矿", "砍树")
    if not isinstance(current, dict) or all(key in current for key in (*options, "_enabled")):
        return

    # 拾取沿用原文件名。旧文件的 _enabled 表示拾取，新文件的 _enabled 表示总开关。
    has_collection_settings = any(key in current or f"{key}黑名单" in current for key in options)
    legacy = {}
    if not has_collection_settings and isinstance(current.get("_enabled"), bool):
        legacy["拾取"] = current["_enabled"]
    for option, filename in (("挖矿", "AutoMiningTask.json"), ("砍树", "AutoLoggingTask.json")):
        old = read_json_file(target.with_name(filename))
        if isinstance(old, dict) and isinstance(old.get("_enabled"), bool):
            legacy[option] = old["_enabled"]
    if not legacy:
        return

    merged = current.copy()
    for option in options:
        # 全旧配置中缺失的独立任务默认关闭；新配置中缺失的拾取选项按新版默认开启。
        merged.setdefault(option, legacy.get(option, has_collection_settings and option == "拾取"))
    if not has_collection_settings or "_enabled" not in current:
        merged["_enabled"] = any(merged[option] is True for option in options)

    # 与普通配置文件一样继承 configs 目录的 Windows ACL，关闭句柄后再原子替换。
    with NamedTemporaryFile(dir=target.parent, prefix=".AutoPickupTask-", delete=False) as staged:
        temp = Path(staged.name)
    try:
        write_json_file(temp, merged)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def migrate_minigame_config() -> None:
    """合并小游戏的历史开关及校准参数，优先保留已写入新任务的值。"""
    target = Path(get_relative_path(Config.config_folder, "AutoMinigameTask.json"))
    current = read_json_file(target)
    if current is None:
        current = {}
    if not isinstance(current, dict):
        return

    games = {
        "祖赞卡之梯": ("AutoJenga", ("_input_lead_ms", "_fall_time_ms", "_drift_time_ms")),
        "音游": ("AutoRhythm", ("输入延迟 (ms)",)),
        "宝箱开锁": ("TreasureUnlock", (
            "_校准稳定帧数", "_校准位置容差", "_校准超时(秒)", "_消失确认时长(秒)",
            "_消失确认超时(秒)", "_条带存在阈值", "_完成确认时长(秒)", "_点击重试上限",
            "_钥匙丢失超时(秒)", "_单次运行时长上限(秒)", "_检测间隔(秒)", "画调试框",
        )),
    }
    merged = current.copy()
    for option, (name, settings) in games.items():
        if option in current and all(key in current for key in settings):
            continue
        legacy = read_json_file(target.with_name(f"{name}Task.json")) or {}
        if not isinstance(legacy, dict):
            continue
        if "_enabled" not in legacy:
            # 早期版本将手动任务和触发任务分开保存，触发配置优先。
            trigger = read_json_file(target.with_name(f"{name}TriggerTask.json"))
            if isinstance(trigger, dict) and "_enabled" in trigger:
                legacy = legacy | trigger
        if legacy:
            merged.setdefault(option, legacy.get("_enabled") is True)
            for key in settings:
                if key in legacy:
                    merged.setdefault(key, legacy[key])

    if not any(option in merged for option in games):
        return
    for option in games:
        merged.setdefault(option, False)
    merged.setdefault("_enabled", any(merged[option] is True for option in games))
    if merged != current:
        with TemporaryDirectory(dir=target.parent) as folder:
            temp = Path(folder, target.name)
            write_json_file(temp, merged)
            temp.replace(target)


def migrate_config_file_keys(task_class_name: str, migrations: dict[str, str]) -> None:
    """扫描 JSON 中的每个 key，到 migrations 中双向查找并同步。

    对 JSON 中的每个 key：
      - 匹配到 migrations 的 key（旧 key） → 同步值到对应的 value（新 key）
      - 匹配到 migrations 的 value（新 key） → 同步值到对应的 key（旧 key）
    两边都不删除，JSON 中始终保留新旧两套 key，确保回滚安全。
    若文件不存在或不是合法 dict，静默跳过。
    """
    if not migrations:
        return

    config_file = get_relative_path(Config.config_folder, f"{task_class_name}.json")
    config = read_json_file(config_file)
    if not isinstance(config, dict):
        return

    # 构建反向查找表：新key → 旧key
    reverse = {v: k for k, v in migrations.items()}

    modified = False
    for json_key in list(config.keys()):
        if json_key in migrations:
            new_key = migrations[json_key]
            if new_key not in config:
                config[new_key] = config[json_key]
                modified = True
        elif json_key in reverse:
            old_key = reverse[json_key]
            if old_key not in config:
                config[old_key] = config[json_key]
                modified = True

    if modified:
        write_json_file(config_file, config)


# ── 值转换迁移 ────────────────────────────────────────────


def apply_value_migrations(config: dict, value_migrations: dict) -> tuple[dict, bool]:
    """对配置字典应用值转换迁移。

    Args:
        config: 配置字典（就地修改）。
        value_migrations: {新key: 转换函数}，转换函数签名
            ``def transform(config, new_key) -> object``，
            返回 _NO_MIGRATION 表示无需迁移。

    Returns:
        (config, modified): 修改后的配置与是否有改动。
    """
    modified = False
    for new_key, transform in value_migrations.items():
        value = transform(config, new_key)
        if value is not _NO_MIGRATION:
            config[new_key] = value
            modified = True
    return config, modified


def migrate_config_values(task_class_name: str, value_migrations: dict) -> None:
    """扫描 JSON 并对指定新键做值转换迁移。

    转换函数自行决定触发条件（新键缺失、旧格式值等）与返回值；
    返回 _NO_MIGRATION 时保持 JSON 不变。若文件不存在或不是合法 dict，静默跳过。
    """
    if not value_migrations:
        return

    config_file = get_relative_path(Config.config_folder, f"{task_class_name}.json")
    config = read_json_file(config_file)
    if not isinstance(config, dict):
        return

    config, modified = apply_value_migrations(config, value_migrations)
    if modified:
        write_json_file(config_file, config)


# ── 通用转换辅助函数 ──────────────────────────────────────


def merge_bool_options(option_keys: dict):
    """把多个旧布尔开关键合并为一个新多选列表键。

    Args:
        option_keys: {选项名: 旧配置键}，值为 True 的选项进入生成的列表。

    Returns:
        供 config_value_migrations 使用的转换函数：
          新键已存在，或不存在任何旧键 → _NO_MIGRATION（不生成）；
          否则返回按旧布尔值筛选出的选项列表（全部关闭时为空列表）。
    """

    def transform(config, new_key):
        if new_key in config:
            return _NO_MIGRATION
        present = [name for name, key in option_keys.items() if key in config]
        if not present:
            return _NO_MIGRATION
        return [name for name, key in option_keys.items() if config.get(key)]

    return transform


def legacy_bool_switch_to_list(*, ops_key: str, defaults: list):
    """把旧「布尔开关 + 操作列表」合并为新多选列表键。

    Args:
        ops_key: 旧的操作列表配置键（如 ``帝江号收菜操作``）。
        defaults: 开关为 True 但缺少操作列表时的默认选项。

    Returns:
        供 config_value_migrations 使用的转换函数：
          新键已是列表 → _NO_MIGRATION；
          新键缺失或非 bool → _NO_MIGRATION（沿用默认配置）；
          新键为 bool → True 用 ops_key 列表（缺失回退 defaults），False 用空列表。
    """

    def transform(config, new_key):
        switch = config.get(new_key)
        if isinstance(switch, list):
            return _NO_MIGRATION
        if not isinstance(switch, bool):
            return _NO_MIGRATION
        if not switch:
            return []
        ops = config.get(ops_key)
        return list(ops) if isinstance(ops, list) else list(defaults)

    return transform
