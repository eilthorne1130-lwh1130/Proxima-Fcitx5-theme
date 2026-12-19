"""Command line entry point for isoline-theme."""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from . import VERSION, service
from .apply import (
    ApplyError,
    current_ui,
    fcitx_bus_probe,
    is_owned_theme,
    reload_classicui,
)
from .bundle import read_active_accent
from .client import (
    ClientError,
    IpcCommandError,
    IpcUnavailable,
    ipc_request,
    require_daemon,
    send_manual,
    status as client_status,
)
from .daemon import daemon_main
from .installer import (
    CONFIG_KEYS,
    InstallerError,
    _is_owned_dir,
    _load_record,
    _unit_is_ours,
    read_top_level_values,
)
from .palette import Palette, PaletteError, load_palette
from .paths import OWNER_FILENAME, THEME_ID, Paths


class CliError(RuntimeError):
    pass


class ChineseParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # noqa: D401
        self.print_usage(sys.stderr)
        print(f"错误：{message}", file=sys.stderr)
        print("使用 `isoline-theme help` 查看完整帮助。", file=sys.stderr)
        raise SystemExit(2)


def _fmt_time(ts: float | None) -> str:
    if ts is None:
        return "—"
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))


def _fmt_seconds(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{max(0, math.ceil(value))} 秒"


def _accent_line(info: dict[str, Any]) -> str:
    return f"{info['en']}（{info['name']}） {info['hex']}"


def _apply_detail(apply: dict[str, Any] | None) -> str:
    if not apply:
        return ""
    detail = apply.get("detail") or ""
    return detail


def cmd_list(palette: Palette, current_id: str | None) -> int:
    print("可用强调色（按轮换顺序）：")
    for accent in palette.order_accents():
        mark = "●" if accent.id == current_id else " "
        print(f"  {mark} {accent.id:<9} {accent.name:<6} {accent.en:<8} {accent.hex}")
    print("\n指定颜色时可使用 id、英文名或中文名；`set` 支持例如 sage / glacier / 薰衣草紫。")
    return 0


def cmd_status(paths: Paths, palette: Palette) -> int:
    data = client_status(paths, palette)
    try:
        svc_state = service.state_text()
        svc_enabled = service.is_enabled() if service.systemctl() else False
    except Exception:
        svc_state, svc_enabled = "unavailable", False
    running_ipc = bool(data.get("daemon_running"))
    accent = data["accent"]
    next_accent = data["next_accent"]
    print("Proxima-Fcitx5-theme 状态")
    print(f"  当前强调色：{_accent_line(accent)}")
    print(f"  下一强调色：{_accent_line(next_accent)}")
    if running_ipc:
        if data.get("paused"):
            mode = f"已暂停（剩余 {_fmt_seconds(data.get('next_in_seconds'))}）"
        else:
            mode = f"自动轮换中（{_fmt_seconds(data.get('next_in_seconds'))}后切换）"
    elif svc_state in ("active", "activating", "reloading"):
        mode = "服务状态异常：systemd 活跃但控制套接字无响应"
    else:
        mode = "自动轮换已停止（仍可手动换色）"
    print(f"  轮换状态：{mode}")
    print(f"  服务单元：{svc_state}，{'已启用开机启动' if svc_enabled else '未启用开机启动'}")
    last_apply = data.get("last_apply") or {}
    status_map = {
        "applied": "已应用",
        "deferred": "已写入，等待 Fcitx5 运行",
        "error": "失败",
        "never": "尚未应用",
    }
    status_label = status_map.get(last_apply.get("status"), str(last_apply.get("status")))
    detail = last_apply.get("detail")
    when = _fmt_time(last_apply.get("at"))
    print(f"  上次应用：{status_label} · {when}" + (f" · {detail}" if detail else ""))
    print(f"  上次切换：{_fmt_time(data.get('last_switch_at'))}")
    print(f"  间隔：{data.get('interval_seconds', palette.interval_seconds)} 秒")
    for warning in data.get("warnings") or []:
        print(f"  提示：{warning}", file=sys.stderr)
    return 0


def _wait_daemon(paths: Paths, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            response = ipc_request(str(paths.socket_file), {"cmd": "ping"}, timeout=0.5)
            if response.get("pong"):
                return True
        except Exception:
            pass
        time.sleep(0.15)
    return False


def cmd_start(paths: Paths, palette: Palette) -> int:
    try:
        service.enable_now()
    except service.ServiceError as exc:
        raise CliError(f"无法启用用户服务：{exc}") from exc
    if not _wait_daemon(paths):
        raise CliError(
            "服务未能在 10 秒内就绪；请运行 `isoline-theme doctor` 或查看 "
            "`journalctl --user -u isoline-theme.service`。"
        )
    try:
        response = ipc_request(str(paths.socket_file), {"cmd": "start_fresh"})
    except (IpcUnavailable, IpcCommandError) as exc:
        raise CliError(f"服务已启动但无法设置轮换计时：{exc}") from exc
    print(
        "自动轮换已启动并恢复为未暂停；"
        f"当前 {response.get('accent')}，{_fmt_seconds(response.get('next_in_seconds', palette.interval_seconds))}后切换。"
    )
    return 0


def cmd_stop() -> int:
    try:
        service.disable_now()
    except service.ServiceError as exc:
        raise CliError(str(exc)) from exc
    print("自动轮换已停止并禁用开机自启；主题配色保持不变。仍可用 `isoline-theme next/set` 手动换色。")
    return 0


def _manual(paths: Paths, palette: Palette, action: str, value: str | None = None) -> int:
    if action == "set":
        assert value is not None
        try:
            value = palette.resolve_accent(value).id
        except PaletteError as exc:
            raise CliError(str(exc)) from exc
    try:
        response = send_manual(paths, palette, action, value)
    except IpcCommandError as exc:
        raise CliError(str(exc)) from exc
    if not response.get("ok", True):
        raise CliError(str(response.get("error") or "应用主题失败"))
    accent = palette.resolve_accent(response["accent"])
    apply = response.get("apply") or {}
    print(f"当前强调色：{_accent_line({'en': accent.en, 'name': accent.name, 'hex': accent.hex})}")
    if response.get("direct"):
        print("服务未运行，已直接写入主题并尝试重载 Fcitx5。")
        print("执行 `isoline-theme start` 后将重新开始 60 秒周期。")
    elif response.get("paused"):
        print("自动轮换仍处于暂停状态；`isoline-theme resume` 后继续计时。")
    elif response.get("next_in_seconds") is not None:
        print(f"下次自动切换：{_fmt_seconds(response['next_in_seconds'])}后。")
    status = apply.get("status")
    detail = apply.get("detail")
    if status == "deferred":
        print(f"提示：{detail}")
    elif status == "error":
        print(f"警告：{detail}", file=sys.stderr)
        return 1
    elif status == "applied" and detail:
        print(f"重载：{detail}")
    for warning in response.get("warnings") or []:
        print(f"提示：{warning}", file=sys.stderr)
    return 0


def _doctor(paths: Paths, palette: Palette) -> int:
    issues: list[str] = []
    ok = lambda label, detail="": print(f"[ OK ] {label}" + (f" · {detail}" if detail else ""))
    warn = lambda label, detail="": print(f"[提示] {label}" + (f" · {detail}" if detail else ""))
    bad = lambda label, detail="": (
        issues.append(label),
        print(f"[错误] {label}" + (f" · {detail}" if detail else "")),
    )

    print("Proxima-Fcitx5-theme 诊断")
    print(f"  版本：{VERSION}；Fcitx 主题 id：{THEME_ID}")
    print(f"  HOME：{paths.home}")
    print(f"  主题目录：{paths.theme_dir}")
    print(f"  配置：{paths.fcitx_config}")
    print(f"  状态：{paths.state_dir}")
    print(f"  D-Bus socket：{paths.socket_file}")

    busctl = shutil.which("busctl")
    (ok if busctl else bad)("busctl", busctl or "未找到（需要 systemd）")
    systemctl = service.systemctl()
    (ok if systemctl else warn)("systemctl", systemctl or "未找到；无法使用自动轮换服务")
    fcitx = shutil.which("fcitx5")
    if fcitx:
        try:
            version = subprocess.check_output([fcitx, "--version"], text=True, timeout=3).strip()
        except Exception:
            version = "未知版本"
        ok("fcitx5", version)
    else:
        warn("fcitx5", "未在 PATH 找到可执行文件")

    probe = fcitx_bus_probe()
    if probe.get("error"):
        warn("Fcitx5 D-Bus", str(probe["error"]))
    elif probe.get("present"):
        ui = current_ui()
        if ui.get("ui") == "classicui":
            ok("当前 Fcitx UI", "classicui（正在使用 Classic UI 主题）")
        else:
            bad(
                "当前 Fcitx UI",
                f"{ui.get('ui') or '未知'}；请在 fcitx5-configtool 切换到 classicui",
            )
    else:
        warn("Fcitx5 未运行", "主题文件已就绪，启动 Fcitx5 后自动使用当前配色")

    if paths.theme_dir.is_dir() and is_owned_theme(paths.theme_dir):
        marker = read_active_accent(paths.theme_conf)
        if marker in palette.order:
            ok("主题安装", f"theme.conf 指向 {marker}")
        else:
            bad("主题指针", "theme.conf 缺失或标记无效")
    else:
        bad("主题安装", f"{paths.theme_dir} 不存在或不属于本项目")

    if _is_owned_dir(paths.app_dir):
        ok("程序安装", str(paths.app_dir))
    else:
        bad("程序安装", f"{paths.app_dir} 不存在或不属于本项目")

    if paths.launcher.is_symlink() and paths.launcher.exists():
        ok("命令入口", str(paths.launcher))
    else:
        warn("命令入口", f"{paths.launcher} 不是有效软链接")

    if _unit_is_ours(paths):
        ok("systemd 单元", str(paths.unit_file))
    else:
        warn("systemd 单元", "未安装或不属于本项目")

    if paths.fcitx_config.exists() and not paths.fcitx_config.is_symlink():
        values = read_top_level_values(
            paths.fcitx_config.read_text(encoding="utf-8"), CONFIG_KEYS
        )
        if values.get("Theme") == THEME_ID and values.get("DarkTheme") == THEME_ID:
            ok("classicui.conf", f"Theme={values['Theme']}，DarkTheme={values['DarkTheme']}")
        elif values.get("Theme") == THEME_ID:
            ok("classicui.conf", f"Theme={values['Theme']}（DarkTheme={values.get('DarkTheme')}）")
        else:
            bad("classicui.conf", f"Theme={values.get('Theme')}，不是 {THEME_ID}")
    else:
        bad("classicui.conf", "配置文件缺失或为符号链接")

    record = _load_record(paths)
    if record:
        originals = (record.get("config") or {}).get("originals", {})
        ok("安装记录", f"原 Theme={originals.get('Theme')!r}，原 DarkTheme={originals.get('DarkTheme')!r}")
    else:
        warn("安装记录", "没有找到 install.json；卸载将无法自动恢复 Theme 原值")

    if systemctl:
        try:
            active = service.is_active()
            enabled = service.is_enabled()
            (ok if active else warn)(
                "服务状态", f"{service.state_text()}，{'已启用' if enabled else '未启用'}自启"
            )
        except service.ServiceError as exc:
            warn("服务状态", str(exc))
    try:
        data = ipc_request(str(paths.socket_file), {"cmd": "status"}, timeout=1.0)
        ac = data["accent"]
        ok(
            "轮换守护进程",
            f"PID {data.get('pid')}；当前 {ac['en']} {ac['hex']}；"
            f"{'已暂停' if data.get('paused') else '运行中'}",
        )
        detail = (data.get("last_apply") or {}).get("detail")
        if (data.get("last_apply") or {}).get("status") == "error":
            warn("上次应用失败", detail or "")
    except (IpcUnavailable, IpcCommandError) as exc:
        warn("轮换守护进程", f"未响应（{exc}）")

    for issue in issues:
        pass
    if issues:
        print(f"\n发现 {len(issues)} 个需要处理的问题。")
        return 1
    print("\n未发现阻塞性问题。")
    return 0


def build_parser() -> ChineseParser:
    parser = ChineseParser(
        prog="isoline-theme",
        description="Proxima-Fcitx5-theme 管理工具：每 60 秒轮换 Fcitx5 Classic UI 强调色。",
        epilog="颜色：sage 苔绿 / glacier 冰蓝 / lavender 薰衣草紫 / amber 琥珀 / rose 玫瑰",
    )
    parser.add_argument("-V", "--version", action="version", version=f"isoline-theme {VERSION}")
    sub = parser.add_subparsers(dest="command", metavar="命令")

    sub.add_parser("status", help="查看当前颜色、轮换状态与下次切换时间")
    sub.add_parser("list", help="列出可用强调色与当前选中项")
    sub.add_parser("start", help="启用并启动自动轮换（解除暂停，重新计时 60 秒）")
    sub.add_parser("stop", help="停止自动轮换并禁用开机自启（仍可手动换色）")
    sub.add_parser("pause", help="暂停自动轮换（保留剩余时间）")
    sub.add_parser("resume", help="恢复自动轮换（从剩余时间继续）")
    sub.add_parser("next", help="立即切换到下一种颜色")
    p_set = sub.add_parser("set", help="立即切换到指定颜色")
    p_set.add_argument("color", help="sage / glacier / lavender / amber / rose，或中英文名")
    sub.add_parser("default", help="恢复默认 Sage 配色并重置循环（不改变暂停/运行状态）")
    sub.add_parser("doctor", help="检查安装、Fcitx、D-Bus 与服务状态")
    return parser


def main(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    if raw_args and raw_args[0] == "daemon":
        if len(raw_args) != 1:
            print("错误：daemon 是系统服务内部入口，不接受参数（--help 请查看主帮助）。", file=sys.stderr)
            return 2
        paths = Paths.from_env()
        try:
            palette = load_palette(paths.palette_file)
        except PaletteError as exc:
            print(f"错误：{exc}", file=sys.stderr)
            return 1
        return daemon_main(paths, palette)
    parser = build_parser()
    args = parser.parse_args(raw_args)
    command = args.command
    if not command:
        parser.print_help()
        return 0

    paths = Paths.from_env()
    try:
        palette = load_palette(paths.palette_file)
    except PaletteError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    try:
        if command == "list":
            try:
                data = client_status(paths, palette)
                current = data["accent"]["id"]
            except Exception:
                current = read_active_accent(paths.theme_conf)
            return cmd_list(palette, current)
        if command == "status":
            return cmd_status(paths, palette)
        if command == "start":
            return cmd_start(paths, palette)
        if command == "stop":
            return cmd_stop()
        if command == "pause":
            response = require_daemon(paths, {"cmd": "pause"})
            remaining = _fmt_seconds(response.get("remaining_seconds"))
            print(f"自动轮换已暂停；剩余 {remaining}后继续（`isoline-theme resume`）。")
            return 0
        if command == "resume":
            response = require_daemon(paths, {"cmd": "resume"})
            nxt = _fmt_seconds(response.get("next_in_seconds"))
            print(f"自动轮换已恢复；将在 {nxt}后切换。")
            return 0
        if command == "next":
            return _manual(paths, palette, "next")
        if command == "set":
            return _manual(paths, palette, "set", args.color)
        if command == "default":
            return _manual(paths, palette, "default")
        if command == "doctor":
            return _doctor(paths, palette)
    except (CliError, ClientError, InstallerError, ApplyError, service.ServiceError, IpcCommandError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("已取消。", file=sys.stderr)
        return 130
    except (IpcUnavailable, PaletteError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
