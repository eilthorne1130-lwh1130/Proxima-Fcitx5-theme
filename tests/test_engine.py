from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from helpers import FakeApplier, FakeClock, make_paths, palette
from isoline_theme.apply import ApplyResult
from isoline_theme.engine import EngineHooks, RotationEngine
from isoline_theme.palette import load_palette


class EngineTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.paths = make_paths(self.tmp, config_text=None)
        self.palette = palette()
        self.clock = FakeClock(1000.0)
        self.applier = FakeApplier(self.paths, self.clock)
        self.hooks = EngineHooks(clock=self.clock.monotonic, wall=self.clock.wall)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def engine(self, applier=None) -> RotationEngine:
        return RotationEngine(
            self.paths,
            self.palette,
            hooks=self.hooks,
            apply_fn=applier or self.applier,
        )


class RotationTests(EngineTestBase):
    def test_start_then_exact_sixty_second_order(self) -> None:
        eng = self.engine()
        info = eng.start()
        self.assertEqual(info["accent"], "sage")
        self.assertEqual(self.applier.calls, ["sage"])
        self.assertAlmostEqual(eng.time_until(), 60.0)

        self.clock.advance(59.999)
        self.assertIsNone(eng.tick())
        self.assertEqual(self.applier.calls, ["sage"])

        expected = ["glacier", "lavender", "amber", "rose", "sage"]
        for step, target in enumerate(expected, start=1):
            self.clock.advance(60.0 if step > 1 else 0.001)
            result = eng.tick()
            self.assertIsNotNone(result, step)
            self.assertEqual(result.accent, target)
            self.assertEqual(eng.state.accent, target)
            self.assertAlmostEqual(eng.time_until(), 60.0)
        self.assertEqual(
            self.applier.calls,
            ["sage", "glacier", "lavender", "amber", "rose", "sage"],
        )
        # Actual switch timestamps are exactly one interval apart (with the
        # 1 ms needed to cross the first deadline after 59.999).
        self.assertEqual(eng.state.last_switch_at, self.clock.wall())

    def test_missed_ticks_advance_once_and_never_burst(self) -> None:
        eng = self.engine()
        eng.start()
        self.clock.advance(500.0)
        res = eng.tick()
        self.assertEqual(res.accent, "glacier")
        self.assertEqual(self.applier.calls, ["sage", "glacier"])
        self.assertAlmostEqual(eng.time_until(), 60.0)
        self.assertIsNone(eng.tick())
        self.assertEqual(self.applier.calls, ["sage", "glacier"])

    def test_start_adopts_theme_marker_and_reapplies(self) -> None:
        eng = self.engine()
        eng.start()
        eng.manual_set("lavender")
        # Simulate a crash after theme.conf changed but before state persisted.
        self.paths.theme_conf.write_text("# isoline-theme accent: amber\n", encoding="utf-8")
        before = list(self.applier.calls)
        eng2 = self.engine()
        info = eng2.start()
        self.assertEqual(info["accent"], "amber")
        self.assertEqual(eng2.state.accent, "amber")
        self.assertEqual(self.applier.calls[-1], "amber")
        self.assertEqual(len(self.applier.calls), len(before) + 1)

    def test_missing_pointer_uses_state_and_repairs(self) -> None:
        eng = self.engine()
        eng.start()
        eng.manual_set("rose")
        self.paths.theme_conf.unlink()
        eng2 = self.engine()
        info = eng2.start()
        self.assertEqual(info["accent"], "rose")
        self.assertTrue(self.paths.theme_conf.exists())

    def test_status_shape(self) -> None:
        eng = self.engine()
        eng.start()
        data = eng.status()
        self.assertEqual(data["accent"]["id"], "sage")
        self.assertEqual(data["next_accent"]["id"], "glacier")
        self.assertFalse(data["paused"])
        self.assertEqual(data["interval_seconds"], 60)
        self.assertEqual(data["last_apply"]["status"], "applied")


