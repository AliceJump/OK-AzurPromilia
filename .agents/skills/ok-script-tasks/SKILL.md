---
name: ok-script-tasks
description: Develop and review automation tasks in this ok-ap repository. Use for task registration, trigger scheduling, configuration migration, account overrides, UI navigation, or polling; use ok-script-i18n for UI translation changes.
---

# ok-ap Tasks

## 定位实现与规范

1. 先读 [AGENTS.md](../../../AGENTS.md)；命名、注册、`self.loop`、配置键迁移和 OCR 规则以它为准，不在此另维护一份。按[目录职责](../../../docs/dev/development.md#目录职责)定位代码，框架 API 以 `pyproject.toml` / `uv.lock` 为准。
2. 先查 `src/core/base_game_task.py`、`src/core/base_mixin/`、`src/core/detector/` 和 `src/data/page.py`，复用已有导航、识别与输入能力。
3. 一次性任务参考 `src/tasks/onetime/home_daily_task.py`；触发任务结构参考 `src/tasks/trigger/skip_dialog_task.py`，配置保留参考 `src/tasks/trigger/star_link_assist_task.py`。接入日常先读 `src/tasks/daily/daily_feature.py`。

## 容易遗漏的接口约定

- 一次性任务继承 `BaseGameTask`，触发任务按 `BaseGameTask, TriggerTask` 的顺序继承。先调用 `super().__init__`，再用 `.update(...)` 扩展配置，保留基类默认项。
- 触发任务明确 `default_config["_enabled"]` 和 `trigger_interval`；最终启用状态由加载后的配置决定，不能只改实例字段 `_enabled`。无目标时及时返回；仅在处理了事件且需从高优先级重新扫描时返回真值。
- 普通任务读取框架加载后的 `self.config`。日常子任务按 `HomeDailyTask._sub_task_cfg()` 的模式读取参数，先查 `DailyFeature` 注入的账号覆盖，再回退自身配置。
- 使用 `AccountOverrideMixin` 时用 `cfg_get()`，或在 `_bind_account_aware_config_get()` 已执行后用配置的 `.get()`；下标访问会绕过覆盖。实现见 `src/core/account_override_mixin.py`，不要直接改运行中的配置 JSON。
- 改键名按根规范执行，并另查 `src/tasks/account/account_scope_store.py`：普通任务键迁移不会自动更新 `account_scoped_overrides.json`，须迁移受影响的账号覆盖键并验证旧值保留。
- 改 UI 文案时使用 `$ok-script-i18n`。控件元数据以锁定框架和本项目补丁为准，不照搬其他项目的行为。

## 按改动验证

- 从现有模块选择覆盖本次行为的测试；例如配置键迁移：

  ```bash
  uv run --locked python -m unittest tests.test_config_migration
  ```

- 账号覆盖与日常接入检查 `tests/test_account_override_mixin.py`、`tests/test_daily_feature.py`；轮询检查 `tests/test_loop.py`；配置可见性检查 `tests/test_task_config_visibility.py`。
- 新行为缺覆盖时补回归测试，是否跑全量按改动风险判断。复核注册、迁移、翻译及最终 diff，说明未验证的实机行为。
