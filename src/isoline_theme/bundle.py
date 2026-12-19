"""Helpers for the generated theme bundle (stdlib only).

The runtime and installer deliberately avoid importing Pillow. They trust the
bundle only after checking palette hashes, file hashes, PNG headers, config
markers and image references.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import tempfile
from pathlib import Path
from typing import Any

from .palette import Palette, PaletteError, load_palette

MANIFEST_NAME = "manifest.json"
MANIFEST_SCHEMA = 1
GENERATOR = "proxima-fcitx5-theme"
ACCENT_MARKER_RE = re.compile(r"^#\s*isoline-theme\s+accent:\s*([a-z0-9-]+)\s*$")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class BundleError(ValueError):
    """Raised when a generated bundle or theme configuration is invalid."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fsync_dir(path: Path) -> None:
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def atomic_write_bytes(path: str | Path, data: bytes, mode: int = 0o644) -> None:
    """Write ``data`` to ``path`` via same-directory temp file + rename."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, path)
        fsync_dir(path.parent)
    except BaseException:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


def atomic_write_text(path: str | Path, text: str, mode: int = 0o644) -> None:
    atomic_write_bytes(path, text.encode("utf-8"), mode=mode)


def png_size(path: str | Path) -> tuple[int, int]:
    with open(path, "rb") as handle:
        head = handle.read(24)
    if len(head) < 24 or head[:8] != PNG_SIGNATURE or head[12:16] != b"IHDR":
        raise BundleError(f"不是有效的 PNG 文件：{path}")
    width, height = struct.unpack(">II", head[16:24])
    if width <= 0 or height <= 0:
        raise BundleError(f"PNG 尺寸无效：{path}")
    return int(width), int(height)


def parse_theme_conf(text: str) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    """Parse the subset of Fcitx's INI used by theme.conf.

    Returns ``(root, sections)``. Comments and duplicate keys follow Fcitx's
    INI behavior closely enough for validation; values are not unescaped.
    """
    root: dict[str, str] = {}
    sections: dict[str, dict[str, str]] = {}
    current: dict[str, str] = root
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            name = line[1:-1].strip()
            current = sections.setdefault(name, {})
            continue
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        current[key.strip()] = value.strip()
    return root, sections


def accent_marker(text: str) -> str | None:
    for line in text.splitlines():
        match = ACCENT_MARKER_RE.match(line.strip())
        if match:
            return match.group(1).lower()
    return None


def expected_image_names(palette: Palette) -> list[str]:
    names = ["panel.png", "panel@2x.png", "menu-check.png", "menu-check@2x.png"]
    names += ["menu-arrow.png", "menu-arrow@2x.png"]
    for accent in palette.accents:
        for stem in ("highlight", "prev", "next"):
            names.append(f"{stem}-{accent.id}.png")
            names.append(f"{stem}-{accent.id}@2x.png")
    return names


def expected_config_names(palette: Palette) -> list[str]:
    return [f"variants/theme-{accent.id}.conf" for accent in palette.accents] + [
        "theme.conf"
    ]


def validate_theme_conf_text(
    text: str, palette: Palette, accent_id: str, existing_files: set[str]
) -> None:
    marker = accent_marker(text)
    if marker != accent_id:
        raise BundleError(
            f"theme.conf 标记应为 {accent_id}，实际为 {marker!r}"
        )
    root, sections = parse_theme_conf(text)
    # fcitx5-gtk's client-side input window parses theme.conf with GKeyFile,
    # which rejects the whole file if any key precedes the first [section].
    # Fcitx's own parser accepts root keys such as SupportedScale=2, so this
    # would silently make GTK-based apps fall back to the default theme.
    if root:
        raise BundleError(
            "theme.conf 不能包含根级键（例如 SupportedScale），"
            "否则 fcitx5-gtk 的 GKeyFile 会拒绝解析整个文件"
        )
    if "AccentColorField" in sections:
        raise BundleError("theme.conf 不应包含 AccentColorField（会覆盖轮换色）")

    metadata = sections.get("Metadata", {})
    for field in ("Name", "Version", "Author", "Description"):
        if not metadata.get(field):
            raise BundleError(f"theme.conf 缺少 Metadata/{field}")
    panel = sections.get("InputPanel", {})
    if panel.get("NormalColor", "").upper() != palette.colors["candidate_text"].upper():
        raise BundleError("NormalColor 与调色板不一致")
    if panel.get("HighlightCandidateColor", "").upper() != palette.colors["selected_text"].upper():
        raise BundleError("HighlightCandidateColor 与调色板不一致")
    if "CandidateLabelColor" not in panel or "CandidateCommentColor" not in panel:
        raise BundleError("缺少候选编号或注释颜色")

    accent = palette.accent(accent_id)
    for section_name in (
        "InputPanel",
        "InputPanel/Background",
        "InputPanel/Background/Margin",
        "InputPanel/Highlight",
        "InputPanel/Highlight/Margin",
        "InputPanel/Highlight/HighlightClickMargin",
        "InputPanel/ContentMargin",
        "InputPanel/TextMargin",
        "InputPanel/PrevPage",
        "InputPanel/NextPage",
        "Menu",
        "Menu/Background",
        "Menu/Highlight",
    ):
        if section_name not in sections:
            raise BundleError(f"theme.conf 缺少 [{section_name}]")

    background = sections["InputPanel/Background"]
    if background.get("Image") != "panel.png":
        raise BundleError("InputPanel/Background 必须引用 panel.png")
    if background.get("Overlay"):
        raise BundleError("theme.conf 不应再包含顶部 Overlay 状态条")
    highlight = sections["InputPanel/Highlight"]
    if highlight.get("Image") != f"highlight-{accent.id}.png":
        raise BundleError("高亮图与强调色不一致")
    for section_name, prefix in (
        ("InputPanel/PrevPage", "prev"),
        ("InputPanel/NextPage", "next"),
        ("Menu/Background", "panel"),
        ("Menu/Highlight", "highlight"),
        ("Menu/CheckBox", "menu-check"),
        ("Menu/SubMenu", "menu-arrow"),
    ):
        image = sections.get(section_name, {}).get("Image")
        if image is None:
            raise BundleError(f"[{section_name}] 缺少 Image")
        if prefix in ("highlight", "prev", "next"):
            expected = f"{prefix}-{accent.id}.png"
        else:
            expected = f"{prefix}.png"
        if image != expected:
            raise BundleError(f"[{section_name}] Image 应为 {expected}，实际 {image}")
        if image not in existing_files:
            raise BundleError(f"主题引用不存在的图片：{image}")

    # Selected candidate colours must be the configured dark tone.
    if panel.get("HighlightCandidateLabelColor", "").upper() != palette.colors["selected_label_text"].upper():
        raise BundleError("HighlightCandidateLabelColor 与调色板不一致")
    if panel.get("HighlightCandidateCommentColor", "").upper() != palette.colors["selected_aux_text"].upper():
        raise BundleError("HighlightCandidateCommentColor 与调色板不一致")
    if highlight.get("Color", "").upper() != accent.hex.upper():
        raise BundleError("高亮 fallback 颜色与强调色不一致")


def _safe_relpath(value: str) -> Path:
    p = Path(value)
    if p.is_absolute() or ".." in p.parts or p == Path("."):
        raise BundleError(f"清单包含非法路径：{value!r}")
    return p


def validate_bundle(bundle_dir: str | Path, palette_path: str | Path) -> dict[str, Any]:
    bundle_dir = Path(bundle_dir)
    palette_path = Path(palette_path)
    palette = load_palette(palette_path)
    palette_sha = sha256_file(palette_path)
    manifest_path = bundle_dir / MANIFEST_NAME
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise BundleError(f"找不到主题清单：{manifest_path}") from exc
    except json.JSONDecodeError as exc:
        raise BundleError(f"主题清单 JSON 无效：{exc}") from exc

    if not isinstance(manifest, dict) or manifest.get("schema") != MANIFEST_SCHEMA:
        raise BundleError("主题清单 schema 不匹配")
    if manifest.get("generator") != GENERATOR:
        raise BundleError("主题清单不是由本项目生成")
    if manifest.get("theme_id") != palette.theme["id"]:
        raise BundleError("主题清单 theme_id 不匹配")
    if manifest.get("palette_sha256") != palette_sha:
        raise BundleError("dist 素材与 palette.json 不一致，请先重建素材（--rebuild）")
    if manifest.get("interval_seconds") != palette.interval_seconds:
        raise BundleError("主题清单轮换间隔与调色板不一致")
    if manifest.get("accents") != [a.id for a in palette.accents]:
        raise BundleError("主题清单强调色列表与调色板不一致")
    if manifest.get("order") != list(palette.order):
        raise BundleError("主题清单轮换顺序与调色板不一致")

    files = manifest.get("files")
    if not isinstance(files, dict):
        raise BundleError("主题清单缺少 files")
    expected = set(expected_image_names(palette)) | set(expected_config_names(palette))
    if set(files) != expected:
        missing = sorted(expected - set(files))
        extra = sorted(set(files) - expected)
        raise BundleError(f"主题清单文件集合不匹配；缺少={missing[:5]} 多余={extra[:5]}")

    existing_images: set[str] = set()
    for rel, meta in files.items():
        rel_path = _safe_relpath(rel)
        full = bundle_dir / rel_path
        if not full.is_file():
            raise BundleError(f"缺少主题文件：{rel}")
        if not isinstance(meta, dict) or not isinstance(meta.get("sha256"), str):
            raise BundleError(f"清单条目无效：{rel}")
        actual_sha = sha256_file(full)
        if actual_sha != meta["sha256"]:
            raise BundleError(f"文件哈希不匹配：{rel}")
        kind = meta.get("kind")
        if rel.endswith(".png"):
            if kind != "image":
                raise BundleError(f"PNG 条目的 kind 应为 image：{rel}")
            width, height = png_size(full)
            if (width, height) != (meta.get("width"), meta.get("height")):
                raise BundleError(f"PNG 尺寸与清单不符：{rel}")
            lw, lh = meta.get("logical_width"), meta.get("logical_height")
            if not isinstance(lw, int) or not isinstance(lh, int):
                raise BundleError(f"缺少逻辑尺寸：{rel}")
            expected_w, expected_h = lw * 2, lh * 2
            if rel.endswith("@2x.png"):
                if width != expected_w or height != expected_h:
                    raise BundleError(f"@2x 图像尺寸不匹配：{rel}")
            else:
                if width != lw or height != lh:
                    raise BundleError(f"1x 图像尺寸不匹配：{rel}")
            existing_images.add(rel)
        elif kind == "config":
            if not rel.endswith(".conf"):
                raise BundleError(f"配置条目应为 .conf：{rel}")
        else:
            raise BundleError(f"未知文件类型：{rel}")

    image_files = {name for name in existing_images if not name.endswith("@2x.png")}
    for accent in palette.accents:
        for rel in (f"variants/theme-{accent.id}.conf", "theme.conf"):
            text = (bundle_dir / rel).read_text(encoding="utf-8")
            if rel == "theme.conf":
                marker = palette.order[0]
            else:
                marker = accent.id
            validate_theme_conf_text(text, palette, marker, image_files)

    return manifest


def read_active_accent(theme_conf: str | Path) -> str | None:
    try:
        return accent_marker(Path(theme_conf).read_text(encoding="utf-8"))
    except OSError:
        return None


def file_mode(path: str | Path) -> int:
    return os.stat(path).st_mode & 0o777


__all__ = [
    "BundleError",
    "MANIFEST_NAME",
    "MANIFEST_SCHEMA",
    "GENERATOR",
    "accent_marker",
    "atomic_write_bytes",
    "atomic_write_text",
    "expected_config_names",
    "expected_image_names",
    "fsync_dir",
    "parse_theme_conf",
    "png_size",
    "read_active_accent",
    "sha256_bytes",
    "sha256_file",
    "validate_bundle",
    "validate_theme_conf_text",
]
