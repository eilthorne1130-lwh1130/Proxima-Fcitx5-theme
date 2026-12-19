"""Safe user-level install and uninstall of the theme, CLI and service.

Nothing outside the user's XDG/HOME directories is modified. Existing config is
backed up and only two keys (Theme, DarkTheme) are edited in place while
preserving all comments, ordering and unrelated settings.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import time
from pathlib import Path
from typing import Any, Callable

from . import service
from .apply import (
    ApplyError,
    ApplyResult,
    apply_accent,
    current_ui,
    is_owned_theme,
    reload_classicui,
)
from .bundle import (
    MANIFEST_NAME,
    BundleError,
    atomic_write_bytes,
    atomic_write_text,
    read_active_accent,
    validate_bundle,
)
from .lock import FileLock, LockBusy
from .palette import Palette, PaletteError, load_palette
from .paths import (
    OWNER_FILENAME,
    OWNER_MARK,
    SERVICE_NAME,
    THEME_ID,
    VERSION,
    Paths,
    require_non_root,
)

UNIT_MARKER = "# Managed by Proxima-Fcitx5-theme"
LAUNCHER_MARKER = "# Managed by Proxima-Fcitx5-theme"
CONFIG_KEYS = ("Theme", "DarkTheme")
KEY_RE = re.compile(r"^(\s*)([A-Za-z0-9_]+)(\s*)=(.*)$")


class InstallerError(RuntimeError):
    pass


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _is_owned_dir(path: Path) -> bool:
    data = _read_json(path / OWNER_FILENAME)
    return bool(
        data
        and data.get("owner") == OWNER_MARK
        and data.get("theme_id") == THEME_ID
    )


def write_owner_marker(path: Path, now: float | None = None) -> None:
    marker = {
        "owner": OWNER_MARK,
        "theme_id": THEME_ID,
        "version": VERSION,
        "installed_at": now if now is not None else time.time(),
    }
    atomic_write_text(
        path / OWNER_FILENAME,
        json.dumps(marker, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        mode=0o644,
    )


def _strip_eol(line: str) -> tuple[str, str]:
    content = line.rstrip("\r\n")
    return content, line[len(content) :]


def read_top_level_values(text: str, keys: tuple[str, ...] | list[str]) -> dict[str, str | None]:
    values: dict[str, str | None] = {key: None for key in keys}
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            break
        match = KEY_RE.match(line)
        if match and match.group(2) in values:
            values[match.group(2)] = match.group(4).strip()
    return values


def edit_config_text(
    text: str, updates: dict[str, str | None]
) -> tuple[str, dict[str, str | None]]:
    """Edit top-level keys only, preserving every untouched line verbatim.

    ``None`` as an update removes the key. Returns ``(new_text, originals)``
    where ``originals`` is the last original value, or None if it was absent.
    """
    lines = text.splitlines(keepends=True)
    root_end = len(lines)
    for idx, line in enumerate(lines):
        stripped, _ = _strip_eol(line)
        if stripped.strip().startswith("[") and stripped.strip().endswith("]"):
            root_end = idx
            break

    originals: dict[str, str | None] = {key: None for key in updates}
    seen: set[str] = set()
    new_root: list[str] = []
    for line in lines[:root_end]:
        match = KEY_RE.match(_strip_eol(line)[0])
        if match and match.group(2) in updates:
            key = match.group(2)
            _, eol = _strip_eol(line)
            originals[key] = match.group(4).strip()
            seen.add(key)
            replacement = updates[key]
            if replacement is None:
                continue
            prefix = match.group(1) + match.group(2) + match.group(3) + "="
            if not eol:
                eol = "\n"
            new_root.append(prefix + replacement + eol)
        else:
            new_root.append(line)

    appended = False
    for key, value in updates.items():
        if key in seen or value is None:
            continue
        if new_root and not new_root[-1].endswith(("\n", "\r")):
            new_root[-1] = new_root[-1] + "\n"
        elif not new_root and root_end > 0:
            # section header immediately follows; nothing to fix
            pass
        new_root.append(f"{key}={value}\n")
        appended = True
    if appended and root_end == len(lines):
        pass
    return "".join(new_root + lines[root_end:]), originals


def _backup_name(backups_dir: Path) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    candidate = backups_dir / f"classicui.conf.{stamp}.bak"
    counter = 1
    while candidate.exists():
        candidate = backups_dir / f"classicui.conf.{stamp}-{counter}.bak"
        counter += 1
    return candidate


def _load_record(paths: Paths) -> dict[str, Any] | None:
    record = _read_json(paths.install_record)
    if not record or record.get("theme_id") != THEME_ID:
        return None
    return record


def _launcher_is_ours(paths: Paths) -> bool:
    if not (paths.launcher.exists() or paths.launcher.is_symlink()):
        return False
    target = paths.app_dir / "bin" / "isoline-theme"
    if paths.launcher.is_symlink():
        try:
            link = Path(os.readlink(paths.launcher))
        except OSError:
            return False
        if not link.is_absolute():
            link = paths.launcher.parent / link
        try:
            return link.resolve() == target.resolve()
        except OSError:
            return link == target
    return False


def _unit_is_ours(paths: Paths) -> bool:
    if not paths.unit_file.exists():
        return False
    try:
        return UNIT_MARKER in paths.unit_file.read_text(encoding="utf-8")
    except OSError:
        return False


def _check_conflicts(paths: Paths) -> None:
    for label, directory in (("主题目录", paths.theme_dir), ("程序目录", paths.app_dir)):
        if directory.is_symlink():
            raise InstallerError(f"{label} {directory} 是符号链接，拒绝改写。")
        if directory.exists() and not _is_owned_dir(directory):
            raise InstallerError(
                f"{label} {directory} 已存在且不是由本项目安装；不会覆盖它。"
            )
    if paths.fcitx_config.is_symlink():
        raise InstallerError(
            f"配置文件 {paths.fcitx_config} 是符号链接；为安全起见不自动修改。"
        )
    if paths.launcher.exists() or paths.launcher.is_symlink():
        if not _launcher_is_ours(paths):
            raise InstallerError(
                f"命令路径 {paths.launcher} 已存在且不属于本项目；不会覆盖它。"
            )
    if paths.unit_file.exists() and not _unit_is_ours(paths):
        raise InstallerError(
            f"systemd 单元 {paths.unit_file} 已存在且不属于本项目；不会覆盖它。"
        )


def _copy_file(source: Path, target: Path, mode: int) -> None:
    if not source.is_file():
        raise InstallerError(f"缺少安装源文件：{source}")
    atomic_write_bytes(target, source.read_bytes(), mode=mode)


def _acquire_stopped_lock(paths: Paths, *, wait: float = 3.0) -> FileLock:
    deadline = time.monotonic() + wait
    while True:
        lock = FileLock(paths.lock_file)
        try:
            lock.acquire()
            return lock
        except LockBusy:
            if time.monotonic() >= deadline:
                raise InstallerError(
                    "守护进程仍持有锁，无法安全更新或卸载。请先停止服务后重试。"
                )
            time.sleep(0.1)


def _install_app_files(
    paths: Paths,
    palette: Palette,
    *,
    manage_service: bool,
    now: float | None = None,
) -> str:
    src_pkg = paths.repo_root / "src" / "isoline_theme"
    if not (src_pkg / "cli.py").is_file():
        raise InstallerError(f"找不到项目源码：{src_pkg}")
    bundle = paths.bundle_dir
    manifest = validate_bundle(bundle, paths.palette_file)

    # Choose the accent to leave active. Updates preserve what is installed.
    active = read_active_accent(paths.theme_conf)
    if active not in palette.order:
        active = None
    if active is None:
        from .state import load_state

        state, _ = load_state(paths.state_file, palette)
        active = state.accent if state.accent in palette.order else palette.order[0]

    paths.app_dir.mkdir(parents=True, exist_ok=True, mode=0o755)
    paths.theme_dir.mkdir(parents=True, exist_ok=True, mode=0o755)
    write_owner_marker(paths.app_dir, now)
    write_owner_marker(paths.theme_dir, now)

    # Runtime source and launcher (self-contained in app_dir).
    installed_pkg = paths.app_dir / "src" / "isoline_theme"
    installed_pkg.mkdir(parents=True, exist_ok=True, mode=0o755)
    for source in sorted(src_pkg.glob("*.py")):
        _copy_file(source, installed_pkg / source.name, 0o644)
    _copy_file(paths.repo_root / "bin" / "isoline-theme", paths.app_dir / "bin" / "isoline-theme", 0o755)
    _copy_file(paths.palette_file, paths.app_dir / "palette.json", 0o644)
    _copy_file(bundle / MANIFEST_NAME, paths.manifest_file, 0o644)
    readme = paths.repo_root / "README.md"
    if readme.is_file():
        _copy_file(readme, paths.app_dir / "README.md", 0o644)

    paths.variants_dir.mkdir(parents=True, exist_ok=True, mode=0o755)
    for accent in palette.accents:
        _copy_file(
            bundle / "variants" / f"theme-{accent.id}.conf",
            paths.variants_dir / f"theme-{accent.id}.conf",
            0o644,
        )

    # Images are installed once; switching only swaps theme.conf later.
    desired_images: set[str] = set()
    for rel, meta in manifest["files"].items():
        if meta.get("kind") != "image":
            continue
        desired_images.add(Path(rel).name)
        _copy_file(bundle / rel, paths.theme_dir / Path(rel).name, 0o644)
    for child in paths.theme_dir.iterdir():
        if (
            child.is_file()
            and child.name not in desired_images
            and child.name not in (OWNER_FILENAME, "theme.conf")
        ):
            try:
                child.unlink()
            except OSError:
                pass

    atomic_write_text(
        paths.theme_conf,
        (bundle / "variants" / f"theme-{active}.conf").read_text(encoding="utf-8"),
        mode=0o644,
    )
    return active


def _install_launcher(paths: Paths) -> None:
    target = paths.app_dir / "bin" / "isoline-theme"
    paths.bin_dir.mkdir(parents=True, exist_ok=True, mode=0o755)
    temp = paths.bin_dir / f".{paths.launcher.name}.{os.getpid()}.tmp"
    try:
        temp.unlink()
    except FileNotFoundError:
        pass
    os.symlink(target, temp)
    os.replace(temp, paths.launcher)


def _install_unit(paths: Paths, *, manage_service: bool) -> None:
    paths.unit_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_text(paths.unit_file, service.render_unit(paths), mode=0o644)
    if manage_service:
        service.daemon_reload()


def _apply_config(
    paths: Paths,
    palette: Palette,
    existing: dict[str, Any] | None,
    *,
    now: float | None = None,
) -> dict[str, Any]:
    theme_id = palette.theme["id"]
    paths.ensure_state_dirs()
    config = paths.fcitx_config
    config.parent.mkdir(parents=True, exist_ok=True)
    if config.is_symlink():
        raise InstallerError(f"配置文件 {config} 是符号链接，拒绝修改。")

    if (
        existing
        and isinstance(existing.get("config"), dict)
        and isinstance(existing["config"].get("originals"), dict)
    ):
        # Keep the first-install originals and backup forever across updates;
        # re-capturing now would record our own theme name as "original".
        cfg = dict(existing["config"])
        text = config.read_text(encoding="utf-8") if config.exists() else ""
        new_text, _ = edit_config_text(
            text, {key: theme_id for key in CONFIG_KEYS}
        )
        mode = stat.S_IMODE(config.stat().st_mode) if config.exists() else 0o600
        atomic_write_text(config, new_text, mode=mode)
        cfg["updated_at"] = now if now is not None else time.time()
        return cfg

    existed = config.exists()
    mode = stat.S_IMODE(config.stat().st_mode) if existed else 0o600
    text = config.read_text(encoding="utf-8") if existed else ""
    backup = _backup_name(paths.backups_dir)
    if existed:
        atomic_write_bytes(backup, text.encode("utf-8"), mode=0o600)
    new_text, originals = edit_config_text(
        text, {key: theme_id for key in CONFIG_KEYS}
    )
    atomic_write_text(config, new_text, mode=mode)
    return {
        "path": str(config),
        "backup": str(backup) if existed else None,
        "existed": existed,
        "originals": originals,
        "updated_at": now if now is not None else time.time(),
    }


def _wait_for_daemon(paths: Paths, timeout: float = 10.0) -> bool:
    from .client import IpcUnavailable, ipc_request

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


def install(
    paths: Paths,
    palette: Palette,
    *,
    rebuild: bool = False,
    manage_service: bool = True,
    reload_fcitx: bool | None = None,
    runner: Callable[[list[str]], Any] | None = None,
) -> dict[str, Any]:
    require_non_root()
    if reload_fcitx is None:
        reload_fcitx = manage_service
    if rebuild:
        from .theme_build import build_bundle

        build_bundle(paths.palette_file, paths.bundle_dir)
        palette = load_palette(paths.palette_file)

    validate_bundle(paths.bundle_dir, paths.palette_file)
    _check_conflicts(paths)
    existing = _load_record(paths)
    was_owned = _is_owned_dir(paths.theme_dir) and _is_owned_dir(paths.app_dir)
    if existing is None and was_owned:
        # Owned files exist but record is gone; preserve ownership and take a
        # fresh backup of the current config rather than trusting stale data.
        existing = None

    if manage_service:
        try:
            active_before = service.is_active()
        except service.ServiceError:
            active_before = False
        if active_before:
            try:
                service.stop()
            except service.ServiceError as exc:
                raise InstallerError(f"无法停止旧服务以安全更新：{exc}") from exc

    lock = _acquire_stopped_lock(paths)
    warnings: list[str] = []
    now = time.time()
    started = False
    try:
        try:
            if reload_fcitx:
                probe = current_ui(runner)
                if probe.get("present") and probe.get("ui") not in (None, "classicui"):
                    warnings.append(
                        f"当前 Fcitx UI 是 {probe.get('ui')!r}，不是 classicui；主题不会显示，"
                        "请在 fcitx5-configtool 中手动切换 UI（不会自动更改）。"
                    )
            active = _install_app_files(paths, palette, manage_service=manage_service, now=now)
            _install_launcher(paths)
            _install_unit(paths, manage_service=manage_service)
            config_record = _apply_config(paths, palette, existing, now=now)
            record = {
                "schema": 1,
                "theme_id": THEME_ID,
                "version": VERSION,
                "installed_at": existing.get("installed_at", now) if existing else now,
                "updated_at": now,
                "config": config_record,
            }
            atomic_write_text(
                paths.install_record,
                json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                mode=0o600,
            )
            apply_result: ApplyResult | None = None
            if reload_fcitx:
                apply_result = apply_accent(paths, palette, active, runner=runner)
        finally:
            # Must release before systemd starts the daemon, otherwise the new
            # process cannot acquire the singleton lock.
            lock.release()

        if manage_service:
            service.enable_now()
            if not _wait_for_daemon(paths):
                raise InstallerError(
                    "主题和配置已安装，但轮换服务未就绪。"
                    "请查看 `journalctl --user -u isoline-theme.service` 后运行 `isoline-theme doctor`。"
                )
            started = True
        return {
            "installed": True,
            "theme_dir": str(paths.theme_dir),
            "app_dir": str(paths.app_dir),
            "launcher": str(paths.launcher),
            "unit_file": str(paths.unit_file),
            "active_accent": active,
            "config": config_record,
            "apply": apply_result.as_dict() if apply_result else None,
            "service_started": started,
            "warnings": warnings,
        }
    except BaseException:
        # Best-effort restart of an already-installed, previously enabled
        # service; never masks the original error.
        if manage_service:
            try:
                if service.is_enabled() and not service.is_active():
                    service.start()
            except Exception:
                pass
        raise


def _remove_launcher(paths: Paths) -> bool:
    if not _launcher_is_ours(paths):
        return False
    try:
        paths.launcher.unlink()
        return True
    except OSError:
        return False


def uninstall(
    paths: Paths,
    palette: Palette,
    *,
    purge: bool = False,
    manage_service: bool = True,
    reload_fcitx: bool | None = None,
    runner: Callable[[list[str]], Any] | None = None,
) -> dict[str, Any]:
    require_non_root()
    if reload_fcitx is None:
        reload_fcitx = manage_service
    record = _load_record(paths)
    theme_owned = is_owned_theme(paths.theme_dir)
    app_owned = _is_owned_dir(paths.app_dir)
    if not (record or theme_owned or app_owned or _unit_is_ours(paths)):
        return {"removed": False, "message": "未发现本项目的用户级安装。"}
    if paths.theme_dir.is_symlink() or paths.app_dir.is_symlink():
        raise InstallerError("主题或程序目录是符号链接；拒绝自动删除。")

    warnings: list[str] = []
    if manage_service:
        try:
            service.disable_now()
        except service.ServiceError as exc:
            warnings.append(f"停用服务时出现问题：{exc}")
    lock = _acquire_stopped_lock(paths)
    removed: list[str] = []
    try:
        # 1) Restore only the keys that still point at our theme, then reload.
        cfg_record = record.get("config") if record else None
        if isinstance(cfg_record, dict):
            config = paths.fcitx_config
            originals = cfg_record.get("originals") or {}
            if config.exists() and not config.is_symlink():
                text = config.read_text(encoding="utf-8")
                current = read_top_level_values(text, CONFIG_KEYS)
                updates: dict[str, str | None] = {}
                for key in CONFIG_KEYS:
                    if current.get(key) == THEME_ID:
                        originals_value = originals.get(key)
                        updates[key] = originals_value
                if updates:
                    new_text, _ = edit_config_text(text, updates)
                    mode = stat.S_IMODE(config.stat().st_mode)
                    atomic_write_text(config, new_text, mode=mode)
                    removed.append(f"restored:{config}")
                if reload_fcitx:
                    try:
                        result = reload_classicui(runner)
                        if result.status == "error":
                            warnings.append(result.detail)
                    except Exception as exc:
                        warnings.append(f"重新加载 Classic UI 失败：{exc}")
            elif config.is_symlink():
                warnings.append(f"配置文件是符号链接，未恢复：{config}")
        else:
            warnings.append("未找到安装时的配置备份记录；未修改 classicui.conf。")

        # 2) Remove unit / launcher / theme / app only when ownership matches.
        if _unit_is_ours(paths):
            service.remove_unit(paths)
            removed.append(f"unit:{paths.unit_file}")
        if _remove_launcher(paths):
            removed.append(f"launcher:{paths.launcher}")
        if theme_owned:
            shutil.rmtree(paths.theme_dir)
            removed.append(f"theme:{paths.theme_dir}")
        if app_owned:
            shutil.rmtree(paths.app_dir)
            removed.append(f"app:{paths.app_dir}")
        try:
            paths.install_record.unlink()
        except FileNotFoundError:
            pass
        if purge:
            shutil.rmtree(paths.state_dir, ignore_errors=True)
            removed.append(f"state:{paths.state_dir}")
        else:
            # Keep backups, but a later fresh installation must start from
            # the default accent, not inherit an old rotation position.
            for name in ("state.json", "state.json.corrupt"):
                try:
                    (paths.state_dir / name).unlink()
                except FileNotFoundError:
                    pass
        if manage_service:
            try:
                service.daemon_reload()
            except service.ServiceError as exc:
                warnings.append(f"重新加载 systemd 用户单元失败：{exc}")
    finally:
        lock.release()
    return {
        "removed": True,
        "removed_paths": removed,
        "warnings": warnings,
        "purged": purge,
        "backup_kept": bool(record and record.get("config", {}).get("backup") and not purge),
    }


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        prog="install",
        description="安装或卸载 Proxima-Fcitx5-theme（仅当前用户）",
    )
    parser.add_argument("--rebuild", action="store_true", help="先用 Pillow 从 palette.json 重建素材")
    parser.add_argument("--no-service", action="store_true", help="只安装文件/主题/命令，不管理系统服务（测试/无 systemd 用）")
    parser.add_argument("--no-reload", action="store_true", help="不通知正在运行的 Fcitx5 重载")
    parser.add_argument("--uninstall", action="store_true", help="卸载")
    parser.add_argument("--purge", action="store_true", help="卸载时同时删除状态与备份")
    args = parser.parse_args(argv)

    paths = Paths.from_env()
    try:
        palette = load_palette(paths.palette_file)
    except PaletteError as exc:
        print(f"错误：{exc}", file=os.sys.stderr)
        return 1
    try:
        if args.uninstall:
            summary = uninstall(
                paths,
                palette,
                purge=args.purge,
                manage_service=not args.no_service,
                reload_fcitx=not args.no_reload and not args.no_service,
            )
            if not summary.get("removed"):
                print(summary.get("message", "未安装。"))
                return 0
            print("已卸载 Proxima-Fcitx5-theme。")
            for warning in summary.get("warnings", []):
                print(f"提示：{warning}", file=os.sys.stderr)
            for path in summary.get("removed_paths", []):
                print(f"  - {path}")
            if summary.get("backup_kept"):
                print(f"配置备份保留在：{paths.backups_dir}")
            return 0
        summary = install(
            paths,
            palette,
            rebuild=args.rebuild,
            manage_service=not args.no_service,
            reload_fcitx=not args.no_reload and not args.no_service,
        )
    except (InstallerError, ApplyError, service.ServiceError, BundleError) as exc:
        print(f"错误：{exc}", file=os.sys.stderr)
        return 1
    except RuntimeError as exc:
        # require_non_root() and other guard errors are user-facing.
        print(f"错误：{exc}", file=os.sys.stderr)
        return 1
    print("Proxima-Fcitx5-theme 已安装。")
    print(f"  主题目录：{summary['theme_dir']}")
    print(f"  当前强调色：{summary['active_accent']}")
    print(f"  命令入口：{summary['launcher']}")
    print(f"  服务：{'已启动' if summary['service_started'] else '未启动（--no-service）'}")
    if summary.get("config", {}).get("backup"):
        print(f"  原配置备份：{summary['config']['backup']}")
    for warning in summary.get("warnings", []):
        print(f"提示：{warning}", file=os.sys.stderr)
    print("日常使用：`isoline-theme status`、`isoline-theme next`、`isoline-theme pause`。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
