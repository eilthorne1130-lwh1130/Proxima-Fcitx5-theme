"""CLI-side control transport: daemon IPC with a locked direct fallback."""

from __future__ import annotations

import json
import socket
import time
from typing import Any, Callable

from .apply import ApplyError, ApplyResult, apply_accent
from .lock import FileLock, LockBusy
from .palette import Palette
from .paths import Paths
from .state import ApplyRecord, load_state, save_state


class IpcUnavailable(RuntimeError):
    pass


class IpcCommandError(RuntimeError):
    pass


class ClientError(RuntimeError):
    pass


def ipc_request(socket_file: str, payload: dict[str, Any], timeout: float = 3.0) -> dict[str, Any]:
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        try:
            sock.connect(socket_file)
        except OSError as exc:
            raise IpcUnavailable(str(exc)) from exc
        data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        try:
            sock.sendall(data)
            chunks: list[bytes] = []
            while True:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                chunks.append(chunk)
                if b"\n" in chunk:
                    break
        except OSError as exc:
            raise IpcUnavailable(f"控制连接中断：{exc}") from exc
    finally:
        try:
            sock.close()
        except OSError:
            pass
    raw = b"".join(chunks).split(b"\n", 1)[0].strip()
    if not raw:
        raise IpcUnavailable("控制套接字没有返回数据")
    try:
        response = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise IpcUnavailable(f"控制响应无效：{exc}") from exc
    if not isinstance(response, dict):
        raise IpcUnavailable("控制响应不是对象")
    if not response.get("ok"):
        raise IpcCommandError(str(response.get("error") or "命令失败"))
    return response


def _mutate_without_daemon(
    paths: Paths,
    palette: Palette,
    action: str,
    value: str | None = None,
    *,
    apply_fn: Callable[[Any], ApplyResult] | None = None,
) -> dict[str, Any]:
    paths.ensure_state_dirs()
    lock = FileLock(paths.lock_file)
    try:
        lock.acquire()
    except LockBusy as exc:
        raise ClientError("守护进程正在运行但控制套接字不可用，请稍后重试。") from exc
    try:
        state, warning = load_state(paths.state_file, palette)
        warnings = [warning] if warning else []
        from .bundle import read_active_accent

        marker = read_active_accent(paths.theme_conf)
        if marker in palette.order:
            state.accent = marker
        if action == "next":
            target = palette.resolve_accent(palette.next_id(state.accent))
        elif action == "set":
            if not value:
                raise ClientError("set 需要颜色名称")
            target = palette.resolve_accent(value)
        elif action == "default":
            target = palette.resolve_accent(palette.order[0])
        else:
            raise ClientError(f"未知操作：{action}")
        fn = apply_fn or (lambda accent: apply_accent(paths, palette, accent))
        try:
            result = fn(target)
        except ApplyError as exc:
            result = ApplyResult("error", target.id, str(exc), written=False)
        except Exception as exc:
            result = ApplyResult("error", target.id, str(exc), written=False)
        state.last_apply = ApplyRecord(
            status=result.status,
            at=time.time(),
            accent=target.id,
            detail=result.detail or None,
        )
        if result.written:
            state.accent = target.id
            state.last_switch_at = time.time()
        try:
            save_state(paths.state_file, state)
        except OSError as exc:
            warnings.append(f"保存状态失败：{exc}")
        response: dict[str, Any] = {
            "ok": True,
            "action": action,
            "accent": state.accent,
            "paused": state.paused,
            "next_in_seconds": None,
            "apply": result.as_dict(),
            "direct": True,
            "warnings": warnings,
        }
        if not result.written:
            response["ok"] = False
            response["error"] = result.detail or "应用主题失败"
        return response
    finally:
        lock.release()


def send_manual(
    paths: Paths,
    palette: Palette,
    action: str,
    value: str | None = None,
    *,
    apply_fn: Callable[[Any], ApplyResult] | None = None,
) -> dict[str, Any]:
    """Run next/set/default through the daemon, or directly if it is stopped."""
    payload: dict[str, Any] = {"cmd": action}
    if action == "set":
        payload["accent"] = value or ""
    try:
        return ipc_request(str(paths.socket_file), payload)
    except IpcCommandError:
        raise
    except IpcUnavailable:
        # A daemon may be starting or the socket may be stale. If it holds the
        # lock, retry IPC briefly rather than mutating under it.
        for _ in range(5):
            lock_probe = FileLock(paths.lock_file)
            try:
                lock_probe.acquire()
            except LockBusy:
                time.sleep(0.1)
                try:
                    return ipc_request(str(paths.socket_file), payload)
                except IpcUnavailable:
                    continue
                except IpcCommandError:
                    raise
            else:
                lock_probe.release()
                break
        return _mutate_without_daemon(
            paths, palette, action, value, apply_fn=apply_fn
        )


def require_daemon(
    paths: Paths, payload: dict[str, Any]
) -> dict[str, Any]:
    try:
        return ipc_request(str(paths.socket_file), payload)
    except IpcUnavailable as exc:
        raise ClientError(
            "自动轮换服务未运行。请先执行 `isoline-theme start` 启动服务。"
        ) from exc


def status(
    paths: Paths, palette: Palette, *, fire: Callable[..., dict[str, Any]] | None = None
) -> dict[str, Any]:
    if fire is None:
        fire = ipc_request
    try:
        data = fire(str(paths.socket_file), {"cmd": "status"})
        data["daemon_running"] = True
        data.setdefault("warnings", [])
        return data
    except IpcCommandError as exc:
        raise ClientError(str(exc)) from exc
    except IpcUnavailable:
        pass

    state, warning = load_state(paths.state_file, palette)
    from .bundle import read_active_accent

    marker = read_active_accent(paths.theme_conf)
    warnings = [warning] if warning else []
    if marker in palette.order and marker != state.accent:
        state.accent = marker
    accent = palette.resolve_accent(state.accent)
    next_accent = palette.resolve_accent(palette.next_id(state.accent))
    return {
        "ok": True,
        "daemon_running": False,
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
        "paused": state.paused,
        "next_in_seconds": None,
        "interval_seconds": palette.interval_seconds,
        "last_switch_at": state.last_switch_at,
        "last_apply": state.last_apply.to_dict(),
        "warnings": warnings,
    }
