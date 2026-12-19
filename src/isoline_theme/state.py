"""Persistent rotation state with atomic writes and corruption recovery."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .bundle import atomic_write_text
from .palette import Palette

STATE_VERSION = 1


@dataclass
class ApplyRecord:
    status: str = "never"
    at: float | None = None
    accent: str | None = None
    detail: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "at": self.at,
            "accent": self.accent,
            "detail": self.detail,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "ApplyRecord":
        if not isinstance(data, dict):
            return cls()
        status = data.get("status") if isinstance(data.get("status"), str) else "never"
        at = data.get("at") if isinstance(data.get("at"), (int, float)) else None
        accent = data.get("accent") if isinstance(data.get("accent"), str) else None
        detail = data.get("detail") if isinstance(data.get("detail"), str) else None
        return cls(status=status, at=float(at) if at is not None else None, accent=accent, detail=detail)


@dataclass
class State:
    accent: str
    paused: bool = False
    paused_remaining_ms: int | None = None
    last_switch_at: float | None = None
    last_apply: ApplyRecord = field(default_factory=ApplyRecord)
    version: int = STATE_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "accent": self.accent,
            "paused": self.paused,
            "paused_remaining_ms": self.paused_remaining_ms,
            "last_switch_at": self.last_switch_at,
            "last_apply": self.last_apply.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Any, palette: Palette) -> "State":
        if not isinstance(data, dict):
            raise ValueError("state is not an object")
        accent = data.get("accent")
        if not isinstance(accent, str) or accent not in palette.order:
            raise ValueError(f"invalid accent: {accent!r}")
        paused = data.get("paused", False)
        if not isinstance(paused, bool):
            raise ValueError("paused must be bool")
        remaining = data.get("paused_remaining_ms")
        if remaining is not None and (
            not isinstance(remaining, (int, float)) or isinstance(remaining, bool)
        ):
            raise ValueError("paused_remaining_ms must be numeric")
        last_switch = data.get("last_switch_at")
        if last_switch is not None and (
            not isinstance(last_switch, (int, float)) or isinstance(last_switch, bool)
        ):
            raise ValueError("last_switch_at must be numeric")
        return cls(
            accent=accent,
            paused=paused,
            paused_remaining_ms=int(remaining) if remaining is not None else None,
            last_switch_at=float(last_switch) if last_switch is not None else None,
            last_apply=ApplyRecord.from_dict(data.get("last_apply")),
            version=STATE_VERSION,
        )


def default_state(palette: Palette) -> State:
    return State(accent=palette.order[0])


def load_state(path: str | Path, palette: Palette) -> tuple[State, str | None]:
    """Load state. Returns ``(state, warning)``; corrupt files are quarantined."""
    path = Path(path)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return default_state(palette), None
    except OSError as exc:
        return default_state(palette), f"无法读取状态文件，使用默认值：{exc}"
    try:
        data = json.loads(raw)
        state = State.from_dict(data, palette)
        return state, None
    except (ValueError, json.JSONDecodeError) as exc:
        backup = path.with_name(path.name + ".corrupt")
        try:
            path.replace(backup)
        except OSError:
            pass
        return default_state(palette), f"状态文件损坏（{exc}），已移走并恢复默认 Sage"


def save_state(path: str | Path, state: State) -> None:
    text = json.dumps(state.to_dict(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    atomic_write_text(path, text, mode=0o600)


def now_wall() -> float:
    return time.time()
