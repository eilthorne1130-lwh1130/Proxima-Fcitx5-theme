"""Generate Proxima's PNG assets and theme.conf variants from palette.json.

This is the only module that needs Pillow. Runtime code and the normal
installer consume the already validated files in ``dist/proxima-isoline``.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageDraw

from .bundle import (
    GENERATOR,
    MANIFEST_NAME,
    MANIFEST_SCHEMA,
    expected_config_names,
    expected_image_names,
    png_size,
    sha256_file,
    validate_bundle,
)
from .palette import Accent, Palette, format_hex, load_palette, parse_hex

SUPERSAMPLE = 8
ImageSize = tuple[int, int]


def _rgba(value: str, alpha: int = 255) -> tuple[int, int, int, int]:
    r, g, b = parse_hex(value)
    return r, g, b, alpha


def _mix(a: str, b: str, t: float) -> str:
    ra, ga, ba = parse_hex(a)
    rb, gb, bb = parse_hex(b)
    return format_hex(
        (
            round(ra + (rb - ra) * t),
            round(ga + (gb - ga) * t),
            round(ba + (bb - ba) * t),
        )
    )


def _render(
    logical: ImageSize,
    scale: int,
    painter: Callable[[Image.Image, float], Image.Image | None],
) -> Image.Image:
    """Render at SUPERSAMPLE x target scale and downsample with Lanczos."""
    width, height = logical
    factor = float(SUPERSAMPLE * scale)
    canvas = Image.new("RGBA", (width * SUPERSAMPLE * scale, height * SUPERSAMPLE * scale), (0, 0, 0, 0))
    result = painter(canvas, factor)
    if result is not None:
        canvas = result
    if canvas.size != (width * scale, height * scale):
        canvas = canvas.resize((width * scale, height * scale), Image.Resampling.LANCZOS)
    return canvas


def _rounded_rect(
    draw: ImageDraw.ImageDraw,
    box: tuple[float, float, float, float],
    radius: float,
    factor: float,
    **kwargs: Any,
) -> None:
    x0, y0, x1, y1 = box
    draw.rounded_rectangle(
        (
            int(round(x0 * factor)),
            int(round(y0 * factor)),
            int(round(x1 * factor)) - 1,
            int(round(y1 * factor)) - 1,
        ),
        radius=max(1, int(round(radius * factor))),
        **kwargs,
    )


def _overlay(
    base: Image.Image,
    factor: float,
    painter: Callable[[ImageDraw.ImageDraw, float], None],
) -> Image.Image:
    """Draw translucent details on a layer and alpha-composite over ``base``.

    Pillow's ImageDraw replaces RGBA pixels instead of blending them, so drawing
    a translucent colour directly onto an opaque surface would punch a
    semi-transparent hole through the panel (and reveal the desktop behind it).
    """
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    painter(ImageDraw.Draw(layer), factor)
    return Image.alpha_composite(base, layer)


def _draw_panel(canvas: Image.Image, factor: float, palette: Palette) -> Image.Image:
    geom = palette.geometry
    colors = palette.colors
    width, height = geom["panel_canvas"]
    radius = float(geom["panel_radius"])
    draw = ImageDraw.Draw(canvas)

    # True rounded silhouette: pixels outside the 8px corner arcs stay
    # transparent so the compositor clips the popup to a rounded rectangle.
    _rounded_rect(
        draw,
        (0, 0, width, height),
        radius,
        factor,
        fill=_rgba(colors["panel"]),
        outline=_rgba(colors["border"]),
        width=max(1, int(round(geom["panel_border_width"] * factor))),
    )

    # A whisper of an inner bevel, still outside the text area. It must be
    # alpha-composited as a separate layer so the panel stays fully opaque.
    canvas = _overlay(
        canvas,
        factor,
        lambda layer, f: _rounded_rect(
            layer,
            (1.4, 1.4, width - 1.4, height - 1.4),
            radius - 1.4,
            f,
            outline=_rgba(colors["panel_rim"], 115),
            width=max(1, int(round(0.7 * f))),
        ),
    )

    # The panel stays clean: no corner decoration, ticks or overlay. This
    # keeps every 9-slice corner tile identical to the others and prevents
    # artwork from entering the text area.
    return canvas


def _draw_highlight(
    canvas: Image.Image, factor: float, palette: Palette, accent: Accent
) -> Image.Image:
    geom = palette.geometry
    colors = palette.colors
    width, height = geom["highlight_canvas"]
    radius = float(geom["highlight_radius"])
    draw = ImageDraw.Draw(canvas)
    dark_rim = _mix(accent.hex, colors["deep"], 0.32)
    light_rim = _mix(accent.hex, colors["highlight_rim_light"], 0.5)
    _rounded_rect(
        draw,
        (0, 0, width, height),
        radius,
        factor,
        fill=_rgba(accent.hex),
        outline=_rgba(dark_rim),
        width=max(1, int(round(1.0 * factor))),
    )
    # Blend the light rim over the opaque accent fill instead of drawing a
    # translucent colour directly (which would make the highlight edge show
    # the application behind the input panel through it).
    return _overlay(
        canvas,
        factor,
        lambda layer, f: _rounded_rect(
            layer,
            (1.2, 1.2, width - 1.2, height - 1.2),
            radius - 1.2,
            f,
            outline=_rgba(light_rim, 105),
            width=max(1, int(round(0.6 * f))),
        ),
    )


def _draw_capped_polyline(
    draw: ImageDraw.ImageDraw,
    points: list[tuple[float, float]],
    factor: float,
    color: tuple[int, int, int, int],
    width: float,
) -> None:
    px_points = [(int(round(x * factor)), int(round(y * factor))) for x, y in points]
    line_width = max(1, int(round(width * factor)))
    draw.line(px_points, fill=color, width=line_width, joint="curve")
    radius = line_width / 2.0
    for x, y in px_points:
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)


def _draw_page_button(
    canvas: Image.Image, factor: float, palette: Palette, accent: Accent, direction: str
) -> Image.Image:
    width, height = palette.geometry["page_button_canvas"]
    draw = ImageDraw.Draw(canvas)
    stroke = _rgba(accent.hex, 235)
    cy = height / 2.0
    if direction == "prev":
        points = [(9.4, cy - 4.4), (5.0, cy), (9.4, cy + 4.4)]
    else:
        points = [(4.6, cy - 4.4), (9.0, cy), (4.6, cy + 4.4)]
    _draw_capped_polyline(draw, points, factor, stroke, 1.55)
    return canvas


def _draw_menu_check(
    canvas: Image.Image, factor: float, palette: Palette, accent: Accent
) -> Image.Image:
    colors = palette.colors
    width, height = palette.geometry["menu_icon_canvas"]
    draw = ImageDraw.Draw(canvas)
    dark_rim = _mix(accent.hex, colors["deep"], 0.32)
    _rounded_rect(
        draw,
        (0.9, 0.9, width - 0.9, height - 0.9),
        2.0,
        factor,
        fill=_rgba(accent.hex),
        outline=_rgba(dark_rim),
        width=max(1, int(round(1.0 * factor))),
    )
    _draw_capped_polyline(
        draw,
        [(3.1, 6.15), (5.15, 8.1), (8.9, 3.85)],
        factor,
        _rgba(colors["selected_text"]),
        1.65,
    )
    return canvas


def _draw_menu_arrow(
    canvas: Image.Image, factor: float, palette: Palette
) -> Image.Image:
    width, height = palette.geometry["menu_arrow_canvas"]
    draw = ImageDraw.Draw(canvas)
    _draw_capped_polyline(
        draw,
        [(2.6, 3.4), (6.0, 6.0), (2.6, 8.6)],
        factor,
        _rgba(palette.colors["aux_text"], 230),
        1.45,
    )
    return canvas


def _accent_from_palette(palette: Palette, accent_id: str) -> Accent:
    return next(a for a in palette.accents if a.id == accent_id)


def _config_text(palette: Palette, accent: Accent) -> str:
    geom = palette.geometry
    colors = palette.colors
    theme = palette.theme
    cm_h = geom["content_margin_h"]
    cm_v = geom["content_margin_v"]
    tmh = geom["text_margin_h"]
    tmv = geom["text_margin_v"]
    hm = geom["highlight_margin"]
    hcm = geom["highlight_click_margin"]
    panel_slice = geom["panel_slice"]
    highlight_slice = geom["highlight_slice"]
    mcm = geom["menu_content_margin"]
    mth = geom["menu_text_margin_h"]
    mtv = geom["menu_text_margin_v"]

    def margin(name: str, left: int, right: int, top: int, bottom: int) -> str:
        return (
            f"[{name}]\n"
            f"Left={left}\nRight={right}\nTop={top}\nBottom={bottom}\n"
        )

    return f"""# Generated by Proxima-Fcitx5-theme. Do not hand-edit the installed copy;
