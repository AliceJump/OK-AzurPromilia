import json
import os
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import Mock, patch

from ok.util.config import Config

from src.core.config_migration import (
    apply_value_migrations,
    migrate_collection_switches,
    migrate_config_file_keys,
    migrate_minigame_config,
)
from src.tasks.trigger.auto_pickup_task import AutoPickupTask


class TestConfigMigration(unittest.TestCase):

    def test_minigame_migrates_switches_and_timing_values(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(Config, "config_folder", folder):
            root = Path(folder)
            jenga = root / "AutoJengaTask.json"
            jenga.write_text('{"_enabled": false, "_input_lead_ms": 70, "_fall_time_ms": 470, "_drift_time_ms": 300}', encoding="utf8")
            (root / "AutoJengaTriggerTask.json").write_text('{"_enabled": true, "_input_lead_ms": 12}', encoding="utf8")
            rhythm = root / "AutoRhythmTask.json"
            rhythm.write_text(json.dumps({"输入延迟 (ms)": 80}), encoding="utf8")
            trigger = root / "AutoRhythmTriggerTask.json"
            trigger.write_text(json.dumps({"_enabled": True, "输入延迟 (ms)": 35}), encoding="utf8")
            treasure = {
                "_校准稳定帧数": 7, "_校准位置容差": 4, "_校准超时(秒)": 5.0, "_消失确认时长(秒)": 0.4,
                "_消失确认超时(秒)": 5.0, "_条带存在阈值": 0.18, "_完成确认时长(秒)": 2.0,
                "_点击重试上限": 5, "_钥匙丢失超时(秒)": 4.0, "_单次运行时长上限(秒)": 30.0,
                "_检测间隔(秒)": 0.12, "画调试框": False,
            }
            (root / "TreasureUnlockTask.json").write_text(json.dumps({"画调试框": True}), encoding="utf8")
            (root / "TreasureUnlockTriggerTask.json").write_text(json.dumps(treasure | {"_enabled": True}), encoding="utf8")
            originals = {path: path.read_bytes() for path in root.iterdir()}
            migrate_minigame_config()
            target = root / "AutoMinigameTask.json"
            expected = treasure | {"_enabled": True, "祖赞卡之梯": False, "音游": True, "宝箱开锁": True,
                                   "_input_lead_ms": 70, "_fall_time_ms": 470,
                                   "_drift_time_ms": 300, "输入延迟 (ms)": 35}
            self.assertEqual(json.loads(target.read_text(encoding="utf8")), expected)
            self.assertTrue(all(path.read_bytes() == old for path, old in originals.items()))
            changed = expected | {"_enabled": False, "祖赞卡之梯": True, "音游": False, "输入延迟 (ms)": 0}
            target.write_text(json.dumps(changed), encoding="utf8")
            migrate_minigame_config()
            self.assertEqual(json.loads(target.read_text(encoding="utf8")), changed)

    def test_minigame_clean_install_and_partial_legacy_configs(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(Config, "config_folder", folder):
            root = Path(folder)
            target = root / "AutoMinigameTask.json"
            migrate_minigame_config()
            self.assertFalse(target.exists())
            (root / "AutoJengaTriggerTask.json").write_text('{"_enabled": true}', encoding="utf8")
            migrate_minigame_config()
            self.assertEqual(json.loads(target.read_text(encoding="utf8")),
                             {"_enabled": True, "祖赞卡之梯": True, "音游": False, "宝箱开锁": False})
            target.write_text(json.dumps({"_enabled": False, "音游": True}), encoding="utf8")
            migrate_minigame_config()
            self.assertEqual(json.loads(target.read_text(encoding="utf8")),
                             {"_enabled": False, "祖赞卡之梯": True, "音游": True, "宝箱开锁": False})

    def test_collection_clean_install_uses_new_defaults(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(Config, "config_folder", folder):
            migrate_collection_switches()
            self.assertFalse((Path(folder) / "AutoPickupTask.json").exists())
            task = AutoPickupTask(Mock(), Mock())
            task.load_config()
            self.assertIs(task.config["_enabled"], False)
            self.assertIs(task.config["拾取"], True)
            self.assertIs(task.config["挖矿"], False)
            self.assertIs(task.config["砍树"], False)

    def test_collection_inherits_independent_legacy_switches(self):
        # None 表示用户没有该独立任务的配置文件。
        for states in ((False, False, False), (True, True, False), (False, None, None),
                       (None, True, None), (None, None, True)):
            with (
                self.subTest(states=states),
                tempfile.TemporaryDirectory() as folder,
                patch.object(Config, "config_folder", folder),
            ):
                root = Path(folder)
                for name, state in zip(("AutoPickupTask", "AutoMiningTask", "AutoLoggingTask"), states, strict=True):
                    if state is not None:
                        (root / f"{name}.json").write_text(json.dumps({"_enabled": state}), encoding="utf8")
                target = root / "AutoPickupTask.json"
                sources = {path: path.read_bytes() for path in root.glob("*.json") if path != target}
                migrate_collection_switches()
                expected = dict(zip(("拾取", "挖矿", "砍树"), map(bool, states), strict=True))
                expected["_enabled"] = any(states)
                self.assertEqual(json.loads(target.read_text(encoding="utf8")), expected)
                self.assertEqual({path: path.read_bytes() for path in sources}, sources)
                with patch("src.core.config_migration.write_json_file") as write:
                    migrate_collection_switches()
                    write.assert_not_called()

    def test_collection_partial_new_config_preserves_saved_values(self):
        for current in ({"_enabled": False, "砍树": False, "拾取黑名单": "商店", "自定义": ["保留"]},
                        {"_enabled": False, "砍树黑名单": "红果"}, {"拾取": False, "挖矿黑名单": "尘石"}):
            with (
                self.subTest(current=current),
                tempfile.TemporaryDirectory() as folder,
                patch.object(Config, "config_folder", folder),
            ):
                root = Path(folder)
                target = root / "AutoPickupTask.json"
                target.write_text(json.dumps(current), encoding="utf8")
                (root / "AutoMiningTask.json").write_text('{"_enabled":true}', encoding="utf8")
                (root / "AutoLoggingTask.json").write_text('{"_enabled":true}', encoding="utf8")
                migrate_collection_switches()
                self.assertEqual(json.loads(target.read_text(encoding="utf8")),
                                 {"_enabled": True, "拾取": True, "挖矿": True, "砍树": True} | current)

    def test_collection_new_settings_without_legacy_files_keep_master_default(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(Config, "config_folder", folder):
            target = Path(folder) / "AutoPickupTask.json"
            target.write_text(json.dumps({"挖矿": True, "砍树黑名单": "红果"}), encoding="utf8")
            original = target.read_bytes()
            migrate_collection_switches()
            self.assertEqual(target.read_bytes(), original)
            task = AutoPickupTask(Mock(), Mock())
            task.load_config()
            self.assertEqual(dict(task.config), task.default_config | {"_enabled": False, "挖矿": True, "砍树黑名单": "红果"})

    @unittest.skipUnless(os.name == "nt", "Windows 文件权限")
    def test_collection_config_inherits_same_acl_as_normal_config(self):
        import win32security

        with tempfile.TemporaryDirectory() as folder, patch.object(Config, "config_folder", folder):
            root = Path(folder)
            source = root / "AutoMiningTask.json"
            source.write_text('{"_enabled":true}', encoding="utf8")
            migrate_collection_switches()
            acl = win32security.DACL_SECURITY_INFORMATION

            def dacl(path):
                descriptor = win32security.GetFileSecurity(str(path), acl)
                return win32security.ConvertSecurityDescriptorToStringSecurityDescriptor(descriptor, 1, acl)

            self.assertEqual(dacl(root / "AutoPickupTask.json"), dacl(source))

    def test_collection_failed_write_keeps_original_file(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(Config, "config_folder", folder):
            root = Path(folder)
            target = root / "AutoPickupTask.json"
            target.write_text('{"_enabled":false}', encoding="utf8")
            original = target.read_bytes()
            with patch("src.core.config_migration.write_json_file", side_effect=OSError), self.assertRaises(OSError):
                migrate_collection_switches()
            self.assertEqual(target.read_bytes(), original)
            self.assertEqual(list(root.iterdir()), [target])

    def test_collection_keeps_manual_changes_and_reset_after_upgrade(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(Config, "config_folder", folder):
            root = Path(folder)
            pickup = root / "AutoPickupTask.json"
            pickup.write_text('{"_enabled":false}', encoding="utf8")
            (root / "AutoMiningTask.json").write_text('{"_enabled":true}', encoding="utf8")
            (root / "AutoLoggingTask.json").write_text('{"_enabled":true}', encoding="utf8")
            task = AutoPickupTask(Mock(), Mock())
            task.load_config()
            self.assertEqual(dict(task.config),
                             task.default_config | {"_enabled": True, "拾取": False, "挖矿": True, "砍树": True})
            for key, value in {"_enabled": False, "挖矿": False, "拾取黑名单": "低木"}.items():
                task.config[key] = value
            restarted = AutoPickupTask(Mock(), Mock())
            restarted.load_config()
            self.assertEqual(dict(restarted.config), dict(task.config))
            restarted.config.reset_to_default()
            restarted.load_config()
            self.assertEqual(dict(restarted.config), task.default_config)

    def test_migrate_config_file_keys_copies_value(self):
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            for config_dir in ("configs", "custom-configs"):
                with self.subTest(config_dir=config_dir), patch.object(Config, "config_folder", config_dir):
                    config_file = Path(Config("TestTask", {"旧键": "旧值"}).config_file)
                    migrate_config_file_keys("TestTask", {"旧键": "新键"})
                    data = json.loads(config_file.read_text(encoding="utf-8"))
                    self.assertEqual(data, {"旧键": "旧值", "新键": "旧值"})
            self.assertFalse(Path("user_data").exists())

    def test_apply_value_migrations_no_marker(self):
        from src.core.config_migration import _NO_MIGRATION

        def transform(config, new_key):
            return _NO_MIGRATION

        config = {"已存在": True}
        modified_config, modified = apply_value_migrations(config, {"新键": transform})
        self.assertFalse(modified)
        self.assertNotIn("新键", modified_config)


if __name__ == "__main__":
    unittest.main()
