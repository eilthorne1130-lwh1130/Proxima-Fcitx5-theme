"""End-to-end tests for the one-click shell entry points (install.sh / uninstall.sh).

These run the real shell scripts in an isolated HOME with --no-service and
--no-reload, so they never touch the user's Fcitx, systemd or config.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from helpers import ROOT, SAMPLE_CONFIG, env_for, make_paths
from isoline_theme.bundle import read_active_accent
from isoline_theme.installer import CONFIG_KEYS, read_top_level_values

BASH = shutil.which("bash") or "/bin/bash"
INSTALL_SCRIPT = ROOT / "install.sh"
UNINSTALL_SCRIPT = ROOT / "uninstall.sh"
SCRIPTS_INSTALL = ROOT / "scripts" / "install.sh"

TARBALL_TOOLS = (
    "bash",
    "python3",
    "curl",
    "tar",
    "gzip",
    "mktemp",
    "mkdir",
    "rm",
    "dirname",
    "ls",
)

IGNORE = shutil.ignore_patterns(
    ".git", "__pycache__", ".pytest_cache", "*.pyc", "*.tmp", "Proxima-Fcitx5-theme"
)


def _run_git(*args: str, cwd: Path | None = None) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )
    return proc.stdout.strip()


class OneClickScriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._remote_tmp = tempfile.TemporaryDirectory()
        base = Path(cls._remote_tmp.name)
        pkg_dir = base / "pkg" / "Proxima-Fcitx5-theme-main"
        shutil.copytree(ROOT, pkg_dir, ignore=IGNORE)
        cls.tarball = base / "proxima.tar.gz"
        subprocess.run(
            ["tar", "-czf", str(cls.tarball), "-C", str(base / "pkg"), pkg_dir.name],
            check=True,
            timeout=60,
        )
        cls.work = base / "work"
        shutil.copytree(pkg_dir, cls.work)
        if shutil.which("git"):
            _run_git("init", "-q", "-b", "main", cwd=cls.work)
            _run_git("add", "-A", cwd=cls.work)
            _run_git(
                "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                "commit", "-qm", "initial", cwd=cls.work,
            )
            cls.remote = base / "remote.git"
            _run_git("clone", "-q", "--bare", str(cls.work), str(cls.remote))
        else:
            cls.remote = None

    @classmethod
    def tearDownClass(cls) -> None:
        cls._remote_tmp.cleanup()

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.paths = make_paths(self.tmp)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_local(
        self, args: list[str], *, script: Path = INSTALL_SCRIPT, extra: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [BASH, str(script), *args],
            cwd=str(self.tmp),
            env=env_for(self.paths, extra=extra),
            capture_output=True,
            text=True,
            timeout=60,
        )

    def run_piped(
        self, args: list[str], *, extra: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        with open(INSTALL_SCRIPT, "rb") as handle:
            return subprocess.run(
                [BASH, "-s", "--", *args],
                stdin=handle,
                cwd=str(self.tmp),
                env=env_for(self.paths, extra=extra),
                capture_output=True,
                text=True,
                timeout=60,
            )

    def assert_installed(self, accent: str = "sage") -> None:
        values = read_top_level_values(
            self.paths.fcitx_config.read_text(encoding="utf-8"), CONFIG_KEYS
        )
        self.assertEqual(values, {"Theme": "proxima-isoline", "DarkTheme": "proxima-isoline"})
        self.assertEqual(read_active_accent(self.paths.theme_conf), accent)
        self.assertTrue(self.paths.launcher.is_symlink())
        self.assertEqual(
            self.paths.launcher.resolve(),
            (self.paths.app_dir / "bin" / "isoline-theme").resolve(),
        )
        self.assertTrue((self.paths.theme_dir / ".isoline-theme-owner").is_file())
        self.assertTrue((self.paths.app_dir / "src" / "isoline_theme" / "installer.py").is_file())
        self.assertIn("# Managed by Proxima-Fcitx5-theme", self.paths.unit_file.read_text(encoding="utf-8"))

    def test_local_checkout_install_update_and_uninstall(self) -> None:
        original = self.paths.fcitx_config.read_text(encoding="utf-8")
        self.assertEqual(original, SAMPLE_CONFIG)

        first = self.run_local(["--no-service", "--no-reload"])
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("一键安装（本地仓库", first.stdout)
        self.assertIn("已安装", first.stdout)
        self.assert_installed("sage")
        backup = Path(
            json.loads(
                self.paths.install_record.read_text(encoding="utf-8")
            )["config"]["backup"]
        )
        self.assertEqual(backup.read_text(encoding="utf-8"), original)

        # Simulate a rotation to amber, then update through the legacy
        # scripts/install.sh entry point: backup, originals and accent survive.
        self.paths.theme_conf.write_text(
            (ROOT / "dist" / "proxima-isoline" / "variants" / "theme-amber.conf").read_text(
                encoding="utf-8"
            ),
            encoding="utf-8",
        )
        second = self.run_local(["--no-service", "--no-reload"], script=SCRIPTS_INSTALL)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assert_installed("amber")
        record = json.loads(
            self.paths.install_record.read_text(encoding="utf-8")
        )
        self.assertEqual(record["config"]["backup"], str(backup))
        self.assertEqual(
            record["config"]["originals"], {"Theme": "default", "DarkTheme": "default-dark"}
        )
        self.assertEqual(len(list(self.paths.backups_dir.glob("*.bak"))), 1)

        removed = self.run_local(["--purge", "--no-service"], script=UNINSTALL_SCRIPT)
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertIn("已卸载", removed.stdout)
        self.assertEqual(self.paths.fcitx_config.read_text(encoding="utf-8"), original)
        self.assertFalse(self.paths.theme_dir.exists())
        self.assertFalse(self.paths.app_dir.exists())
        self.assertFalse(self.paths.launcher.is_symlink())
        self.assertFalse(self.paths.unit_file.exists())
        self.assertFalse(self.paths.state_dir.exists())

    @unittest.skipUnless(shutil.which("git"), "git is required for the clone test")
    def test_piped_install_clones_updates_and_refuses_foreign_directory(self) -> None:
        assert self.remote is not None
        cache = self.tmp / "src-cache"
        args = [
            "--repo-url",
            self.remote.as_uri(),
            "--source-dir",
            str(cache),
            "--no-service",
            "--no-reload",
        ]
        first = self.run_piped(args)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("已安装", first.stdout)
        self.assert_installed("sage")
        self.assertTrue((cache / ".git").is_dir())
        self.assertEqual(
            _run_git("remote", "get-url", "origin", cwd=cache), self.remote.as_uri()
        )
        head1 = _run_git("rev-parse", "HEAD", cwd=cache)

        # A new upstream commit is picked up by running the piped installer again.
        (self.work / "README.md").write_text(
            (self.work / "README.md").read_text(encoding="utf-8") + "\n<!-- update -->\n",
            encoding="utf-8",
        )
        _run_git(
            "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "commit", "-qam", "second", cwd=self.work,
        )
        _run_git("push", "-q", str(self.remote), "main", cwd=self.work)
        head2_remote = _run_git("rev-parse", "HEAD", cwd=self.work)

        second = self.run_piped(args)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("已安装", second.stdout)
        self.assertEqual(_run_git("rev-parse", "HEAD", cwd=cache), head2_remote)
        self.assertNotEqual(head1, head2_remote)
        self.assert_installed("sage")

        # An existing directory that is not our git checkout is never touched.
        foreign = self.tmp / "foreign"
        foreign.mkdir()
        (foreign / "keep.txt").write_text("mine\n", encoding="utf-8")
        conflict = self.run_piped(
            [
                "--repo-url",
                self.remote.as_uri(),
                "--source-dir",
                str(foreign),
                "--no-service",
                "--no-reload",
            ]
        )
        self.assertNotEqual(conflict.returncode, 0)
        self.assertIn("拒绝覆盖", conflict.stderr)
        self.assertEqual((foreign / "keep.txt").read_text(encoding="utf-8"), "mine\n")

        # A git repository that is not this project's remote is also refused.
        other_repo = self.tmp / "other-repo"
        other_repo.mkdir()
        _run_git("init", "-q", "-b", "main", cwd=other_repo)
        (other_repo / "palette.json").write_text("{}\n", encoding="utf-8")
        _run_git("add", "palette.json", cwd=other_repo)
        _run_git(
            "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "commit", "-qm", "other", cwd=other_repo,
        )
        other = self.run_piped(
            [
                "--repo-url",
                self.remote.as_uri(),
                "--source-dir",
                str(other_repo),
                "--no-service",
                "--no-reload",
            ]
        )
        self.assertNotEqual(other.returncode, 0)
        self.assertIn("属于其他 Git 仓库", other.stderr)
        self.assertEqual((other_repo / "palette.json").read_text(encoding="utf-8"), "{}\n")

    def test_piped_install_tarball_fallback_without_git(self) -> None:
        bindir = self.tmp / "bin"
        bindir.mkdir()
        for name in TARBALL_TOOLS:
            found = shutil.which(name)
            if not found and name != "curl":
                self.skipTest(f"{name} not available")
            if found:
                os.symlink(found, bindir / name)
        if not (bindir / "curl").exists() and not shutil.which("wget"):
            self.skipTest("curl or wget is required")
        tmpdir = self.tmp / "tmp-tarball"
        tmpdir.mkdir()
        cache = self.tmp / "should-not-be-created"
        proc = self.run_piped(
            ["--source-dir", str(cache), "--no-service", "--no-reload"],
            extra={
                "PATH": str(bindir),
                "TMPDIR": str(tmpdir),
                "PROXIMA_TARBALL_URL": self.tarball.as_uri(),
            },
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("未找到 git，改用压缩包下载安装源", proc.stdout)
        self.assertIn("已安装", proc.stdout)
        self.assert_installed("sage")
        self.assertFalse(cache.exists())
        self.assertEqual(list(tmpdir.iterdir()), [])

    def test_help_unknown_option_and_noop_uninstall(self) -> None:
        original = self.paths.fcitx_config.read_text(encoding="utf-8")
        help_result = self.run_local(["--help"])
        self.assertEqual(help_result.returncode, 0, help_result.stderr)
        self.assertIn("用法", help_result.stdout)
        self.assertIn("--no-service", help_result.stdout)
        self.assertEqual(self.paths.fcitx_config.read_text(encoding="utf-8"), original)
        self.assertFalse(self.paths.theme_dir.exists())

        uninstall_help = self.run_local(["--help"], script=UNINSTALL_SCRIPT)
        self.assertEqual(uninstall_help.returncode, 0, uninstall_help.stderr)
        self.assertIn("用法", uninstall_help.stdout)

        bad = self.run_local(["--definitely-unknown"])
        self.assertEqual(bad.returncode, 2)
        self.assertIn("未知选项", bad.stderr)
        self.assertFalse(self.paths.theme_dir.exists())

        missing_value = self.run_local(["--ref"])
        self.assertEqual(missing_value.returncode, 2)
        self.assertIn("需要一个参数", missing_value.stderr)

        noop = self.run_local(["--no-service"], script=UNINSTALL_SCRIPT)
        self.assertEqual(noop.returncode, 0, noop.stderr)
        self.assertIn("未发现本项目的用户级安装", noop.stdout)


if __name__ == "__main__":
    unittest.main()
