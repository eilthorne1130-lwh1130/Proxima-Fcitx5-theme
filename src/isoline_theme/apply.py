"""Atomically switch the installed theme variant and reload only Classic UI.

No Fcitx process is stopped, restarted or signalled here. We also deliberately
do not use ``fcitx5-remote -r`` because that reloads core configuration and all
addons; the controller's targeted ``ReloadAddonConfig("classicui")`` is enough.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

from .bundle import (
    atomic_write_text,
    validate_theme_conf_text,
)
from .palette import Accent, Palette, PaletteError
from .paths import OWNER_FILENAME, OWNER_MARK, THEME_ID, Paths

Runner = Callable[[list[str]], subprocess.CompletedProcess[str]]
FCITX_SERVICE = "org.fcitx.Fcitx5"
FCITX_OBJECT = "/controller"
FCITX_INTERFACE = "org.fcitx.Fcitx.Controller1"
DBUS_SERVICE = "org.freedesktop.DBus"
DBUS_OBJECT = "/org/freedesktop/DBus"
DBUS_INTERFACE = "org.freedesktop.DBus"


class ApplyError(RuntimeError):
    pass


@dataclass
class ApplyResult:
    status: str  # applied | deferred | error
    accent: str
    detail: str
    written: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "accent": self.accent,
            "detail": self.detail,
            "written": self.written,
        }


def default_runner(argv: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )


def _digest(text: str, limit: int = 300) -> str:
    text = " ".join((text or "").split())
    return text[:limit]


def _run(
    runner: Runner | None, argv: list[str]
) -> tuple[int, str, str, str | None]:
    fn = runner or default_runner
    try:
        proc = fn(argv)
        return proc.returncode, proc.stdout or "", proc.stderr or "", None
    except FileNotFoundError as exc:
        return 127, "", str(exc), f"找不到命令：{argv[0]}"
    except subprocess.TimeoutExpired:
        return 124, "", "", f"命令超时：{argv[0]}"
    except OSError as exc:
        return 126, "", str(exc), str(exc)


def is_owned_theme(theme_dir: str | Path) -> bool:
    try:
        raw = json.loads((Path(theme_dir) / OWNER_FILENAME).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return raw.get("owner") == OWNER_MARK and raw.get("theme_id") == THEME_ID


def _busctl() -> str | None:
    return shutil.which("busctl")


def fcitx_bus_probe(runner: Runner | None = None) -> dict[str, Any]:
    """Check Fcitx's bus name without triggering D-Bus activation."""
    busctl = _busctl()
    if not busctl:
        return {"available": False, "present": False, "error": "未找到 busctl（systemd）"}
    argv = [
        busctl,
        "--user",
        "--auto-start=no",
        "--timeout=3",
        "call",
        DBUS_SERVICE,
        DBUS_OBJECT,
        DBUS_INTERFACE,
        "NameHasOwner",
        "s",
        FCITX_SERVICE,
    ]
    rc, out, err, exc = _run(runner, argv)
    if exc:
        return {"available": False, "present": False, "error": exc}
    if rc != 0:
        return {
            "available": False,
            "present": False,
            "error": f"无法查询用户 D-Bus：{_digest(err) or f'busctl 退出码 {rc}'}",
        }
    tokens = out.strip().split()
    present = len(tokens) >= 2 and tokens[0] == "b" and tokens[1] == "true"
    return {"available": True, "present": present, "error": None}


def _service_unknown(stderr: str) -> bool:
    lowered = stderr.lower()
    return any(
        token in lowered
        for token in (
            "serviceunknown",
            "namehasnoowner",
            "not provided by any .service files",
            "no such name",
        )
    )


