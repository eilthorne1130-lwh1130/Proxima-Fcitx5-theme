"""Deterministic rotation state machine.

The engine is independent of sockets and signals so tests can drive it with a
fake clock and fake applier.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable

from .apply import ApplyResult, apply_accent, current_theme_accent
from .palette import Palette, PaletteError
from .paths import Paths
from .state import ApplyRecord, State, load_state, save_state


@dataclass
class EngineHooks:
    clock: Callable[[], float] = time.monotonic
    wall: Callable[[], float] = time.time


class RotationEngine:
    def __init__(
        self,
        paths: Paths,
        palette: Palette,
        *,
        hooks: EngineHooks | None = None,
        apply_fn: Callable[[Any], ApplyResult] | None = None,
    ) -> None:
        self.paths = paths
        self.palette = palette
        self.hooks = hooks or EngineHooks()
        self.apply_fn = apply_fn or (
            lambda accent: apply_accent(self.paths, self.palette, accent)
        )
        self.state, self.load_warning = load_state(paths.state_file, palette)
        self.deadline: float | None = None
        self.paused_remaining: float | None = None
        self.warnings: list[str] = []
        if self.load_warning:
            self.warnings.append(self.load_warning)

    # -- helpers ---------------------------------------------------------
    @property
    def interval(self) -> float:
        return float(self.palette.interval_seconds)

    def _save(self) -> None:
        try:
            save_state(self.paths.state_file, self.state)
        except OSError as exc:
            message = f"保存状态失败：{exc}"
            if message not in self.warnings:
                self.warnings.append(message)

    def _record(
        self,
        target_id: str,
        result: ApplyResult,
        *,
        switched: bool,
    ) -> None:
        self.state.last_apply = ApplyRecord(
            status=result.status,
            at=self.hooks.wall(),
            accent=target_id,
            detail=result.detail or None,
        )
        if switched:
            self.state.last_switch_at = self.hooks.wall()

    def _apply_target(
        self, target_id: str, *, switched: bool, advance_on_error: bool
    ) -> ApplyResult:
        accent = self.palette.resolve_accent(target_id)
        try:
            result = self.apply_fn(accent)
        except Exception as exc:  # proposal/validation/IO failure: file is unchanged
            result = ApplyResult("error", accent.id, str(exc), written=False)
            self._record(target_id, result, switched=False)
            self._save()
            return result

        # apply_accent writes theme.conf before attempting the reload, so the
        # target is the active file even when the reload reports an error or
        # is deferred because Fcitx is not running. Only adopt it if written.
        if result.written:
            self.state.accent = accent.id
        self._record(target_id, result, switched=switched and result.written)
        self._save()
        return result

    def _reset_deadline(self, now: float) -> None:
        if not self.state.paused:
            self.deadline = now + self.interval

    # -- lifecycle -------------------------------------------------------
    def start(self) -> dict[str, Any]:
        now = self.hooks.clock()
        marker = current_theme_accent(self.paths)
        if marker in self.palette.order:
            # Whatever theme.conf says is what Fcitx will have loaded or will
            # load next; adopt it after a crash and refresh the panel.
            self.state.accent = marker
        # Always apply on startup: this repairs a missing pointer and makes
        # sure a Fcitx instance that predates the service sees the current art.
        result = self._apply_target(
            self.state.accent, switched=False, advance_on_error=False
        )
        if self.state.paused:
            remaining = self.state.paused_remaining_ms
            if remaining is None:
                remaining = int(self.interval * 1000)
            remaining = max(0, min(int(remaining), int(self.interval * 1000)))
            self.paused_remaining = remaining / 1000.0
            self.state.paused_remaining_ms = remaining
            self.deadline = None
            self._save()
        else:
            self.paused_remaining = None
            self.deadline = now + self.interval
        return {
            "phase": "started",
            "accent": self.state.accent,
            "paused": self.state.paused,
            "next_in_seconds": self.time_until(),
            "apply": result.as_dict(),
            "warnings": list(self.warnings),
        }

    def time_until(self, now: float | None = None) -> float | None:
        if self.state.paused:
            return self.paused_remaining
        if self.deadline is None:
            return None
        if now is None:
            now = self.hooks.clock()
        return max(0.0, self.deadline - now)

    def is_due(self, now: float | None = None) -> bool:
        if self.state.paused or self.deadline is None:
            return False
        if now is None:
            now = self.hooks.clock()
        return now >= self.deadline

    # -- rotation --------------------------------------------------------
    def tick(self, now: float | None = None) -> ApplyResult | None:
        if now is None:
            now = self.hooks.clock()
        if self.state.paused or self.deadline is None or now < self.deadline:
            return None
        target = self.palette.next_id(self.state.accent)
        result = self._apply_target(target, switched=True, advance_on_error=True)
        # Always wait a full interval, even after a failure: never a tight loop
        # and never catch up on missed ticks.
        self.deadline = now + self.interval
        return result

    # -- manual commands -------------------------------------------------
    def manual_next(self) -> dict[str, Any]:
        target = self.palette.next_id(self.state.accent)
        return self._manual_switch(target, "next")

    def manual_set(self, value: str) -> dict[str, Any]:
        accent = self.palette.resolve_accent(value)
        return self._manual_switch(accent.id, "set")

    def manual_default(self) -> dict[str, Any]:
        return self._manual_switch(self.palette.order[0], "default")

    def _manual_switch(self, target: str, action: str) -> dict[str, Any]:
        now = self.hooks.clock()
        result = self._apply_target(target, switched=True, advance_on_error=False)
        if result.written:
            # File was written (applied/deferred/reload error): reset the
            # countdown unless paused. Failed validation never reaches here.
            self._reset_deadline(now)
        return {
            "action": action,
            "accent": self.state.accent,
            "paused": self.state.paused,
            "next_in_seconds": self.time_until(now),
            "apply": result.as_dict(),
        }

    # -- pause / resume --------------------------------------------------
    def pause(self) -> dict[str, Any]:
        now = self.hooks.clock()
        if self.state.paused:
            return {
                "changed": False,
                "paused": True,
                "remaining_seconds": self.paused_remaining,
            }
        if self.deadline is not None:
            remaining = max(0.0, self.deadline - now)
        else:
            remaining = self.interval
        self.paused_remaining = remaining
        self.state.paused = True
        self.state.paused_remaining_ms = int(round(remaining * 1000))
        self.deadline = None
        self._save()
        return {
            "changed": True,
            "paused": True,
            "remaining_seconds": remaining,
        }

    def resume(self) -> dict[str, Any]:
        now = self.hooks.clock()
        if not self.state.paused:
            return {
                "changed": False,
                "paused": False,
                "next_in_seconds": self.time_until(now),
            }
        remaining = (
            self.state.paused_remaining_ms / 1000.0
            if self.state.paused_remaining_ms is not None
            else self.interval
        )
        remaining = max(0.0, remaining)
        self.state.paused = False
        self.state.paused_remaining_ms = None
        self.paused_remaining = None
        self.deadline = now + remaining
        self._save()
        return {
            "changed": True,
            "paused": False,
            "next_in_seconds": remaining,
        }

    def start_fresh(self) -> dict[str, Any]:
        """Used by ``isoline-theme start``: unpause and wait a full interval."""
        now = self.hooks.clock()
        self.state.paused = False
        self.state.paused_remaining_ms = None
        self.paused_remaining = None
        self.deadline = now + self.interval
        self._save()
        return {
            "paused": False,
            "accent": self.state.accent,
            "next_in_seconds": self.interval,
        }

    # -- introspection ---------------------------------------------------
    def status(self) -> dict[str, Any]:
        now = self.hooks.clock()
        accent = self.palette.resolve_accent(self.state.accent)
        next_id = self.palette.next_id(self.state.accent)
        next_accent = self.palette.resolve_accent(next_id)
        return {
            "accent": {
                "id": accent.id,
                "name": accent.name,
                "en": accent.en,
                "hex": accent.hex,
            },
            "next_accent": {
                "id": next_accent.id,
                "name": next_accent.name,
                "en": next_accent.en,
                "hex": next_accent.hex,
            },
            "paused": self.state.paused,
            "next_in_seconds": self.time_until(now),
            "interval_seconds": self.palette.interval_seconds,
            "last_switch_at": self.state.last_switch_at,
            "last_apply": self.state.last_apply.to_dict(),
            "warnings": list(self.warnings),
            "pid": None,
        }