# change palette.json and rebuild instead.
# isoline-theme accent: {accent.id}

[Metadata]
Name={theme['name']}
Name[zh_CN]={theme['name_zh']}
Version={theme['version']}
Author={theme['author']}
Description={theme['description']}
Description[zh_CN]={theme['description_zh']}

[InputPanel]
NormalColor={colors['candidate_text']}
HighlightColor={colors['preedit_text']}
HighlightBackgroundColor=#00000000
HighlightCandidateColor={colors['selected_text']}
CandidateLabelColor={colors['label_text']}
HighlightCandidateLabelColor={colors['selected_label_text']}
CandidateCommentColor={colors['aux_text']}
HighlightCandidateCommentColor={colors['selected_aux_text']}
LabelTextSizeFactor={geom['label_text_size_factor']}
CommentTextSizeFactor={geom['comment_text_size_factor']}
PageButtonAlignment=Last Candidate

{margin('InputPanel/TextMargin', tmh, tmh, tmv, tmv)}
{margin('InputPanel/ContentMargin', cm_h, cm_h, cm_v, cm_v)}
[InputPanel/Background]
Image=panel.png
Color={colors['panel']}
BorderColor={colors['border']}
BorderWidth={geom['panel_border_width']}

{margin('InputPanel/Background/Margin', panel_slice, panel_slice, panel_slice, panel_slice)}
[InputPanel/Highlight]
Image=highlight-{accent.id}.png
Color={accent.hex}
BorderColor={accent.hex}
BorderWidth=0

