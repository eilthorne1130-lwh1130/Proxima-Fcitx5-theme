from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from helpers import FakeApplier, SAMPLE_CONFIG, install_sandbox, make_paths, palette
from isoline_theme import service
from isoline_theme.apply import is_owned_theme
from isoline_theme.bundle import read_active_accent
from isoline_theme.client import (
    ClientError,
    IpcUnavailable,
    ipc_request,
    require_daemon,
    send_manual,
    status,
)
from isoline_theme.installer import (
    CONFIG_KEYS,
    InstallerError,
    edit_config_text,
    install,
    read_top_level_values,
    uninstall,
)
from isoline_theme.lock import FileLock, LockBusy
from isoline_theme.paths import OWNER_FILENAME


class ConfigEditTests(unittest.TestCase):
    def test_preserves_everything_else(self) -> None:
        text = SAMPLE_CONFIG
        new, originals = edit_config_text(
            text, {"Theme": "proxima-isoline", "DarkTheme": "proxima-isoline"}
        )
        self.assertEqual(originals, {"Theme": "default", "DarkTheme": "default-dark"})
        self.assertIn("# user-maintained classicui settings\n", new)
        self.assertIn('Font="Sans 10"\n', new)
        self.assertIn("UseDarkTheme=False\n", new)
        self.assertIn("WheelForPaging=True\n", new)
        self.assertEqual(
            read_top_level_values(new, CONFIG_KEYS),
            {"Theme": "proxima-isoline", "DarkTheme": "proxima-isoline"},
        )
        # Only the two value tokens differ.
        old_lines = text.splitlines()
        new_lines = new.splitlines()
        self.assertEqual(len(old_lines), len(new_lines))
        changed = [i for i, (a, b) in enumerate(zip(old_lines, new_lines)) if a != b]
        self.assertEqual([old_lines[i].split("=")[0] for i in changed], ["Theme", "DarkTheme"])

    def test_absent_keys_are_added_at_root_and_deleted(self) -> None:
        text = "# only a comment\nFont=\"Sans 10\"\n[SomeSection]\nTheme=keep-me\n"
        new, originals = edit_config_text(text, {"Theme": "proxima-isoline"})
        self.assertIsNone(originals["Theme"])
        self.assertEqual(
            new,
            '# only a comment\nFont="Sans 10"\nTheme=proxima-isoline\n[SomeSection]\nTheme=keep-me\n',
        )
        restored, _ = edit_config_text(new, {"Theme": None})
        self.assertEqual(restored, text)

    def test_empty_config_and_missing_newline(self) -> None:
        new, originals = edit_config_text("", {"Theme": "x", "DarkTheme": "y"})
        self.assertEqual(originals, {"Theme": None, "DarkTheme": None})
        self.assertEqual(new, "Theme=x\nDarkTheme=y\n")
        new2, _ = edit_config_text("Font=abc", {"Theme": "x"})
        self.assertEqual(new2, "Font=abc\nTheme=x\n")

    def test_duplicate_keys_all_replaced(self) -> None:
        text = "Theme=one\nFont=A\nTheme=two\n"
        new, originals = edit_config_text(text, {"Theme": "ours"})
        self.assertEqual(originals["Theme"], "two")
        self.assertEqual(read_top_level_values(new, ["Theme"])["Theme"], "ours")
        self.assertNotIn("Theme=one", new)
        self.assertNotIn("Theme=two", new)


class InstallerSandboxTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.paths = make_paths(self.tmp)
        self.palette = palette()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_install_preserves_config_and_creates_owned_files(self) -> None:
        original = self.paths.fcitx_config.read_text(encoding="utf-8")
        self.paths.fcitx_config.chmod(0o600)
        summary = install_sandbox(self.paths)
        self.assertTrue(summary["installed"])
        self.assertEqual(summary["active_accent"], "sage")
        new = self.paths.fcitx_config.read_text(encoding="utf-8")
        self.assertEqual(
            read_top_level_values(new, CONFIG_KEYS),
            {"Theme": "proxima-isoline", "DarkTheme": "proxima-isoline"},
        )
        self.assertEqual(
            new.replace("proxima-isoline", "default").replace(
                "DarkTheme=default", "DarkTheme=default-dark"
            ).replace("DarkTheme=default-dark-dark", "DarkTheme=default-dark"),
            original,
        )
        backup = Path(summary["config"]["backup"])
        self.assertTrue(backup.is_file())
        self.assertEqual(backup.read_text(encoding="utf-8"), original)
        self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.paths.fcitx_config.stat().st_mode & 0o777, 0o600)
        self.assertTrue(is_owned_theme(self.paths.theme_dir))
        self.assertTrue((self.paths.theme_dir / ".isoline-theme-owner").is_file())
        self.assertEqual(read_active_accent(self.paths.theme_conf), "sage")
        self.assertTrue(self.paths.variants_dir.joinpath("theme-rose.conf").is_file())
        self.assertTrue(self.paths.launcher.is_symlink())
        self.assertEqual(self.paths.launcher.resolve(), (self.paths.app_dir / "bin" / "isoline-theme").resolve())
        self.assertTrue((self.paths.app_dir / "src" / "isoline_theme" / "cli.py").is_file())
        unit = self.paths.unit_file.read_text(encoding="utf-8")
        self.assertIn("# Managed by Proxima-Fcitx5-theme", unit)
        self.assertIn(str(self.paths.app_dir / "bin" / "isoline-theme"), unit)
        self.assertNotIn("/home/eilthorne", unit)
        self.assertIn("WantedBy=default.target", unit)
        self.assertIn("Restart=on-failure", unit)
        record = json.loads(self.paths.install_record.read_text(encoding="utf-8"))
        self.assertEqual(record["config"]["originals"], {"Theme": "default", "DarkTheme": "default-dark"})
        self.assertEqual(self.paths.install_record.stat().st_mode & 0o777, 0o600)

    def test_reinstall_preserves_original_backup_and_current_accent(self) -> None:
        first = install_sandbox(self.paths)
        backup = Path(first["config"]["backup"])
        backup_bytes = backup.read_bytes()
        # Simulate rotation to amber and reinstall.
        (self.paths.theme_conf).write_text(
            (self.paths.bundle_dir / "variants" / "theme-amber.conf").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        second = install_sandbox(self.paths)
        self.assertEqual(second["active_accent"], "amber")
        self.assertEqual(second["config"]["backup"], str(backup))
        self.assertEqual(second["config"]["originals"], {"Theme": "default", "DarkTheme": "default-dark"})
        self.assertEqual(backup.read_bytes(), backup_bytes)
        self.assertEqual(len(list(self.paths.backups_dir.glob("*.bak"))), 1)
        self.assertEqual(read_active_accent(self.paths.theme_conf), "amber")

    def test_foreign_theme_directory_is_never_overwritten(self) -> None:
        self.paths.theme_dir.mkdir(parents=True)
        marker = self.paths.theme_dir / "theme.conf"
        marker.write_text("# someone else's theme\n", encoding="utf-8")
        original_conf = self.paths.fcitx_config.read_text(encoding="utf-8")
        with self.assertRaises(InstallerError):
            install_sandbox(self.paths)
        self.assertEqual(marker.read_text(encoding="utf-8"), "# someone else's theme\n")
        self.assertEqual(self.paths.fcitx_config.read_text(encoding="utf-8"), original_conf)
        self.assertFalse(self.paths.app_dir.exists())

    def test_foreign_launcher_or_unit_is_not_overwritten(self) -> None:
        self.paths.bin_dir.mkdir(parents=True)
        self.paths.launcher.write_text("#!/bin/sh\necho mine\n", encoding="utf-8")
        with self.assertRaises(InstallerError):
            install_sandbox(self.paths)
        self.assertEqual(self.paths.launcher.read_text(encoding="utf-8"), "#!/bin/sh\necho mine\n")
        self.paths.launcher.unlink()
        self.paths.unit_dir.mkdir(parents=True)
        self.paths.unit_file.write_text("[Unit]\nDescription=mine\n", encoding="utf-8")
        with self.assertRaises(InstallerError):
            install_sandbox(self.paths)
        self.assertIn("Description=mine", self.paths.unit_file.read_text(encoding="utf-8"))

    def test_config_absent_is_created_and_removed_keys_on_uninstall(self) -> None:
        self.paths.fcitx_config.unlink()
        summary = install_sandbox(self.paths)
        text = self.paths.fcitx_config.read_text(encoding="utf-8")
        self.assertEqual(
            read_top_level_values(text, CONFIG_KEYS),
            {"Theme": "proxima-isoline", "DarkTheme": "proxima-isoline"},
        )
        self.assertIsNone(summary["config"]["backup"])
        self.assertEqual(summary["config"]["originals"], {"Theme": None, "DarkTheme": None})
        result = uninstall(self.paths, self.palette, manage_service=False, reload_fcitx=False)
        self.assertTrue(result["removed"])
        after = self.paths.fcitx_config.read_text(encoding="utf-8")
        self.assertEqual(read_top_level_values(after, CONFIG_KEYS), {"Theme": None, "DarkTheme": None})

    def test_uninstall_restores_only_values_still_owned(self) -> None:
        install_sandbox(self.paths)
        text = self.paths.fcitx_config.read_text(encoding="utf-8")
        # User explicitly changes Theme later; uninstall must respect that.
        lines = text.splitlines(keepends=True)
        lines = [
            "Theme=my-own-theme\n" if line.startswith("Theme=") else line
            for line in lines
        ]
        self.paths.fcitx_config.write_text("".join(lines), encoding="utf-8")
        result = uninstall(self.paths, self.palette, manage_service=False, reload_fcitx=False)
        self.assertTrue(result["removed"])
        values = read_top_level_values(
            self.paths.fcitx_config.read_text(encoding="utf-8"), CONFIG_KEYS
        )
        self.assertEqual(values, {"Theme": "my-own-theme", "DarkTheme": "default-dark"})
        self.assertFalse(self.paths.theme_dir.exists())
        self.assertFalse(self.paths.app_dir.exists())
        self.assertFalse(self.paths.launcher.is_symlink())
        self.assertFalse(self.paths.unit_file.exists())
        # Backup remains by default, the old rotation state is cleared, and a
        # second uninstall is a no-op.
        self.assertTrue(list(self.paths.backups_dir.glob("*.bak")))
        self.assertFalse(self.paths.state_file.exists())
        again = uninstall(self.paths, self.palette, manage_service=False, reload_fcitx=False)
        self.assertFalse(again["removed"])

    def test_fresh_install_after_uninstall_starts_from_sage(self) -> None:
        install_sandbox(self.paths)
        (self.paths.theme_conf).write_text(
            (self.paths.bundle_dir / "variants" / "theme-rose.conf").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        uninstall(self.paths, self.palette, manage_service=False, reload_fcitx=False)
        summary = install_sandbox(self.paths)
        self.assertEqual(summary["active_accent"], "sage")
        self.assertEqual(read_active_accent(self.paths.theme_conf), "sage")

    def test_uninstall_purge_removes_state_and_backup(self) -> None:
        install_sandbox(self.paths)
        result = uninstall(
            self.paths, self.palette, manage_service=False, reload_fcitx=False, purge=True
        )
        self.assertTrue(result["removed"])
        self.assertFalse(self.paths.state_dir.exists())
        self.assertFalse(self.paths.backups_dir.exists())

    def test_unit_rendering_uses_user_paths(self) -> None:
        unit = service.render_unit(self.paths)
        self.assertIn('ExecStart="' + str(self.paths.app_dir / "bin" / "isoline-theme") + '" daemon', unit)
        self.assertIn("Restart=on-failure", unit)
        self.assertIn("TimeoutStopSec=5", unit)
        self.assertNotIn("DynamicUser", unit)

    def test_lock_is_exclusive(self) -> None:
        self.paths.ensure_state_dirs()
        one = FileLock(self.paths.lock_file)
        two = FileLock(self.paths.lock_file)
        one.acquire()
        with self.assertRaises(LockBusy):
            two.acquire()
        one.release()
        two.acquire()
        two.release()


class ClientFallbackTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.paths = make_paths(self.tmp)
        self.palette = palette()
        install_sandbox(self.paths)
        self.applier = FakeApplier(self.paths)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_direct_manual_commands_without_daemon(self) -> None:
        res = send_manual(self.paths, self.palette, "next", apply_fn=self.applier)
        self.assertTrue(res["direct"])
        self.assertEqual(res["accent"], "glacier")
        self.assertIsNone(res["next_in_seconds"])
        res2 = send_manual(self.paths, self.palette, "set", "薰衣草紫", apply_fn=self.applier)
        self.assertEqual(res2["accent"], "lavender")
        res3 = send_manual(self.paths, self.palette, "default", apply_fn=self.applier)
        self.assertEqual(res3["accent"], "sage")
        data = status(self.paths, self.palette)
        self.assertFalse(data["daemon_running"])
        self.assertEqual(data["accent"]["id"], "sage")

    def test_pause_requires_daemon(self) -> None:
        with self.assertRaises(ClientError):
            require_daemon(self.paths, {"cmd": "pause"})
        with self.assertRaises(IpcUnavailable):
            ipc_request(str(self.paths.socket_file), {"cmd": "ping"}, timeout=0.2)

    def test_direct_failure_reports_error_and_keeps_accent(self) -> None:
        self.applier.fail_next = True
        res = send_manual(self.paths, self.palette, "next", apply_fn=self.applier)
        self.assertFalse(res["ok"])
        self.assertEqual(res["accent"], "sage")

    def test_direct_command_respects_paused_flag(self) -> None:
        from isoline_theme.state import load_state, save_state

        state, _ = load_state(self.paths.state_file, self.palette)
        state.paused = True
        save_state(self.paths.state_file, state)
        res = send_manual(self.paths, self.palette, "next", apply_fn=self.applier)
        self.assertTrue(res["paused"])
        self.assertEqual(res["accent"], "glacier")


if __name__ == "__main__":
    unittest.main()
