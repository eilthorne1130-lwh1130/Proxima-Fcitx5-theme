#!/usr/bin/env python3
"""Render a design preview from the actual generated theme bundle.

This is an offline approximation of Fcitx Classic UI's 9-slice painting and
layout, not a screenshot. It is useful for iterating on art without restarting
Fcitx; real verification is done separately against the live panel.
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "dist" / "proxima-isoline"

ACCENT_NAMES = {
    "sage": ("Sage", "苔绿", "#8ABFA3"),
    "glacier": ("Glacier", "冰蓝", "#83B8D5"),
    "lavender": ("Lavender", "薰衣草紫", "#C5A1D9"),
    "amber": ("Amber", "琥珀", "#D9AA79"),
    "rose": ("Rose", "玫瑰", "#D58F99"),
}


def font_file(pattern: str) -> str:
    try:
        out = subprocess.check_output(
            ["fc-match", "-f", "%{file}", pattern], text=True, timeout=5
        ).strip()
        if out:
            return out
    except Exception:
        pass
    return "/usr/share/fonts/TTF/DejaVuSans.ttf"


def load_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size=size)


def hex_rgba(value: str, alpha: int = 255) -> tuple[int, int, int, int]:
    return int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16), alpha


def nine_slice(
    image: Image.Image,
    target_w: int,
    target_h: int,
    margin: int,
    scale: int,
) -> Image.Image:
    """Approximate cairo's tiled scaling used by Classic UI."""
    src = image.convert("RGBA")
    sm = margin * scale
    sw, sh = src.size
    tw, th = target_w, target_h
    out = Image.new("RGBA", (tw, th), (0, 0, 0, 0))

    xs_src = [0, sm, sw - sm, sw]
    ys_src = [0, sm, sh - sm, sh]
    xs_dst = [0, sm, tw - sm, tw]
    ys_dst = [0, sm, th - sm, th]

    for row in range(3):
        for col in range(3):
            sx0, sx1 = xs_src[col], xs_src[col + 1]
            sy0, sy1 = ys_src[row], ys_src[row + 1]
            dx0, dx1 = xs_dst[col], xs_dst[col + 1]
            dy0, dy1 = ys_dst[row], ys_dst[row + 1]
            if dx1 <= dx0 or dy1 <= dy0 or sx1 <= sx0 or sy1 <= sy0:
                continue
            tile = src.crop((sx0, sy0, sx1, sy1))
            if tile.size != (dx1 - dx0, dy1 - dy0):
                tile = tile.resize((dx1 - dx0, dy1 - dy0), Image.Resampling.LANCZOS)
            out.alpha_composite(tile, (dx0, dy0))
    return out


def load_image(name: str, scale: int) -> Image.Image:
    suffix = "@2x" if scale == 2 else ""
    return Image.open(BUNDLE / f"{name}{suffix}.png").convert("RGBA")


def render_panel(
    accent_id: str,
    *,
    pinyin: str = "ni hao",
    candidates: list[tuple[str, str, str]],
    show_page: bool = True,
    scale: int = 2,
) -> Image.Image:
    """Compose one mock input panel at ``scale`` pixels per logical px."""
    accent_en, accent_zh, accent_hex = ACCENT_NAMES[accent_id]
    panel_rgb = "#202A30"
    border = "#354943"
    normal = "#D1DCD5"
    label_color = "#82958C"
    aux_color = "#849B91"
    selected_text = "#151D23"
    selected_label = "#19252B"
    selected_aux = "#26363A"

    geom = {
        "content_h": 6,
        "content_v": 3,
        "tm_h": 4,
        "tm_v": 3,
        "hm": 5,
        "panel_radius": 8,
        "panel_slice": 12,
        "highlight_slice": 5,
    }
    cjk_path = font_file("Sans:lang=zh-cn")
    ui_path = font_file("DejaVu Sans")
    size = 15 * scale
    label_size = round(size * 0.88)
    comment_size = round(size * 0.75)
    f_main = load_font(cjk_path, size)
    f_label = load_font(ui_path, label_size)
    f_comment = load_font(cjk_path, comment_size)

    dummy = ImageDraw.Draw(Image.new("RGBA", (8, 8)))

    def text_size(text: str, font: ImageFont.FreeTypeFont) -> tuple[int, int]:
        box = dummy.textbbox((0, 0), text, font=font)
        return box[2] - box[0], box[3] - box[1]

    row_box = dummy.textbbox((0, 0), "你好候选", font=f_main)
    row_h = row_box[3] - row_box[1] + 2 * scale

    # widths in physical pixels
    c_h = geom["content_h"] * scale
    c_v = geom["content_v"] * scale
    tm_h = geom["tm_h"] * scale
    tm_v = geom["tm_v"] * scale
    hm = geom["hm"] * scale

    py_w, py_h = text_size(pinyin, f_main)
    py_line_h = py_h + 2 * tm_v

    measured = []
    for num, word, comment in candidates:
        lw, _ = text_size(num, f_label)
        ww, _ = text_size(word, f_main)
        cw = 0
        if comment:
            cw, _ = text_size(comment, f_comment)
        inner_w = lw + 4 * scale + ww + (6 * scale + cw if comment else 0)
        measured.append((num, word, comment, lw, ww, cw, inner_w))

    row_w = sum(item[6] + 2 * tm_h for item in measured)
    main_w = max(py_w + 2 * tm_h, row_w)
    button_w = 28 * scale if show_page else 0
    panel_w = c_h + main_w + button_w + c_h
    upper_h = py_line_h if pinyin else 0
    row_full_h = row_h + 2 * tm_v
    panel_h = c_v + upper_h + row_full_h + c_v

    # Panel background (9-slice).
    panel = nine_slice(load_image("panel", scale), panel_w, panel_h, geom["panel_slice"], scale)

    draw = ImageDraw.Draw(panel)

    # Preedit (left aligned, top padding).
    if pinyin:
        tx = c_h + tm_h
        ty = c_v + tm_v
        box = draw.textbbox((0, 0), pinyin, font=f_main)
        draw.text((tx - box[0], ty - box[1]), pinyin, font=f_main, fill=hex_rgba(normal))

    row_top = c_v + upper_h
    inner_top = row_top + tm_v
    x = c_h + tm_h

    # Locate selected (index 1 for a representative state).
    selected_idx = min(1, len(measured) - 1)
    for idx, (num, word, comment, lw, ww, cw, inner_w) in enumerate(measured):
        inner_left = x
        if idx == selected_idx:
            hl_w = inner_w + 2 * hm
            hl_h = row_h + 2 * hm
            hl = nine_slice(
                load_image(f"highlight-{accent_id}", scale),
                hl_w,
                hl_h,
                geom["highlight_slice"],
                scale,
            )
            panel.alpha_composite(hl, (inner_left - hm, inner_top - hm))
            draw = ImageDraw.Draw(panel)

        text_color = selected_text if idx == selected_idx else normal
        label_col = selected_label if idx == selected_idx else label_color
        aux_col = selected_aux if idx == selected_idx else aux_color

        cy = inner_top + row_h // 2
        # Center each run vertically around the row's optical middle.
        draw.text((inner_left, cy), num, font=f_label, fill=hex_rgba(label_col), anchor="lm")
        wx = inner_left + lw + 4 * scale
        draw.text((wx, cy), word, font=f_main, fill=hex_rgba(text_color), anchor="lm")
        if comment:
            cx = wx + ww + 6 * scale
            draw.text((cx, cy), comment, font=f_comment, fill=hex_rgba(aux_col), anchor="lm")
        x += inner_w + 2 * tm_h

    # Page chevrons to the right of the candidates row.
    if show_page:
        prev = load_image(f"prev-{accent_id}", scale)
        nxt = load_image(f"next-{accent_id}", scale)
        bx = c_h + main_w
        by = inner_top + (row_h - prev.height) // 2
        panel.alpha_composite(prev, (bx, by))
        panel.alpha_composite(nxt, (bx + prev.width, by))

    draw = ImageDraw.Draw(panel)
    # Label under the panel is added by the caller, not baked in.
    return panel


