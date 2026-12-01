import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ok import og
from ok.core import start_controller
from ok.device.DeviceManager import DeviceManager
from ok.ui.qt.tasks import config_form
from ok.ui.qt.tasks.tasks_page import TaskDetail
from ok.util import window as ok_window
from ok.util.config import Config
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from src.config import config
from src.core import game_window
from src.gui.account_config_tab import AccountConfigTab, InMemoryConfig
from src.patches import cascade_dropdown_patch, task_config_lock_patch
from src.tasks.onetime.commission_daily_task import CommissionDailyTask
from src.tasks.trigger.auto_minigame_task import AutoMinigameTask
from src.tasks.trigger.auto_pickup_task import AutoPickupTask
from src.tasks.trigger.auto_sprint_task import AutoSprintTask


class TestFrameworkIntegration(unittest.TestCase):
    def test_minigame_form_shows_options_for_each_enabled_game(self):
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        task = AutoMinigameTask(Mock(), SimpleNamespace(tr=str))
        values = InMemoryConfig(task.default_config, task.default_config)
        form = config_form.ConfigForm(task, values, task.default_config, task.config_description, task.config_type)
        rows = form.config_widget_by_key
        self.assertEqual([key for key, row in rows.items() if not row.isHidden()], list(task.games))
        for category, setting in (("音游", "输入延迟 (ms)"), ("宝箱开锁", "画调试框")):
            rows[category].switch_button.click()
            self.assertFalse(rows[setting].isHidden())
            rows[category].switch_button.click()
            self.assertTrue(rows[setting].isHidden())
        form.deleteLater()
        app.processEvents()

    def test_collection_blacklists_expand_independently_and_keep_edits(self):
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        with (
            patch.object(config_form, "config_editor", config_form.config_editor),
            patch.object(cascade_dropdown_patch, "_PATCH_INSTALLED", False),
        ):
            cascade_dropdown_patch.install_cascade_dropdown_patch()
            task = AutoPickupTask(Mock(), SimpleNamespace(tr=str))
            values = InMemoryConfig(task.default_config, task.default_config)
            form = config_form.ConfigForm(task, values, task.default_config, task.config_description, task.config_type)
            form.resize(540, 640)
            form.show()
            app.processEvents()
            editors = [form.config_widget_by_key[key] for key in ("挖矿黑名单", "砍树黑名单", "拾取黑名单")]
            for editor in editors:
                self.assertTrue(editor.text_edit.isHidden())
                self.assertEqual(editor.header.arrowType(), Qt.ArrowType.RightArrow)
            for editor in editors:
                collapsed_height = editor.height()
                header_x = editor.header.x()
                editor.header.click()
                app.processEvents()
                self.assertEqual(editor.header.arrowType(), Qt.ArrowType.DownArrow)
                self.assertFalse(editor.text_edit.isHidden())
                self.assertGreater(editor.height(), collapsed_height)
                self.assertEqual(editor.header.x(), header_x)
                self.assertTrue(all(other.text_edit.isHidden() for other in editors if other is not editor))
                editor.text_edit.setPlainText("商店")
                editor.header.click()
                form.update_config()
                app.processEvents()
                self.assertTrue(editor.text_edit.isHidden())
                self.assertEqual(editor.height(), collapsed_height)
                self.assertEqual(values[editor.key], "商店")
            form.deleteLater()
            app.processEvents()

    def test_running_collection_blacklists_can_be_viewed_and_edited_only_when_unlocked(self):
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        with (
            TemporaryDirectory() as folder, patch.object(Config, "config_folder", folder),
            patch.object(config_form, "config_editor", config_form.config_editor),
            patch.object(cascade_dropdown_patch, "_PATCH_INSTALLED", False),
            patch.object(TaskDetail, "refresh", TaskDetail.refresh),
            patch.object(task_config_lock_patch, "_PATCH_INSTALLED", False),
        ):
            cascade_dropdown_patch.install_cascade_dropdown_patch()
            task_config_lock_patch.install_task_config_lock_patch()
            task = AutoPickupTask(Mock(paused=False), SimpleNamespace(tr=str))
            task.load_config()
            task.config["_enabled"] = True
            task.on_create()
            task.running = True
            detail = TaskDetail()
            detail.show_task(task, is_trigger=True)
            detail.resize(620, 740)
            detail.show()
            app.processEvents()
            rows = detail.form.config_widget_by_key
            for width in (430, 740):
                detail.resize(width, 480)
                app.processEvents()
                window_size = detail.size()
                editor = rows["挖矿黑名单"]
                collapsed_height = editor.height()
                other_height = rows["砍树黑名单"].height()
                editor.header.click()
                app.processEvents()
                self.assertEqual(detail.size(), window_size)
                self.assertGreater(editor.text_edit.y(), editor.header.geometry().bottom())
                self.assertEqual(rows["砍树黑名单"].height(), other_height)
                self.assertEqual(detail.form_scroll.horizontalScrollBar().maximum(), 0)
                editor.header.click()
                app.processEvents()
                self.assertEqual(editor.height(), collapsed_height)
            for category in ("挖矿", "砍树", "拾取"):
                previous = task.config[category]
                rows[category].switch_button.click()
                self.assertFalse(rows[category].switch_button.isEnabled())
                self.assertEqual(task.config[category], previous)
                editor = rows[f"{category}黑名单"]
                editor.header.click()
                detail.refresh()
                self.assertTrue(editor.text_edit.isVisible() and editor.text_edit.isEnabled())
                self.assertTrue(editor.text_edit.isReadOnly())
                app.sendEvent(editor.text_edit, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_A, Qt.NoModifier, "a"))
                self.assertEqual(task.config[editor.key], "")
                editor.header.click()
                self.assertTrue(editor.text_edit.isHidden())
            task.running = False
            detail.refresh()
            self.assertFalse(rows["拾取"].isEnabled())
            self.assertFalse(detail.reset_button.isEnabled())
            task.executor.paused = True
            detail.refresh()
            self.assertTrue(rows["拾取"].isEnabled())
            self.assertTrue(detail.reset_button.isEnabled())
            editor.header.click()
            self.assertFalse(editor.text_edit.isReadOnly())
            app.sendEvent(editor.text_edit, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_A, Qt.NoModifier, "a"))
            self.assertEqual(task.config[editor.key], "a")
            task.executor.paused = False
            detail.refresh()
            self.assertTrue(editor.text_edit.isVisible() and editor.text_edit.isReadOnly())
            reloaded = AutoPickupTask(Mock(), SimpleNamespace(tr=str))
            reloaded.load_config()
            self.assertEqual(dict(reloaded.config), dict(task.config))
            other = AutoSprintTask(Mock(), SimpleNamespace(tr=str))
            other.load_config()
            other.running = True
            detail.show_task(other, is_trigger=True)
            self.assertFalse(detail.form.isEnabled())
            other.running = False
            detail.refresh()
            self.assertTrue(detail.form.isEnabled())
            detail.deleteLater()
            app.processEvents()

    def test_native_launcher_passes_arguments_to_windows(self):
        for exe_name in ("AzurPromilia.exe", "AzurPromiliaJP.exe"):
            with TemporaryDirectory(prefix="Azur Promilia ") as directory:
                exe = Path(directory, exe_name)
                exe.touch()
                device_manager = Mock()
                device_manager.get_preferred_device.return_value = {"device": "windows", "connected": False}
                device_manager.get_exe_path.return_value = str(exe)
                global_config = Mock()
                with (
                    patch.object(og, "device_manager", device_manager),
                    patch.object(og, "global_config", global_config, create=True),
                    patch.object(start_controller, "Handler"),
                    patch.object(start_controller, "is_admin", return_value=True),
                    patch.object(start_controller, "communicate"),
                    patch.object(os, "startfile") as launch,
                ):
                    controller = start_controller.StartController(config, Event())
                    with (
                        patch.object(controller, "_wait_until_started_window_stable", return_value=True),
                        patch.object(controller, "_wait_until_device_ready", return_value=True),
                    ):
                        for dx11, prefix in ((False, ""), (True, "-dx11 -d3d11 -force-d3d11 ")):
                            with self.subTest(exe_name=exe_name, dx11=dx11):
                                global_config.get_config.return_value = {"Launch with DX11": dx11}
                                self.assertTrue(controller.start_device())
                                launch.assert_called_with(str(exe), "open", prefix + "-start=azurpromilia_launcher",
                                                          directory, 5)

    def test_find_game_hwnd_matches_cn_and_jp_clients(self):
        windows_by_case = (
            ("AzurPromilia.exe", 1001),
            ("AzurPromiliaJP.exe", 2002),
            ("azurpromiliajp.exe", 2003),
        )
        for exe_name, target_hwnd in windows_by_case:
            with self.subTest(exe_name=exe_name):
                fake_windows = {
                    999: ("OtherWndClass", "AzurPromiliaJP.exe", (0, 0, 1920, 1080)),
                    1000: ("UnityWndClass", "OtherGame.exe", (0, 0, 1920, 1080)),
                    target_hwnd: ("UnityWndClass", exe_name, (0, 0, 1920, 1080)),
                }

                def enum_windows(callback, extra):
                    for hwnd in fake_windows:
                        callback(hwnd, extra)

                with (
                    patch.object(game_window.win32gui, "EnumWindows", side_effect=enum_windows),
                    patch.object(game_window.win32gui, "GetForegroundWindow", return_value=target_hwnd),
                    patch.object(game_window.win32gui, "IsWindowVisible", return_value=True),
                    patch.object(game_window.win32gui, "GetClassName", side_effect=lambda h: fake_windows[h][0]),
                    patch.object(game_window.win32gui, "GetWindowRect", side_effect=lambda h: fake_windows[h][2]),
                    patch.object(game_window.win32process, "GetWindowThreadProcessId", side_effect=lambda h: (1, h)),
                    patch.object(
                        game_window.psutil,
                        "Process",
                        side_effect=lambda pid: SimpleNamespace(name=lambda p=pid: fake_windows[p][1]),
                    ),
                ):
                    self.assertEqual(game_window.find_game_hwnd(config["windows"], timeout=0.01), target_hwnd)

    def test_ok_find_hwnd_and_device_manager_recognize_jp_client_with_stale_cn_cache(self):
        jp_hwnd = 24680
        jp_path = r"D:\YostarGames\AZUPRO_JP\AzurPromiliaJP.exe"
        fake_windows = {
            jp_hwnd: (
                "UnityWndClass",
                "AzurPromiliaJP",
                "AzurPromiliaJP.exe",
                jp_path,
                [jp_path, "-start=azurpromilia_launcher"],
            ),
        }

        def enum_windows(callback, results):
            for hwnd in fake_windows:
                callback(hwnd, results)

        with (
            patch.object(ok_window.win32gui, "EnumWindows", side_effect=enum_windows),
            patch.object(ok_window.win32gui, "IsWindow", return_value=True),
            patch.object(ok_window.win32gui, "IsWindowEnabled", return_value=True),
            patch.object(ok_window.win32gui, "IsWindowVisible", return_value=True),
            patch.object(ok_window.win32gui, "GetClassName", side_effect=lambda h: fake_windows[h][0]),
            patch.object(ok_window.win32gui, "GetWindowText", side_effect=lambda h: fake_windows[h][1]),
            patch.object(
                ok_window,
                "get_exe_by_hwnd",
                side_effect=lambda h: fake_windows[h][2:5],
            ),
            patch.object(
                ok_window,
                "get_window_bounds",
                return_value=(0, 0, 1936, 1119, 1920, 1080, 1.0),
            ),
        ):
            name, hwnd, full_path, _, _, width, height, _ = ok_window.find_hwnd(
                config["windows"].get("title"),
                config["windows"].get("exe"),
                0,
                0,
                player_id=-1,
                class_name=config["windows"].get("hwnd_class"),
                selected_hwnd=920818,
            )
            self.assertEqual(name, "AzurPromiliaJP")
            self.assertEqual(hwnd, jp_hwnd)
            self.assertEqual(full_path, jp_path)
            self.assertEqual((width, height), (1920, 1080))

            manager = object.__new__(DeviceManager)
            manager.windows_capture_config = dict(config["windows"])
            manager.device_dict = {}
            manager.config = {
                "preferred": "pc_920818",
                "pc_full_path": r"D:\AzurPromilia\AzurPromilia_Game\AzurPromilia.exe",
                "selected_exe": ["AzurPromilia.exe"],
                "selected_hwnd": 920818,
            }

            imei = manager.update_pc_device()
            self.assertEqual(imei, f"pc_{jp_hwnd}")
            self.assertEqual(manager.config["pc_full_path"], jp_path)
            device = manager.device_dict[imei]
            self.assertTrue(device["connected"])
            self.assertEqual(device["nick"], "AzurPromiliaJP")
            self.assertEqual(device["full_path"], jp_path)
            self.assertEqual(device["real_hwnd"], jp_hwnd)

    def test_grouped_commissions_in_native_settings_form(self):
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        key = "选择委托"
        defaults = CommissionDailyTask.sub_task_default_config
        types = CommissionDailyTask.sub_task_config_type
        values = InMemoryConfig(defaults, defaults)
        with (
            patch.object(og, "app", SimpleNamespace(tr=str)),
            patch.object(config_form, "config_editor", config_form.config_editor),
            patch.object(cascade_dropdown_patch, "_PATCH_INSTALLED", False),
        ):
            cascade_dropdown_patch.install_cascade_dropdown_patch()
            tab = AccountConfigTab()
            form = config_form.ConfigForm(None, values, defaults, {}, types, parent=tab)
            editor = form.config_widget_by_key[key]
            groups = editor.button.menu().actions()
            choices = [action for group in groups for action in group.menu().actions()]
            self.assertEqual([action.data() for action in choices], types[key]["options"])
            self.assertEqual(editor.button.text(), defaults[key])
            choices[-1].trigger()
            self.assertEqual(editor.button.text(), choices[-1].text())
            self.assertEqual(values[key], choices[-1].data())
            tab.deleteLater()
            app.processEvents()
