"""Long-running rotation daemon with one monotonic timer and a Unix socket."""

from __future__ import annotations

import json
import logging
import os
import selectors
import signal
import socket
import sys
from typing import Any

from .engine import RotationEngine
from .lock import FileLock, LockBusy
from .palette import Palette
from .paths import Paths

LOG = logging.getLogger("isoline_theme.daemon")
MAX_REQUEST = 64 * 1024


def _recv_request(conn: socket.socket) -> dict[str, Any]:
    conn.settimeout(2.0)
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = conn.recv(4096)
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
        if total > MAX_REQUEST:
            raise ValueError("请求过大")
        if b"\n" in chunk:
            break
    raw = b"".join(chunks).split(b"\n", 1)[0].strip()
    if not raw:
        raise ValueError("空请求")
    req = json.loads(raw.decode("utf-8"))
    if not isinstance(req, dict):
        raise ValueError("请求必须是 JSON 对象")
    return req


def _send_response(conn: socket.socket, response: dict[str, Any]) -> None:
    data = (json.dumps(response, ensure_ascii=False) + "\n").encode("utf-8")
    conn.sendall(data)


def dispatch(engine: RotationEngine, req: dict[str, Any]) -> dict[str, Any]:
    cmd = req.get("cmd")
    if cmd == "ping":
        return {"ok": True, "pong": True, "pid": os.getpid()}
    if cmd == "status":
        data = engine.status()
        data["pid"] = os.getpid()
        return {"ok": True, **data}
    if cmd == "pause":
        return {"ok": True, **engine.pause()}
    if cmd == "resume":
        return {"ok": True, **engine.resume()}
    if cmd == "next":
        return {"ok": True, **engine.manual_next()}
    if cmd == "set":
        value = req.get("accent")
        if not isinstance(value, str) or not value.strip():
            raise ValueError("set 需要 accent 参数")
        return {"ok": True, **engine.manual_set(value)}
    if cmd == "default":
        return {"ok": True, **engine.manual_default()}
    if cmd == "start_fresh":
        return {"ok": True, **engine.start_fresh()}
    raise ValueError(f"未知命令：{cmd!r}")


def _handle_connection(
    conn: socket.socket, engine: RotationEngine, server_socket: socket.socket
) -> None:
    try:
        conn.settimeout(2.0)
        req = _recv_request(conn)
        try:
            response = dispatch(engine, req)
        except Exception as exc:  # bad command/state errors stay inside the server
            LOG.warning("命令 %r 失败：%s", req.get("cmd"), exc)
            response = {"ok": False, "error": str(exc)}
        _send_response(conn, response)
    except Exception as exc:
        LOG.debug("控制连接异常：%s", exc)
        try:
            _send_response(conn, {"ok": False, "error": f"无效请求：{exc}"})
        except OSError:
            pass
    finally:
        try:
            conn.close()
        except OSError:
            pass


def daemon_main(paths: Paths, palette: Palette) -> int:
    if not LOG.handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
            stream=sys.stderr,
        )

    paths.ensure_state_dirs()
    lock = FileLock(paths.lock_file)
    try:
        lock.acquire()
    except LockBusy:
        LOG.warning("另一个 isoline-theme 守护进程已在运行，本次启动退出。")
        return 0

    server: socket.socket | None = None
    selector = selectors.DefaultSelector()
    wake_r, wake_w = os.pipe()
    old_wakeup = None
    old_handlers: dict[int, Any] = {}
    stop = {"flag": False}

    def _request_stop(signum, frame) -> None:  # noqa: ANN001
        stop["flag"] = True

    try:
        paths.runtime_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(paths.runtime_dir, 0o700)
        except OSError:
            pass

        os.set_blocking(wake_r, False)
        os.set_blocking(wake_w, False)
        old_wakeup = signal.set_wakeup_fd(wake_w, warn_on_full_buffer=False)
        for sig in (signal.SIGTERM, signal.SIGINT):
            old_handlers[sig] = signal.getsignal(sig)
            signal.signal(sig, _request_stop)

        engine = RotationEngine(paths, palette)
        start_info = engine.start()
        LOG.info(
            "守护进程启动：accent=%s paused=%s interval=%ss apply=%s",
            start_info["accent"],
            start_info["paused"],
            palette.interval_seconds,
            start_info["apply"].get("status"),
        )
        for warning in start_info.get("warnings", []):
            LOG.warning("%s", warning)
        if start_info["apply"].get("detail"):
            LOG.info("启动应用：%s", start_info["apply"]["detail"])

        try:
            paths.socket_file.unlink()
        except FileNotFoundError:
            pass
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(paths.socket_file))
        os.chmod(paths.socket_file, 0o600)
        server.listen(8)
        server.setblocking(False)

        selector.register(server, selectors.EVENT_READ, data="accept")
        selector.register(wake_r, selectors.EVENT_READ, data="signal")

        while not stop["flag"]:
            # While paused there is no timer deadline: block until IPC or a
            # signal instead of waking on the frozen remaining time.
            timeout = None if engine.state.paused else engine.time_until()
            if timeout is not None:
                timeout = max(0.0, timeout)
            try:
                events = selector.select(timeout)
            except InterruptedError:
                continue
            for key, _mask in events:
                if key.data == "signal":
                    try:
                        while os.read(wake_r, 256):
                            pass
                    except BlockingIOError:
                        pass
                    continue
                if key.data == "accept":
                    while True:
                        try:
                            conn, _ = server.accept()
                        except BlockingIOError:
                            break
                        _handle_connection(conn, engine, server)
            if stop["flag"]:
                break
            if engine.is_due():
                result = engine.tick()
                if result is not None:
                    LOG.info(
                        "轮换 → %s：%s%s",
                        result.accent,
                        result.status,
                        f"（{result.detail}）" if result.detail else "",
                    )
                    if result.status == "error":
                        LOG.warning("轮换重载失败，将在下一周期重试：%s", result.detail)
    except KeyboardInterrupt:
        LOG.info("收到中断，退出。")
    finally:
        if server is not None:
            try:
                selector.unregister(server)
            except Exception:
                pass
            try:
                server.close()
            except OSError:
                pass
        try:
            selector.close()
        except Exception:
            pass
        try:
            paths.socket_file.unlink()
        except OSError:
            pass
        for sig, handler in old_handlers.items():
            try:
                signal.signal(sig, handler)
            except Exception:
                pass
        if old_wakeup is not None:
            try:
                signal.set_wakeup_fd(old_wakeup)
            except Exception:
                pass
        for fd in (wake_r, wake_w):
            try:
                os.close(fd)
            except OSError:
                pass
        lock.release()
        LOG.info("守护进程已停止。")
    return 0
