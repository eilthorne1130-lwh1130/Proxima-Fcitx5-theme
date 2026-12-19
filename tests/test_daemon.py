from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from helpers import (
    ROOT,
    env_for,
    install_sandbox,
    make_paths,
    palette,
    write_fake_busctl,
)
from isoline_theme.bundle import read_active_accent
from isoline_theme.client import IpcCommandError, ipc_request


class DaemonIpcTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.paths = make_paths(self.tmp)
        install_sandbox(self.paths)
        self.palette = palette()
        self.fake_bin = self.tmp / "bin"
        write_fake_busctl(self.fake_bin)
        self.bus_log = self.tmp / "busctl.log"
        self.procs: list[subprocess.Popen] = []

    def tearDown(self) -> None:
        for proc in self.procs:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
        self._tmp.cleanup()

    def _env(self, **extra: str) -> dict[str, str]:
        defaults = {
            "FAKE_BUSCTL_LOG": str(self.bus_log),
            "FAKE_FCITX_OWNED": "1",
        }
        defaults.update(extra)
        return env_for(self.paths, path_prefix=self.fake_bin, extra=defaults)

    def _start_daemon(self, **extra: str) -> subprocess.Popen:
        log_path = self.tmp / f"daemon-{len(self.procs)}.log"
        with open(log_path, "w", encoding="utf-8") as log:
            proc = subprocess.Popen(
                [sys.executable, "-m", "isoline_theme.cli", "daemon"],
                cwd=str(ROOT),
                env=self._env(**extra),
                stdout=log,
                stderr=log,
            )
        self.procs.append(proc)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                break
            try:
                ipc_request(str(self.paths.socket_file), {"cmd": "ping"}, timeout=0.3)
                return proc
            except Exception:
                time.sleep(0.05)
        raise AssertionError("daemon did not become ready; see " + str(self.tmp / f"daemon-{len(self.procs)-1}.log"))

    def _stop(self, proc: subprocess.Popen) -> None:
        proc.send_signal(signal.SIGTERM)
        rc = proc.wait(timeout=8)
        self.assertEqual(rc, 0)

    def _bus_calls(self) -> list[str]:
        if not self.bus_log.exists():
            return []
        return self.bus_log.read_text(encoding="utf-8").splitlines()

    def test_status_pause_manual_and_clean_shutdown(self) -> None:
        proc = self._start_daemon()
        st = ipc_request(str(self.paths.socket_file), {"cmd": "status"})
        self.assertEqual(st["accent"]["id"], "sage")
        self.assertFalse(st["paused"])
        self.assertGreater(st["next_in_seconds"], 0)
        self.assertLessEqual(st["next_in_seconds"], 60)
        self.assertEqual(st["pid"], proc.pid)
        self.assertTrue(any("NameHasOwner" in c for c in self._bus_calls()))
        self.assertTrue(any("ReloadAddonConfig" in c for c in self._bus_calls()))
        reload_calls = [c for c in self._bus_calls() if "ReloadAddonConfig" in c]
        self.assertEqual(len(reload_calls), 1)

        nxt = ipc_request(str(self.paths.socket_file), {"cmd": "next"})
        self.assertEqual(nxt["accent"], "glacier")
        self.assertEqual(nxt["apply"]["status"], "applied")
        self.assertEqual(read_active_accent(self.paths.theme_conf), "glacier")
        self.assertEqual(len([c for c in self._bus_calls() if "ReloadAddonConfig" in c]), 2)

        paused = ipc_request(str(self.paths.socket_file), {"cmd": "pause"})
        self.assertTrue(paused["paused"])
        remaining = paused["remaining_seconds"]
        self.assertGreater(remaining, 0)
        self.assertLessEqual(remaining, 60)
        st = ipc_request(str(self.paths.socket_file), {"cmd": "status"})
        self.assertTrue(st["paused"])
        self.assertAlmostEqual(st["next_in_seconds"], remaining, delta=1.0)

        while_paused = ipc_request(str(self.paths.socket_file), {"cmd": "next"})
        self.assertEqual(while_paused["accent"], "lavender")
        self.assertTrue(while_paused["paused"])
        self.assertAlmostEqual(while_paused["next_in_seconds"], remaining, delta=1.0)

        resumed = ipc_request(str(self.paths.socket_file), {"cmd": "resume"})
        self.assertFalse(resumed["paused"])
        self.assertGreater(resumed["next_in_seconds"], 0)

        with self.assertRaises(IpcCommandError):
            ipc_request(str(self.paths.socket_file), {"cmd": "set", "accent": "not-a-color"})
        with self.assertRaises(IpcCommandError):
            ipc_request(str(self.paths.socket_file), {"cmd": "nope"})

        self._stop(proc)
        self.assertFalse(self.paths.socket_file.exists())
        self.assertTrue(self.paths.state_file.exists())
        data = json.loads(self.paths.state_file.read_text(encoding="utf-8"))
        self.assertEqual(data["accent"], "lavender")
        self.assertFalse(data["paused"])

    def test_second_daemon_exits_and_restart_preserves_accent(self) -> None:
        first = self._start_daemon()
        second = subprocess.run(
            [sys.executable, "-m", "isoline_theme.cli", "daemon"],
            cwd=str(ROOT),
            env=self._env(),
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(second.returncode, 0)
        self.assertIn("已在运行", second.stderr + second.stdout)
        self.assertIsNone(first.poll())
        st = ipc_request(str(self.paths.socket_file), {"cmd": "set", "accent": "amber"})
        self.assertEqual(st["accent"], "amber")
        self._stop(first)

        third = self._start_daemon()
        st2 = ipc_request(str(self.paths.socket_file), {"cmd": "status"})
        self.assertEqual(st2["accent"]["id"], "amber")
        self.assertFalse(st2["paused"])
        self.assertGreater(st2["next_in_seconds"], 0)
        self.assertLessEqual(st2["next_in_seconds"], 60)
        self._stop(third)

    def test_paused_state_survives_restart(self) -> None:
        first = self._start_daemon()
        ipc_request(str(self.paths.socket_file), {"cmd": "pause"})
        self._stop(first)
        second = self._start_daemon()
        st = ipc_request(str(self.paths.socket_file), {"cmd": "status"})
        self.assertTrue(st["paused"])
        self.assertIsNotNone(st["next_in_seconds"])
        self.assertLessEqual(st["next_in_seconds"], 60)
        self.assertGreater(st["next_in_seconds"], 0)
        self._stop(second)

    def test_fcitx_absent_is_deferred_and_never_auto_activated(self) -> None:
        proc = self._start_daemon(FAKE_FCITX_OWNED="0")
        st = ipc_request(str(self.paths.socket_file), {"cmd": "status"})
        self.assertEqual(st["last_apply"]["status"], "deferred")
        calls = self._bus_calls()
        self.assertTrue(any("NameHasOwner" in c for c in calls))
        self.assertFalse(any("ReloadAddonConfig" in c for c in calls))
        nxt = ipc_request(str(self.paths.socket_file), {"cmd": "next"})
        self.assertEqual(nxt["apply"]["status"], "deferred")
        self.assertEqual(nxt["accent"], "glacier")
        self.assertEqual(read_active_accent(self.paths.theme_conf), "glacier")
        self.assertFalse(any("ReloadAddonConfig" in c for c in self._bus_calls()))
        self._stop(proc)


if __name__ == "__main__":
    unittest.main()
