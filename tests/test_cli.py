from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from helpers import (
    env_for,
    install_sandbox,
    make_paths,
    palette,
    run_cli,
    write_fake_busctl,
)
from isoline_theme.bundle import read_active_accent


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.paths = make_paths(self.tmp)
        install_sandbox(self.paths)
        self.fake_bin = self.tmp / "bin"
        write_fake_busctl(self.fake_bin)
        self.log = self.tmp / "busctl.log"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def cli(self, *args: str, owned: str = "0", extra: dict[str, str] | None = None):
        merged = {"FAKE_FCITX_OWNED": owned, "FAKE_BUSCTL_LOG": str(self.log)}
        if extra:
            merged.update(extra)
        return run_cli(self.paths, list(args), path_prefix=self.fake_bin, extra=merged)

    def test_help_and_version(self) -> None:
        res = self.cli("--help")
        self.assertEqual(res.returncode, 0)
        for word in ("status", "pause", "resume", "next", "set", "default", "doctor"):
            self.assertIn(word, res.stdout)
        res = self.cli()
        self.assertEqual(res.returncode, 0)
        self.assertIn("Proxima-Fcitx5-theme", res.stdout)
        res = self.cli("--version")
        self.assertEqual(res.returncode, 0)
        self.assertIn("isoline-theme", res.stdout)

    def test_direct_color_switch_uses_fake_bus_without_activating_fcitx(self) -> None:
        res = self.cli("set", "冰蓝")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("Glacier", res.stdout)
        self.assertIn("服务未运行", res.stdout)
        self.assertNotIn("暂停", res.stdout)
        self.assertEqual(read_active_accent(self.paths.theme_conf), "glacier")
        calls = self.log.read_text(encoding="utf-8")
        self.assertIn("NameHasOwner", calls)
        self.assertNotIn("ReloadAddonConfig", calls)

        res = self.cli("next")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("Lavender", res.stdout)
        self.assertEqual(read_active_accent(self.paths.theme_conf), "lavender")

        res = self.cli("default")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(read_active_accent(self.paths.theme_conf), "sage")

    def test_direct_switch_reloads_when_fcitx_present(self) -> None:
        res = self.cli("next", owned="1")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("已通知 Fcitx5", res.stdout)
        calls = self.log.read_text(encoding="utf-8")
        self.assertIn("ReloadAddonConfig", calls)

    def test_status_and_list_when_stopped(self) -> None:
        self.cli("set", "rose")
        res = self.cli("status")
        self.assertEqual(res.returncode, 0)
        self.assertIn("Rose", res.stdout)
        self.assertIn("自动轮换已停止", res.stdout)
        self.assertIn("间隔：60 秒", res.stdout)
        res = self.cli("list")
        self.assertEqual(res.returncode, 0)
        lines = [line for line in res.stdout.splitlines() if "Rose" in line]
        self.assertTrue(lines and "●" in lines[0])

    def test_invalid_color_and_daemon_only_commands(self) -> None:
        res = self.cli("set", "blue")
        self.assertEqual(res.returncode, 1)
        self.assertIn("未知颜色", res.stderr)
        self.assertEqual(read_active_accent(self.paths.theme_conf), "sage")
        res = self.cli("pause")
        self.assertEqual(res.returncode, 1)
        self.assertIn("未运行", res.stderr)
        res = self.cli("resume")
        self.assertEqual(res.returncode, 1)
        res = self.cli("not-a-command")
        self.assertEqual(res.returncode, 2)
        self.assertIn("错误", res.stderr)

    def test_daemon_help_is_rejected_without_starting(self) -> None:
        res = self.cli("daemon", "--help")
        self.assertEqual(res.returncode, 2)
        self.assertIn("daemon", res.stderr)
        self.assertFalse(self.paths.socket_file.exists())

    def test_doctor_does_not_require_fcitx_to_be_running(self) -> None:
        res = self.cli("doctor")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("主题安装", res.stdout)
        self.assertIn("classicui.conf", res.stdout)
        self.assertIn("Fcitx5 未运行", res.stdout)

    def test_people_can_use_chinese_and_english_names(self) -> None:
        for name, expected in (("琥珀", "amber"), ("Rose", "rose"), ("#8ABFA3", "sage")):
            res = self.cli("set", name)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(read_active_accent(self.paths.theme_conf), expected)


if __name__ == "__main__":
    unittest.main()