class PauseResumeTests(EngineTestBase):
    def test_pause_freezes_remaining_and_survives_restart(self) -> None:
        eng = self.engine()
        eng.start()
        self.clock.advance(20.0)
        info = eng.pause()
        self.assertTrue(info["paused"])
        self.assertAlmostEqual(info["remaining_seconds"], 40.0)
        self.clock.advance(300.0)
        self.assertIsNone(eng.tick())
        self.assertEqual(eng.state.accent, "sage")

        # Restart while paused: remaining time survives.
        eng2 = self.engine()
        info2 = eng2.start()
        self.assertTrue(info2["paused"])
        self.assertAlmostEqual(info2["next_in_seconds"], 40.0)
        self.clock.advance(100.0)
        self.assertIsNone(eng2.tick())
        resumed = eng2.resume()
        self.assertTrue(resumed["changed"])
        self.assertAlmostEqual(resumed["next_in_seconds"], 40.0)
        self.clock.advance(39.9)
        self.assertIsNone(eng2.tick())
        self.clock.advance(0.1)
        result = eng2.tick()
        self.assertEqual(result.accent, "glacier")

    def test_pause_resume_are_idempotent(self) -> None:
        eng = self.engine()
        eng.start()
        self.assertTrue(eng.pause()["changed"])
        self.assertFalse(eng.pause()["changed"])
        self.assertTrue(eng.resume()["changed"])
        self.assertFalse(eng.resume()["changed"])
        self.assertEqual(eng.state.accent, "sage")

    def test_manual_switch_while_paused_keeps_pause_and_remaining(self) -> None:
        eng = self.engine()
        eng.start()
        self.clock.advance(25.0)
        eng.pause()  # 35 seconds remain
        self.clock.advance(100.0)
        res = eng.manual_set("冰蓝")
        self.assertEqual(res["accent"], "glacier")
        self.assertTrue(res["paused"])
        self.assertAlmostEqual(res["next_in_seconds"], 35.0)
        self.assertTrue(eng.state.paused)
        self.clock.advance(500.0)
        self.assertIsNone(eng.tick())
        self.assertEqual(eng.state.accent, "glacier")

    def test_manual_switches_reset_timer_when_running(self) -> None:
        eng = self.engine()
        eng.start()
        self.clock.advance(30.0)
        res = eng.manual_next()
        self.assertEqual(res["accent"], "glacier")
        self.assertAlmostEqual(res["next_in_seconds"], 60.0)
        self.clock.advance(59.9)
        self.assertIsNone(eng.tick())
        self.clock.advance(0.1)
        self.assertEqual(eng.tick().accent, "lavender")

    def test_default_resets_to_sage_and_cycle_continues(self) -> None:
        eng = self.engine()
        eng.start()
        eng.manual_set("rose")
        res = eng.manual_default()
        self.assertEqual(res["accent"], "sage")
        self.assertFalse(eng.state.paused)
        self.assertEqual(eng.status()["next_accent"]["id"], "glacier")

    def test_start_fresh_unpauses_and_restarts_full_interval(self) -> None:
        eng = self.engine()
        eng.start()
        self.clock.advance(50.0)
        eng.pause()
        self.clock.advance(100.0)
        info = eng.start_fresh()
        self.assertFalse(info["paused"])
        self.assertAlmostEqual(info["next_in_seconds"], 60.0)
        self.assertFalse(eng.state.paused)
        self.clock.advance(60.0)
        self.assertEqual(eng.tick().accent, "glacier")


class FailureRecoveryTests(EngineTestBase):
    def test_automatic_failure_keeps_accent_and_retries_next_period(self) -> None:
        eng = self.engine()
        eng.start()
        self.clock.advance(60.0)
        self.applier.fail_next = True
        res = eng.tick()
        self.assertEqual(res.status, "error")
        self.assertEqual(eng.state.accent, "sage")
        self.assertAlmostEqual(eng.time_until(), 60.0)
        self.assertIsNone(eng.tick())
        self.clock.advance(60.0)
        res2 = eng.tick()
        self.assertEqual(res2.accent, "glacier")
        self.assertEqual(eng.state.accent, "glacier")

    def test_manual_failure_does_not_change_accent_or_timer(self) -> None:
        eng = self.engine()
        eng.start()
        self.clock.advance(20.0)
        self.applier.fail_next = True
        res = eng.manual_next()
        self.assertEqual(res["apply"]["status"], "error")
        self.assertEqual(eng.state.accent, "sage")
        self.assertAlmostEqual(eng.time_until(), 40.0)

    def test_deferred_and_reload_error_count_as_written(self) -> None:
        def make_applier(status: str, detail: str):
            def fn(accent):
                (self.paths.theme_conf.parent).mkdir(parents=True, exist_ok=True)
                self.paths.theme_conf.write_text(
                    f"# isoline-theme accent: {accent.id}\n", encoding="utf-8"
                )
                return ApplyResult(status, accent.id, detail, written=True)

            return fn

        for status in ("deferred", "error"):
            for stale in (self.paths.state_file, self.paths.theme_conf):
                try:
                    stale.unlink()
                except FileNotFoundError:
                    pass
            self.applier = FakeApplier(self.paths, self.clock)
            eng = self.engine(make_applier(status, "detail"))
            eng.start()
            res = eng.manual_next()
            self.assertEqual(res["accent"], "glacier")
            self.assertEqual(res["apply"]["status"], status)
            self.assertEqual(eng.state.last_apply.status, status)
            self.assertAlmostEqual(eng.time_until(), 60.0)

    def test_corrupt_state_is_quarantined(self) -> None:
        self.paths.ensure_state_dirs()
        self.paths.state_file.write_text("{not json", encoding="utf-8")
        eng = self.engine()
        info = eng.start()
        self.assertEqual(info["accent"], "sage")
        self.assertTrue(info["warnings"])
        self.assertTrue(self.paths.state_file.with_name("state.json.corrupt").exists())
        self.assertTrue(self.paths.state_file.exists())

    def test_state_file_permissions(self) -> None:
        eng = self.engine()
        eng.start()
        mode = self.paths.state_file.stat().st_mode & 0o777
        self.assertEqual(mode, 0o600)
        data = json.loads(self.paths.state_file.read_text(encoding="utf-8"))
        self.assertEqual(data["accent"], "sage")


if __name__ == "__main__":
    unittest.main()