def make_sheet(panels: list[tuple[str, Image.Image]], out_path: Path, scale: int = 2) -> None:
    bg = "#11171C"
    title_font = load_font(font_file("DejaVu Sans:style=Bold"), 12 * scale)
    meta_font = load_font(font_file("DejaVu Sans"), 10 * scale)
    pad = 26 * scale
    gap = 22 * scale
    label_h = 24 * scale
    max_w = max(im.width for _, im in panels)
    measure = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    headers = []
    for accent_id, _ in panels:
        en, zh, hexv = ACCENT_NAMES[accent_id]
        title = f"PROXIMA / {en.upper()}"
        meta = f"{zh}  {hexv}   ·   accent preview"
        title_w = measure.textbbox((0, 0), title, font=title_font)[2]
        meta_w = measure.textbbox((0, 0), meta, font=meta_font)[2]
        headers.append((title, meta, max(title_w, 210 * scale + meta_w)))
    header_w = pad + max(item[2] for item in headers) + pad
    sheet_w = max(pad * 2 + max_w, header_w)
    sheet_h = pad * 2 + len(panels) * (label_h + gap) + sum(im.height for _, im in panels) + gap * (len(panels) - 1)
    sheet = Image.new("RGBA", (sheet_w, sheet_h), hex_rgba(bg))
    draw = ImageDraw.Draw(sheet)

    # Subtle topographic guide lines on the sheet, purely decorative.
    for i in range(0, sheet_w, 88 * scale):
        draw.line([(i, 0), (i, sheet_h)], fill=hex_rgba("#172027"), width=scale)
    for j in range(0, sheet_h, 88 * scale):
        draw.line([(0, j), (sheet_w, j)], fill=hex_rgba("#172027"), width=scale)

    y = pad
    for (accent_id, panel), (title, meta, _) in zip(panels, headers):
        draw.text((pad, y), title, font=title_font, fill=(209, 220, 213, 255))
        draw.text((pad + 210 * scale, y + 2 * scale), meta, font=meta_font, fill=(132, 155, 145, 255))
        y += label_h
        sheet.alpha_composite(panel, (pad, y))
        y += panel.height + gap

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.convert("RGB").save(out_path, optimize=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "docs" / "preview.png"))
    parser.add_argument("--scale", type=int, default=2, choices=(1, 2))
    args = parser.parse_args()

    candidates = [
        ("1.", "你好", "nǐ hǎo"),
        ("2.", "拟好", ""),
        ("3.", "泥壕", ""),
        ("4.", "你耗", ""),
        ("5.", "尼豪", ""),
    ]
    panels = []
    for accent_id in ("sage", "glacier", "lavender", "amber", "rose"):
        panels.append(
            (
                accent_id,
                render_panel(
                    accent_id,
                    pinyin="ni hao",
                    candidates=candidates,
                    show_page=True,
                    scale=args.scale,
                ),
            )
        )
    make_sheet(panels, Path(args.out), scale=args.scale)
    print(f"预览已写入 {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
