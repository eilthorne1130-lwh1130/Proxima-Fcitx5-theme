#!/usr/bin/env python3
"""Drive a temporary Fcitx5 input context over D-Bus and capture the panel.

Development / verification helper only. It never edits configuration and does
not send synthetic keyboard input to real applications. The temporary input
context is removed and Fcitx's activation state is restored when it exits.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

import gi

gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib  # noqa: E402
from PIL import Image  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PANEL_FILL = (0x20, 0x2A, 0x30)
PORTAL_DEST = "org.freedesktop.portal.Fcitx"
PORTAL_OBJ = "/org/freedesktop/portal/inputmethod"
PORTAL_IFACE = "org.fcitx.Fcitx.InputMethod1"
IC_IFACE = "org.fcitx.Fcitx.InputContext1"
CONTROLLER_DEST = "org.fcitx.Fcitx5"
CONTROLLER_OBJ = "/controller"
CONTROLLER_IFACE = "org.fcitx.Fcitx.Controller1"


def sh(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, **kwargs)


def fcitx_state() -> int:
    proc = sh(["fcitx5-remote"])
    try:
        return int(proc.stdout.strip())
    except ValueError:
        return 1


def fcitx_im() -> str:
    return sh(["fcitx5-remote", "-n"]).stdout.strip()


def crop_panel(image_path: Path, out_path: Path, tolerance: int = 5) -> tuple[int, int, int, int] | None:
    im = Image.open(image_path).convert("RGB")
    w, h = im.size
    px = im.load()
    # Find the largest connected region of exact graphite fill. The panel's
    # fill is continuous around its text and selected pill.
    mask = bytearray(w * h)
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            if (
                abs(r - PANEL_FILL[0]) <= tolerance
                and abs(g - PANEL_FILL[1]) <= tolerance
                and abs(b - PANEL_FILL[2]) <= tolerance
            ):
                mask[y * w + x] = 1
    seen = bytearray(w * h)
    best = None
    best_count = 0
    for start in range(w * h):
        if not mask[start] or seen[start]:
            continue
        q = deque([start])
        seen[start] = 1
        count = 0
        minx, maxx, miny, maxy = w, 0, h, 0
        while q:
            idx = q.popleft()
            count += 1
            yy, xx = divmod(idx, w)
            if xx < minx:
                minx = xx
            if xx > maxx:
                maxx = xx
            if yy < miny:
                miny = yy
            if yy > maxy:
                maxy = yy
            for nx, ny in ((xx - 1, yy), (xx + 1, yy), (xx, yy - 1), (xx, yy + 1)):
                if 0 <= nx < w and 0 <= ny < h:
                    ni = ny * w + nx
                    if mask[ni] and not seen[ni]:
                        seen[ni] = 1
                        q.append(ni)
        if count > best_count:
            best_count = count
            best = (minx, miny, maxx, maxy)
    if best is None or best_count < 2000:
        return None
    minx, miny, maxx, maxy = best
    pad = 8
    # The synthetic DBus test context makes Niri decorate Fcitx's fallback
    # toplevel window. Its white title bar touches the panel's top edge, so the
    # top crop stops just above the panel border instead of including padding.
    box = (max(0, minx - pad), max(0, miny - 3), min(w, maxx + pad + 1), min(h, maxy + pad + 1))
    im.crop(box).save(out_path)
    return box


class TestInputContext:
    def __init__(self, cursor: tuple[int, int]) -> None:
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.cursor = cursor
        self.path: str | None = None
        self.orig_state = fcitx_state()
        self.orig_im = fcitx_im()
        self.created = False

    def _call(self, method: str, params: GLib.Variant | None = None):
        return self.bus.call_sync(
            PORTAL_DEST,
            self.path,
            IC_IFACE,
            method,
            params,
            None,
            Gio.DBusCallFlags.NONE,
            5000,
            None,
        )

    def _controller(self, method: str, params: GLib.Variant | None = None):
        return self.bus.call_sync(
            CONTROLLER_DEST,
            CONTROLLER_OBJ,
            CONTROLLER_IFACE,
            method,
            params,
            None,
            Gio.DBusCallFlags.NONE,
            5000,
            None,
        )

    def create(self) -> str:
        res = self.bus.call_sync(
            PORTAL_DEST,
            PORTAL_OBJ,
            PORTAL_IFACE,
            "CreateInputContext",
            GLib.Variant("(a(ss))", ([("program", "proxima-live-test"), ("display", "wayland:")],)),
            GLib.VariantType("(oay)"),
            Gio.DBusCallFlags.NONE,
            5000,
            None,
        )
        path, _uuid = res.unpack()
        self.path = path
        self.created = True
        self._call("SetCapability", GLib.Variant("(t)", (0x60,)))
        x, y = self.cursor
        self._call("SetCursorRectV2", GLib.Variant("(iiiid)", (x, y, 2, 20, 1.0)))
        self._call("FocusIn")
        # Activate Rime for this temporary context only.
        self._controller("SetCurrentIM", GLib.Variant("(s)", ("rime",)))
        self._controller("Activate")
        return path

    def keys(self, text: str) -> tuple[int, int]:
        handled = 0
        for ch in text:
            if ch == " ":
                kv = 0x20
            elif ch.isalpha() and ch.isascii():
                kv = ord(ch.lower())
            else:
                raise ValueError(f"unsupported test key: {ch!r}")
            press = self._call(
                "ProcessKeyEvent", GLib.Variant("(uuubu)", (kv, 0, 0, False, 0))
            ).unpack()[0]
            self._call("ProcessKeyEvent", GLib.Variant("(uuubu)", (kv, 0, 0, True, 0)))
            handled += 1 if press else 0
            time.sleep(0.03)
        return handled, len(text)

    def close(self) -> None:
        if self.path:
            try:
                self._call("FocusOut")
            except Exception:
                pass
            try:
                self._call("DestroyIC")
            except Exception:
                pass
            self.path = None
        # Best-effort restoration of the previous activation state. When
        # inactive, Fcitx reports the first group item as current IM.
        try:
            if self.orig_state == 2:
                if self.orig_im:
                    self._controller("SetCurrentIM", GLib.Variant("(s)", (self.orig_im,)))
                self._controller("Activate")
            else:
                self._controller("Deactivate")
        except Exception:
            pass


def capture() -> bytes:
    proc = subprocess.run(["grim", "-t", "png", "-"], capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"grim failed: {proc.stderr.decode(errors='replace')}")
    return proc.stdout


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="nihao")
    parser.add_argument("--post-input", default="")
    parser.add_argument("--during", default="", help="shell command run while the context is open")
    parser.add_argument("--cursor", nargs=2, type=int, default=[420, 280])
    parser.add_argument("--wait", type=float, default=0.8)
    parser.add_argument("--screenshot", required=True)
    parser.add_argument("--crop", default="")
    parser.add_argument("--no-activate", action="store_true")
    args = parser.parse_args()

    if not shutil.which("grim"):
        print("grim is required for live capture", file=sys.stderr)
        return 2
    ctx = TestInputContext(tuple(args.cursor))
    try:
        path = ctx.create()
        print(f"input-context {path}")
        handled, total = ctx.keys(args.input)
        print(f"keys handled by IM: {handled}/{total}")
        time.sleep(args.wait)
        if args.during:
            print(f"during: {args.during}")
            subprocess.run(args.during, shell=True, check=False)
            time.sleep(0.25)
        if args.post_input:
            handled2, total2 = ctx.keys(args.post_input)
            print(f"post keys handled by IM: {handled2}/{total2}")
            time.sleep(0.6)
        shot = Path(args.screenshot)
        shot.parent.mkdir(parents=True, exist_ok=True)
        if args.crop:
            crop_path = Path(args.crop)
            crop_path.parent.mkdir(parents=True, exist_ok=True)
            for attempt in range(4):
                png = capture()
                shot.write_bytes(png)
                box = crop_panel(shot, crop_path)
                if box:
                    print(f"screenshot {shot}")
                    print(f"crop {box} -> {crop_path}")
                    break
                time.sleep(0.5)
            else:
                print("错误：截图中未检测到 Fcitx 面板（窗口可能尚未映射）", file=sys.stderr)
                return 1
        else:
            png = capture()
            shot.write_bytes(png)
            print(f"screenshot {shot}")
    finally:
        ctx.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
