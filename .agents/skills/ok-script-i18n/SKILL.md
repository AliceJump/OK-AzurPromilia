---
name: ok-script-i18n
description: Add, review, or repair ok-ap task UI translations in gettext PO/MO catalogs. Use for task names, descriptions, config labels/options, instructions, stable runtime messages, or translation conflicts; follow repository rules for the separate OCR lang JSON system.
---

# ok-ap i18n

先读[根 AGENTS.md](../../../AGENTS.md)，以其为 UI/OCR 分工、配置迁移与 lang JSON 约定的规则来源；修改任务时配合[任务 skill](../ok-script-tasks/SKILL.md)。

## 更新与核对

1. 对照[任务源码](../../../src/tasks/)收集文案，列出 `i18n/*/LC_MESSAGES/ok.po` 确定实际语言范围；从源码核对 msgid 的空白、标点与占位符。
2. 先翻译稳定模板再格式化：`self.tr("完成 {count} 项").format(count=count)`；不要将 OCR 结果、账号名、用户输入或插值后的字符串传入 `tr()`。
3. 保留现有翻译、注释、标记和顺序，以 UTF-8 / LF 保存；逐项核对空译、各语言缺项、占位符及格式规格，并验证翻译可用原参数格式化；编译后复核相关 `.po` / `.mo` diff。
4. 遇到冲突，对照共同祖先及双方 `.po` 逐条合并，保留双方有效翻译；不要按 mtime 或整侧覆盖。合并后重新核对并编译 `.mo`，不要沿用冲突中的旧二进制。

## 工具入口与边界

从仓库根目录运行[现有辅助工具](../../../tools/task_i18n_helper.py)：

```powershell
uv run --locked python tools/task_i18n_helper.py scan --task src/tasks/onetime/daily_task.py
uv run --locked python tools/task_i18n_helper.py check --i18n i18n
uv run --locked python tools/task_i18n_helper.py compile --i18n i18n
uv run --locked python scripts/validate_all.py
```

- `scan` 只给出部分字面量元数据候选，且会 `strip()` 首尾空白；补查它遗漏的 `self.tr(...)`、常量、下标赋值与动态构造，不能直接把输出当完整、精确的 msgid 集合。
- `check` 只查重复 msgid，不验证空译、占位符或跨语言键集合；`compile` 只生成 `.mo`，不保证内容正确。
- [validate_all.py](../../../scripts/validate_all.py)会编译并统计空 msgstr，但当前不会仅因空译返回非零；必须读取空值计数，不能只看退出码或结尾的成功提示。

涉及 OCR 时对照[语言数据](../../../assets/lang/)和[访问器](../../../src/data/lang/)，运行 `uv run --locked python -m unittest tests.test_lang_accessor` 及受影响任务测试；[访问器测试](../../../tests/test_lang_accessor.py)不覆盖所有 OCR 数据。