def reload_classicui(runner: Runner | None = None) -> ApplyResult:
    probe = fcitx_bus_probe(runner)
    if probe["error"]:
        return ApplyResult("error", "", f"无法重载主题：{probe['error']}")
    if not probe["present"]:
        return ApplyResult(
            "deferred",
            "",
            "Fcitx5 当前未运行；theme.conf 已更新，启动后会自动使用当前配色",
        )
    busctl = _busctl()
    assert busctl
    argv = [
        busctl,
        "--user",
        "--auto-start=no",
        "--timeout=4",
        "call",
        FCITX_SERVICE,
        FCITX_OBJECT,
        FCITX_INTERFACE,
        "ReloadAddonConfig",
        "s",
        "classicui",
    ]
    rc, out, err, exc = _run(runner, argv)
    if exc:
        return ApplyResult("error", "", f"重载 Classic UI 失败：{exc}")
    if rc == 0:
        return ApplyResult("applied", "", "已通知 Fcitx5 重新加载 Classic UI 主题")
    if _service_unknown(err):
        return ApplyResult(
            "deferred",
            "",
            "Fcitx5 在重载前退出；theme.conf 已更新，启动后会自动使用当前配色",
        )
    return ApplyResult(
        "error",
        "",
        f"重载 Classic UI 失败（退出码 {rc}）：{_digest(err) or _digest(out) or '无错误输出'}",
    )


def _variant_path(paths: Paths, accent_id: str) -> Path:
    return paths.variants_dir / f"theme-{accent_id}.conf"


def validate_installed_theme(paths: Paths, palette: Palette, accent: Accent) -> str:
    if not paths.theme_dir.is_dir():
        raise ApplyError(f"主题目录不存在：{paths.theme_dir}")
    if not is_owned_theme(paths.theme_dir):
        raise ApplyError(
            f"{paths.theme_dir} 不是由本项目安装的主题，拒绝改写它的 theme.conf"
        )
    variant = _variant_path(paths, accent.id)
    try:
        text = variant.read_text(encoding="utf-8")
    except OSError as exc:
        raise ApplyError(f"找不到已安装的变体配置：{variant}（{exc}）") from exc
    try:
        existing = set(os.listdir(paths.theme_dir))
        validate_theme_conf_text(text, palette, accent.id, existing)
    except Exception as exc:
        raise ApplyError(f"已安装的主题变体校验失败：{exc}") from exc
    return text


def apply_accent(
    paths: Paths,
    palette: Palette,
    accent_or_id: str | Accent,
    runner: Runner | None = None,
) -> ApplyResult:
    """Install a variant config pointer atomically, then reload Classic UI."""
    if isinstance(accent_or_id, Accent):
        accent = palette.resolve_accent(accent_or_id.id)
    else:
        accent = palette.resolve_accent(accent_or_id)
    text = validate_installed_theme(paths, palette, accent)
    try:
        atomic_write_text(paths.theme_conf, text, mode=0o644)
    except OSError as exc:
        raise ApplyError(f"写入 {paths.theme_conf} 失败：{exc}") from exc
    result = reload_classicui(runner)
    result.accent = accent.id
    result.written = True
    return result


def current_theme_accent(paths: Paths) -> str | None:
    from .bundle import read_active_accent

    return read_active_accent(paths.theme_conf)


def current_ui(runner: Runner | None = None) -> dict[str, Any]:
    probe = fcitx_bus_probe(runner)
    if probe["error"] or not probe["present"]:
        return {"present": False, "ui": None, "error": probe["error"], "available": probe["available"]}
    busctl = _busctl()
    assert busctl
    argv = [
        busctl,
        "--user",
        "--auto-start=no",
        "--timeout=3",
        "call",
        FCITX_SERVICE,
        FCITX_OBJECT,
        FCITX_INTERFACE,
        "CurrentUI",
    ]
    rc, out, err, exc = _run(runner, argv)
    if exc or rc != 0:
        return {
            "present": True,
            "ui": None,
            "available": True,
            "error": exc or _digest(err) or f"busctl 退出码 {rc}",
        }
    text = out.strip()
    if text.startswith("s "):
        text = text[2:].strip()
    ui = text.strip('"')
    return {"present": True, "ui": ui, "available": True, "error": None}
