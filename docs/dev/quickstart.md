# 快速上手（QUICKSTART）

本项目仅支持 **Python 3.12**，请以管理员权限启动终端。依赖管理使用 [uv](https://docs.astral.sh/uv/)。

> 💡 **提示**：如果只需使用程序挂机或辅助，建议直接前往 [GitHub Releases](https://github.com/longer-sausage/ok-ap/releases) 下载打包好的安装包运行，无需配置 Python 开发环境。

## 1. 安装依赖

```bash
uv sync
```

## 2. 从源码运行

```bash
# Release 版
uv run python main.py

# Debug 版（开启调试模式，输出更多识别信息）
uv run python main_debug.py
```

## 3. 新增一个一次性任务

1. 在 `src/tasks/onetime/` 下新建文件，继承 `BaseGameTask`（最简范例见 `src/tasks/test/test_screenshot_task.py`，完整业务任务见 `src/tasks/onetime/claim_daily_task.py` 等）。
2. 在 `__init__` 中设置 `name`、`description`、`icon` 与 `default_config`。
3. 实现 `run(self)`，使用 `self.wait_ocr` / `self.wait_click_feature` / `self.click_relative` 等 API。
   若是「看到某东西 → 点它 → 验证结果」这类流程，用 `self.wait_action_result`（识别源适配器见
   `src/core/detector/`）；只等一个结果用 `self.wait_expectation`。详见 `development.md` 的
   「Action 生命周期」一节。
4. 在 `src/config.py` 的 `onetime_tasks` 中注册：`["src.tasks.onetime.my_task", "MyTask"]`。

## 4. 新增一个触发式任务

1. 在 `src/tasks/trigger/` 下新建文件，继承 `BaseGameTask, TriggerTask`（见 `src/tasks/trigger/skip_dialog_task.py`）。
2. 设置 `trigger_interval` 与 `default_config`。
3. 在 `src/config.py` 的 `trigger_tasks` 中注册。

## 5. 模板匹配

队伍头像在「角色管理」页截图、绑定，存入本机 `user_data/char/`。备份时一起复制 PNG 与 `bindings.json`。

项目内置的界面识别模板随代码发布。普通 `git clone` 会一并取得 `ok_templates/` 下的原始截图和 `coco_annotations.json`。内置模板的改动直接提交到本仓库。

> 如果旧工作区初始化过 `ok_templates` 子模块，首次拉取这次迁移可能遇到 `would be overwritten by merge`。
> 在主仓库根目录运行 `git -C ok_templates status --short`。若有本地改动，可先提交到自己的模板分支，或将改动另存到目录外后恢复干净工作区。
> 等状态输出为空，执行 `git submodule deinit -- ok_templates`，再执行 `git pull`。更新后可将自己的模板改动合回。

### 截图与标注

运行 `uv run --locked python main_debug.py`，连接游戏并打开需要识别的界面。等目标稳定后点击「开发 → 模板 → 截图」。游戏置前并取得新帧后，完整 PNG 会写入 `ok_templates/`。保留框外场景和内置 UID 遮挡。若提示置前或取帧失败，回到目标界面重试。

双击模板页中的整图，或在 VS Code 的 ok-script-toolkit「标注管理」打开同一张图。框住稳定、能区分目标的区域，填写唯一的 `snake_case` 模板名并保存。源标注位于 `ok_templates/coco_annotations.json`。同一画面可标多个名字。更新既有模板时，先在编辑器里移除旧框或修改原框，保留任务代码引用的名字。

### 导出运行时模板

| 入口 | 操作 |
| --- | --- |
| 调试版模板页 | 点击「保存」，选「拆分（推荐）」和「assets（独立应用）」。模板名有增删改时勾选「生成标签枚举文件」，填 `FeatureList.py`。导出成功后在项目根运行 `Move-Item -LiteralPath FeatureList.py -Destination src/data/feature_list.py -Force`，保留框架按文件名生成的 `FeatureList` 类名。 |
| VS Code 的 ok-script-toolkit | 在标注管理中发布 Template，选「拆分模板（推荐）」和主项目 `assets`。枚举路径及类名使用根目录 `ok-script-toolkit.json` 中的 `src/data/feature_list.py` 和 `FeatureList`。 |

命令行也可从项目根目录重建拆分图和枚举。以下命令调用调试版所用的同一个导出器。

```powershell
uv run --locked python -c "from ok.feature.FeatureSet import generate_templates; generate_templates('ok_templates/coco_annotations.json', 'assets/templates', generate_label_enmu='FeatureList')"
if ($LASTEXITCODE -eq 0) {
    Move-Item -LiteralPath FeatureList.py -Destination src/data/feature_list.py -Force
}
```

`assets/templates/` 中一个模板对应一张 PNG。例如 `interact_mining_1920x1080_1154_554.png` 是一张 31×30 的裁图，对应 1920×1080 原图上左上角为 (1154, 554) 的标注。运行时和插件均从文件名读取坐标，从 PNG 读取匹配框宽高。需要移动框时，在原图上编辑并重新导出，导出器会移除旧文件。任务通过 `self.find_one(FeatureList.interact_mining)` 等接口使用模板。

### 验证改动

在插件模板面板打开对应模板的原图，确认定位到刚保存的标注。内置模板页保存后会刷新识别缓存。从命令行或插件导出后，可重启调试应用，或在执行器线程调用 `feature_set.process_data()` 载入新资源。执行模板回归，再用受影响任务的截图验证识别行为。

```powershell
uv run --locked python -m unittest discover -s tests -p test_template_sources.py
```

提交本次涉及的整图、源 COCO、拆分图的增删以及枚举和调用处。发布包通过 `deploy.txt` 的 `assets` 条目携带运行时模板。仓库根目录 `AGENTS.md` 的「内置模板制作流程」列出了完整约束。[插件的模板导出与原图定位说明](https://github.com/AliceJump/ok-script-toolkit/blob/HEAD/docs/template-export.md)

## 6. 测试

```bash
./run_tests.ps1
# 或
uv run python -m unittest discover -s tests
```
