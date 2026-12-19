"""Single source of truth for Proxima's colours, geometry and rotation order."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class PaletteError(ValueError):
    """Raised when palette.json is malformed or fails contrast checks."""


def parse_hex(value: str) -> tuple[int, int, int]:
    if not isinstance(value, str) or not HEX_RE.match(value):
        raise PaletteError(f"无效的颜色值：{value!r}（需要 #RRGGBB）")
    return int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16)


def format_hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)


def relative_luminance(value: str) -> float:
    channels = []
    for raw in parse_hex(value):
        c = raw / 255.0
        channels.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = channels
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(foreground: str, background: str) -> float:
    a = relative_luminance(foreground)
    b = relative_luminance(background)
    light, dark = max(a, b), min(a, b)
    return (light + 0.05) / (dark + 0.05)


@dataclass(frozen=True)
class Accent:
    id: str
    name: str
    en: str
    hex: str
    index: int


@dataclass(frozen=True)
class Palette:
    raw: dict[str, Any]
    theme: dict[str, Any]
    colors: dict[str, str]
    accents: tuple[Accent, ...]
    order: tuple[str, ...]
    interval_seconds: int
    geometry: dict[str, Any]
    contrast_min: dict[str, float]

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(accent.id for accent in self.accents)

    def accent(self, value: str) -> Accent:
        key = value.strip().lower()
        for accent in self.accents:
            if key in (accent.id, accent.en.lower(), accent.name, accent.hex.lower()):
                return accent
        raise PaletteError(
            f"未知颜色 {value!r}；可选：{', '.join(self.ids)}"
        )

    def order_accents(self) -> tuple[Accent, ...]:
        by_id = {accent.id: accent for accent in self.accents}
        return tuple(by_id[accent_id] for accent_id in self.order)

    def next_id(self, current: str, steps: int = 1) -> str:
        try:
            idx = self.order.index(current)
        except ValueError as exc:
            raise PaletteError(f"未知强调色：{current!r}") from exc
        return self.order[(idx + steps) % len(self.order)]

    def resolve_accent(self, value: str) -> Accent:
        accent = self.accent(value)
        if accent.id not in self.order:
            raise PaletteError(f"强调色 {accent.id} 不在轮换顺序中")
        return accent

    def contrast_report(self) -> list[dict[str, Any]]:
        bg = self.colors["panel"]
        checks: list[dict[str, Any]] = []
        for role in ("candidate_text", "label_text", "aux_text", "preedit_text"):
            fg = self.colors[role]
            ratio = contrast_ratio(fg, bg)
            checks.append(
                {
                    "role": role,
                    "foreground": fg,
                    "background": bg,
                    "ratio": round(ratio, 2),
                    "minimum": self.contrast_min.get(role, 4.5),
                }
            )
        for accent in self.accents:
            for role, bg_role in (
                ("selected_text", accent.hex),
                ("selected_label_text", accent.hex),
                ("selected_aux_text", accent.hex),
            ):
                fg = self.colors[role]
                ratio = contrast_ratio(fg, bg_role)
                checks.append(
                    {
                        "role": f"{accent.id}:{role}",
                        "foreground": fg,
                        "background": bg_role,
                        "ratio": round(ratio, 2),
                        "minimum": self.contrast_min.get(role, 4.5),
                    }
                )
        return checks

    def assert_contrast(self) -> None:
        failures = [
            c for c in self.contrast_report() if c["ratio"] + 1e-9 < c["minimum"]
        ]
        if failures:
            details = "; ".join(
                f"{f['role']} {f['foreground']} on {f['background']} = "
                f"{f['ratio']} < {f['minimum']}"
                for f in failures
            )
            raise PaletteError(f"文字对比度不足：{details}")


def _require_mapping(raw: dict[str, Any], key: str) -> dict[str, Any]:
    value = raw.get(key)
    if not isinstance(value, dict):
        raise PaletteError(f"palette.json 缺少对象 {key!r}")
    return value


def load_palette(path: str | Path) -> Palette:
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise PaletteError(f"找不到调色板：{path}") from exc
    except json.JSONDecodeError as exc:
        raise PaletteError(f"调色板 JSON 无效：{exc}") from exc
    if not isinstance(raw, dict) or raw.get("schema") != 1:
        raise PaletteError("palette.json 需要 schema = 1")

    theme = _require_mapping(raw, "theme")
    colors = _require_mapping(raw, "colors")
    rotation = _require_mapping(raw, "rotation")
    geometry = _require_mapping(raw, "geometry")
    contrast_min = _require_mapping(raw, "contrast_min")

    for required in ("id", "name", "name_zh", "author", "description", "version"):
        if required not in theme:
            raise PaletteError(f"theme 缺少字段 {required!r}")
    if theme["id"] != "proxima-isoline":
        raise PaletteError("theme.id 必须保持 proxima-isoline（安装器按此识别所有权）")

    for key, value in colors.items():
        parse_hex(value)
    for required in (
        "panel",
        "deep",
        "border",
        "preedit_text",
        "candidate_text",
        "label_text",
        "aux_text",
        "selected_text",
        "selected_label_text",
        "selected_aux_text",
    ):
        if required not in colors:
            raise PaletteError(f"colors 缺少字段 {required!r}")

    raw_accents = raw.get("accents")
    if not isinstance(raw_accents, list) or not raw_accents:
        raise PaletteError("accents 必须是非空数组")
    accents: list[Accent] = []
    seen: set[str] = set()
    for idx, item in enumerate(raw_accents):
        if not isinstance(item, dict):
            raise PaletteError("accents 条目必须是对象")
        for field in ("id", "name", "en", "hex"):
            if not isinstance(item.get(field), str) or not item[field].strip():
                raise PaletteError(f"accents[{idx}] 缺少字段 {field!r}")
        accent_id = item["id"].strip().lower()
        if not re.match(r"^[a-z][a-z0-9-]*$", accent_id):
            raise PaletteError(f"强调色 id 不合法：{accent_id!r}")
        if accent_id in seen:
            raise PaletteError(f"强调色 id 重复：{accent_id}")
        seen.add(accent_id)
        parse_hex(item["hex"])
        accents.append(
            Accent(
                id=accent_id,
                name=item["name"],
                en=item["en"],
                hex=item["hex"].upper(),
                index=idx,
            )
        )

    order_raw = rotation.get("order")
    if not isinstance(order_raw, list) or not all(isinstance(x, str) for x in order_raw):
        raise PaletteError("rotation.order 必须是字符串数组")
    order = tuple(x.lower() for x in order_raw)
    if len(set(order)) != len(order) or set(order) != seen:
        raise PaletteError("rotation.order 必须恰好包含全部强调色且不重复")
    interval = rotation.get("interval_seconds")
    if not isinstance(interval, int) or isinstance(interval, bool) or interval < 1:
        raise PaletteError("rotation.interval_seconds 必须是正整数")

    # Geometry sanity: every entry used by the builder must be numeric/list.
    for key, value in geometry.items():
        if isinstance(value, bool):
            raise PaletteError(f"geometry.{key} 不能是布尔值")
        if not isinstance(value, (int, list)):
            raise PaletteError(f"geometry.{key} 类型无效")
    if geometry.get("panel_radius", 0) < 4 or geometry.get("highlight_radius", 0) < 2:
        raise PaletteError("圆角过小")
    if geometry.get("panel_slice", 0) < geometry.get("panel_radius", 0):
        raise PaletteError("panel_slice 必须不小于 panel_radius，否则圆角会被拉伸")
    if geometry.get("highlight_slice", 0) < geometry.get("highlight_radius", 0):
        raise PaletteError("highlight_slice 必须不小于 highlight_radius")
    # Classic UI uses [InputPanel/Highlight/Margin] both as the 9-slice margin
    # and as the expansion around the candidate text. Keeping two palette
    # values that silently disagree would make the preview and real panel differ.
    if geometry.get("highlight_margin") != geometry.get("highlight_slice"):
        raise PaletteError(
            "highlight_margin 必须等于 highlight_slice：Classic UI 把 "
            "[InputPanel/Highlight/Margin] 同时用作九宫格切片边距和高亮外扩边距"
        )

    numeric_min: dict[str, float] = {}
    for key, value in contrast_min.items():
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise PaletteError(f"contrast_min.{key} 必须是数字")
        numeric_min[key] = float(value)

    palette = Palette(
        raw=raw,
        theme=theme,
        colors=colors,
        accents=tuple(accents),
        order=order,
        interval_seconds=interval,
        geometry=geometry,
        contrast_min=numeric_min,
    )
    palette.assert_contrast()
    return palette


def default_palette(repo_root: Path | None = None) -> Palette:
    if repo_root is None:
        repo_root = Path(__file__).resolve().parents[2]
    return load_palette(Path(repo_root) / "palette.json")