{margin('InputPanel/Highlight/Margin', highlight_slice, highlight_slice, highlight_slice, highlight_slice)}
{margin('InputPanel/Highlight/HighlightClickMargin', hcm, hcm, hcm, hcm)}
[InputPanel/PrevPage]
Image=prev-{accent.id}.png

{margin('InputPanel/PrevPage/ClickMargin', 2, 2, 3, 3)}
[InputPanel/NextPage]
Image=next-{accent.id}.png

{margin('InputPanel/NextPage/ClickMargin', 2, 2, 3, 3)}
[Menu]
NormalColor={colors['candidate_text']}
HighlightCandidateColor={colors['selected_text']}
Spacing=2

[Menu/Background]
Image=panel.png
Color={colors['panel']}
BorderColor={colors['border']}
BorderWidth={geom['panel_border_width']}

{margin('Menu/Background/Margin', panel_slice, panel_slice, panel_slice, panel_slice)}
{margin('Menu/ContentMargin', mcm, mcm, mcm, mcm)}
{margin('Menu/TextMargin', mth, mth, mtv, mtv)}
[Menu/Highlight]
Image=highlight-{accent.id}.png
Color={accent.hex}
BorderColor={accent.hex}
BorderWidth=0

{margin('Menu/Highlight/Margin', highlight_slice, highlight_slice, highlight_slice, highlight_slice)}
[Menu/Separator]
Color={colors['border']}

{margin('Menu/Separator/Margin', 8, 8, 3, 3)}
[Menu/CheckBox]
Image=menu-check.png

