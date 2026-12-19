"""User systemd service helpers and unit rendering."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .paths import Paths

UNIT_NAME = "isoline-theme.service"


class ServiceError(RuntimeError):
    pass


def systemctl() -> str | None:
    return shutil.which("systemctl")


def _run(args: list[str], *, check: bool = False, timeout: float = 15.0) -> subprocess.CompletedProcess[str]:
    exe = systemctl()
    if not exe:
        raise ServiceError("未找到 systemctl；无法管理用户 systemd 服务。")
    try:
        proc = subprocess.run(
            [exe, "--user", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ServiceError(f"systemctl --user {' '.join(args)} 超时") from exc
    except OSError as exc:
        raise ServiceError(f"无法运行 systemctl：{exc}") from exc
    if check and proc.returncode != 0:
        detail = " ".join((proc.stderr or proc.stdout or "").split())
        raise ServiceError(
            f"systemctl --user {' '.join(args)} 失败（{proc.returncode}）：{detail or '无输出'}"
        )
    return proc


def daemon_reload() -> None:
    _run(["daemon-reload"], check=True)


def is_active() -> bool:
    proc = _run(["is-active", "--quiet", UNIT_NAME])
    return proc.returncode == 0


def is_enabled() -> bool:
    proc = _run(["is-enabled", "--quiet", UNIT_NAME])
    return proc.returncode == 0


def state_text() -> str:
    try:
        proc = _run(["is-active", UNIT_NAME])
        return (proc.stdout or "").strip() or "unknown"
    except ServiceError:
        return "unavailable"


def enable_now() -> None:
    _run(["enable", "--now", UNIT_NAME], check=True)


def disable_now() -> None:
    _run(["disable", "--now", UNIT_NAME], check=True)


def start() -> None:
    _run(["start", UNIT_NAME], check=True)


def stop() -> None:
    _run(["stop", UNIT_NAME], check=True)


def enable() -> None:
    _run(["enable", UNIT_NAME], check=True)


def _quote(value: str) -> str:
    # systemd's command line parser supports double-quoted arguments with
    # backslash escapes.
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def render_unit(paths: Paths) -> str:
    launcher = paths.app_dir / "bin" / "isoline-theme"
    return f"""# Managed by Proxima-Fcitx5-theme
[Unit]
Description=Proxima-Fcitx5-theme accent rotation
After=basic.target

[Service]
Type=simple
ExecStart={_quote(str(launcher))} daemon
Restart=on-failure
RestartSec=3
TimeoutStopSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=default.target
"""


def install_unit(paths: Paths) -> None:
    from .bundle import atomic_write_text

    paths.unit_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_text(paths.unit_file, render_unit(paths), mode=0o644)
    daemon_reload()


def remove_unit(paths: Paths) -> None:
    try:
        paths.unit_file.unlink()
    except FileNotFoundError:
        pass
    try:
        daemon_reload()
    except ServiceError:
        pass