[Menu/SubMenu]
Image=menu-arrow.png
"""


def _save_png(image: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG", optimize=True)


def _make_core_opaque(image: Image.Image, radius_px: int) -> Image.Image:
    """Clamp alpha to 255 everywhere outside the four rounded corner tiles.

    Supersampling with Lanczos can leave alpha 254 at the tangent pixels where
    a corner arc meets a straight edge. The panel interior and all straight
    edges (including the 1px border) must be completely opaque; only the outer
    corner curve may blend with transparency.
    """
    width, height = image.size
    pixels = image.load()
    for y in range(height):
        in_corner_y = y < radius_px or y >= height - radius_px
        for x in range(width):
            if in_corner_y and (x < radius_px or x >= width - radius_px):
                continue
            r, g, b, a = pixels[x, y]
            if a != 255:
                pixels[x, y] = (r, g, b, 255)
    return image


def _check_core_opaque(path: Path, radius_px: int) -> None:
    """Validate that only the outer rounded-corner tiles contain transparency."""
    with Image.open(path) as img:
        rgba = img.convert("RGBA")
        width, height = rgba.size
        pixels = rgba.load()
        for y in range(height):
            in_corner_y = y < radius_px or y >= height - radius_px
            for x in range(width):
                if in_corner_y and (x < radius_px or x >= width - radius_px):
                    continue
                if pixels[x, y][3] != 255:
                    raise ValueError(
                        f"{path.name}: pixel ({x}, {y}) is not opaque "
                        f"(alpha={pixels[x, y][3]})"
                    )


def _check_alpha_geometry(
    path: Path,
    radius: int,
    logical_size: tuple[int, int],
    *,
    corners_transparent: bool = True,
) -> None:
    """Check geometry: rounded corners, opaque centre, flat stretch area."""
    with Image.open(path) as img:
        img = img.convert("RGBA")
        width, height = img.size
        if (width, height) != logical_size:
            raise ValueError(f"{path.name}: logical size mismatch {img.size}")
        corners = (
            (0, 0),
            (width - 1, 0),
            (0, height - 1),
            (width - 1, height - 1),
        )
        if corners_transparent:
            # Lanczos downsampling of a tight radius can leave a few alpha
            # levels at the extreme corner pixel; it must still be essentially
            # transparent.
            if (
                img.getpixel((0, 0))[3] > 20
                or img.getpixel((width - 1, height - 1))[3] > 20
                or img.getpixel((1, 0))[3] > 40
                or img.getpixel((0, 1))[3] > 40
            ):
                raise ValueError(f"{path.name}: corners are not transparent")
        else:
            for point in corners:
                if img.getpixel(point)[3] != 255:
                    raise ValueError(
                        f"{path.name}: corner {point} is not opaque "
                        f"({img.getpixel(point)})"
                    )
        if img.getpixel((width // 2, height // 2))[3] != 255:
            raise ValueError(f"{path.name}: centre is not opaque")
        # One point comfortably inside the arc must be opaque.
        inside = max(2, int(round(radius * 0.62)))
        if img.getpixel((inside, inside))[3] < 220:
            raise ValueError(f"{path.name}: rounded corner is too aggressive")
        # The stretchable centre must be a flat colour (otherwise 9-slice
        # stretching produces visible gradients or banding).
        c0 = img.getpixel((width // 2, height // 2))
        for x, y in ((width // 2 - 1, height // 2), (width // 2 + 1, height // 2), (width // 2, height // 2 - 1)):
            if img.getpixel((x, y)) != c0:
                raise ValueError(f"{path.name}: centre is not uniform")


def _check_border(path: Path, border_hex: str) -> None:
    r, g, b = parse_hex(border_hex)
    with Image.open(path) as img:
        img = img.convert("RGBA")
        width, height = img.size
        # Middle of the top edge should be dominated by the 1px border colour.
        top = img.getpixel((width // 2, 0))
        if abs(top[0] - r) + abs(top[1] - g) + abs(top[2] - b) > 30 or top[3] != 255:
            raise ValueError(f"{path.name}: top border colour check failed ({top})")


def _check_contrast_images(palette: Palette, bundle_dir: Path) -> None:
    """No Pillow-free runtime checks need pixels; this guards generated art."""
    for accent in palette.accents:
        path = bundle_dir / f"highlight-{accent.id}.png"
        with Image.open(path) as img:
            img = img.convert("RGBA")
            cx, cy = img.size[0] // 2, img.size[1] // 2
            pixel = img.getpixel((cx, cy))
            expected = parse_hex(accent.hex)
            if pixel[:3] != expected or pixel[3] != 255:
                raise ValueError(f"{path.name}: centre is not the accent colour")


def build_bundle(palette_path: str | Path, out_dir: str | Path) -> dict[str, Any]:
    """Build all PNGs/configs into ``out_dir`` atomically and validate them."""
    palette_path = Path(palette_path)
    palette = load_palette(palette_path)
    out_dir = Path(out_dir)
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    temp_dir = Path(tempfile.mkdtemp(prefix=".build-", dir=str(out_dir.parent)))
    try:
        geom = palette.geometry
        panel_canvas = tuple(geom["panel_canvas"])
        highlight_canvas = tuple(geom["highlight_canvas"])
        page_canvas = tuple(geom["page_button_canvas"])
        check_canvas = tuple(geom["menu_icon_canvas"])
        arrow_canvas = tuple(geom["menu_arrow_canvas"])

        images: dict[str, Image.Image] = {}
        for scale, suffix in ((1, ""), (2, "@2x")):
            images[f"panel{suffix}.png"] = _make_core_opaque(
                _render(panel_canvas, scale, lambda c, f: _draw_panel(c, f, palette)),
                geom["panel_radius"] * scale,
            )
            images[f"menu-check{suffix}.png"] = _render(
                check_canvas,
                scale,
                lambda c, f: _draw_menu_check(c, f, palette, palette.accents[0]),
            )
            images[f"menu-arrow{suffix}.png"] = _render(
                arrow_canvas, scale, lambda c, f: _draw_menu_arrow(c, f, palette)
            )
            for accent in palette.accents:
                images[f"highlight-{accent.id}{suffix}.png"] = _make_core_opaque(
                    _render(
                        highlight_canvas,
                        scale,
                        lambda c, f, a=accent: _draw_highlight(c, f, palette, a),
                    ),
                    geom["highlight_radius"] * scale,
                )
                images[f"prev-{accent.id}{suffix}.png"] = _render(
                    page_canvas,
                    scale,
                    lambda c, f, a=accent: _draw_page_button(c, f, palette, a, "prev"),
                )
                images[f"next-{accent.id}{suffix}.png"] = _render(
                    page_canvas,
                    scale,
                    lambda c, f, a=accent: _draw_page_button(c, f, palette, a, "next"),
                )

        for name, image in images.items():
            _save_png(image, temp_dir / name)

        # Validate geometry on both scales and opacity on both scales.
        for suffix, scale in (("", 1), ("@2x", 2)):
            _check_alpha_geometry(
                temp_dir / f"panel{suffix}.png",
                geom["panel_radius"] * scale,
                (panel_canvas[0] * scale, panel_canvas[1] * scale),
            )
            _check_core_opaque(
                temp_dir / f"panel{suffix}.png",
                geom["panel_radius"] * scale,
            )
            for accent in palette.accents:
                _check_core_opaque(
                    temp_dir / f"highlight-{accent.id}{suffix}.png",
                    geom["highlight_radius"] * scale,
                )
                _check_alpha_geometry(
                    temp_dir / f"highlight-{accent.id}{suffix}.png",
                    geom["highlight_radius"] * scale,
                    (highlight_canvas[0] * scale, highlight_canvas[1] * scale),
                )
        _check_border(temp_dir / "panel.png", palette.colors["border"])
        _check_contrast_images(palette, temp_dir)

        variants_dir = temp_dir / "variants"
        variants_dir.mkdir(parents=True, exist_ok=True)
        first_order_accent = _accent_from_palette(palette, palette.order[0])
        default_conf = _config_text(palette, first_order_accent)
        (temp_dir / "theme.conf").write_text(default_conf, encoding="utf-8")
        for accent in palette.accents:
            (variants_dir / f"theme-{accent.id}.conf").write_text(
                _config_text(palette, accent), encoding="utf-8"
            )

        # Build the manifest, including hashes and dimensions.
        files: dict[str, dict[str, Any]] = {}
        for name in sorted(images):
            path = temp_dir / name
            width, height = png_size(path)
            scale = 2 if name.endswith("@2x.png") else 1
            files[name] = {
                "kind": "image",
                "sha256": sha256_file(path),
                "width": width,
                "height": height,
                "logical_width": width // scale,
                "logical_height": height // scale,
                "scale": scale,
            }
        for name in sorted(expected_config_names(palette)):
            path = temp_dir / name
            files[name] = {"kind": "config", "sha256": sha256_file(path)}

        manifest = {
            "schema": MANIFEST_SCHEMA,
            "generator": GENERATOR,
            "theme_id": palette.theme["id"],
            "palette_sha256": hashlib.sha256(palette_path.read_bytes()).hexdigest(),
            "accents": [a.id for a in palette.accents],
            "order": list(palette.order),
            "interval_seconds": palette.interval_seconds,
            "files": files,
        }
        (temp_dir / MANIFEST_NAME).write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

        validate_bundle(temp_dir, palette_path)

        if out_dir.exists():
            shutil.rmtree(out_dir)
        temp_dir.rename(out_dir)
        temp_dir = None
    finally:
        if temp_dir is not None and temp_dir.exists():
            shutil.rmtree(temp_dir, ignore_errors=True)
    return manifest


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="生成 Proxima-Fcitx5-theme 素材")
    parser.add_argument("--palette", default=str(Path(__file__).resolve().parents[2] / "palette.json"))
    parser.add_argument("--out", default=str(Path(__file__).resolve().parents[2] / "dist" / "proxima-isoline"))
    args = parser.parse_args(argv)
    manifest = build_bundle(args.palette, args.out)
    print(f"已生成 {len(manifest['files'])} 个文件 → {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
