from __future__ import annotations

import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageChops, ImageOps

from helpers import ROOT, palette
from isoline_theme.bundle import (
    BundleError,
    accent_marker,
    expected_config_names,
    expected_image_names,
    parse_theme_conf,
    read_active_accent,
    validate_bundle,
    validate_theme_conf_text,
)
from isoline_theme.palette import (
    PaletteError,
    contrast_ratio,
    load_palette,
    parse_hex,
)
from isoline_theme.paths import THEME_ID

BUNDLE = ROOT / "dist" / THEME_ID
PALETTE_PATH = ROOT / "palette.json"


def compose_tiles(
    source: Image.Image,
    target_w: int,
    target_h: int,
    margin_l: int,
    margin_t: int,
    margin_r: int,
    margin_b: int,
) -> Image.Image:
    src = source.convert("RGBA")
    sw, sh = src.size
    out = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    xs = [0, margin_l, sw - margin_r, sw]
    ys = [0, margin_t, sh - margin_b, sh]
    xd = [0, margin_l, target_w - margin_r, target_w]
    yd = [0, margin_t, target_h - margin_b, target_h]
    for row in range(3):
        for col in range(3):
            sx0, sx1 = xs[col], xs[col + 1]
            sy0, sy1 = ys[row], ys[row + 1]
            dx0, dx1 = xd[col], xd[col + 1]
            dy0, dy1 = yd[row], yd[row + 1]
            if dx1 <= dx0 or dy1 <= dy0:
                continue
            tile = src.crop((sx0, sy0, sx1, sy1))
            if tile.size != (dx1 - dx0, dy1 - dy0):
                tile = tile.resize((dx1 - dx0, dy1 - dy0), Image.Resampling.LANCZOS)
            out.alpha_composite(tile, (dx0, dy0))
    return out


class PaletteTests(unittest.TestCase):
    def test_required_palette_values_and_order(self) -> None:
        p = palette()
        self.assertEqual(p.theme["id"], "proxima-isoline")
        self.assertEqual(p.interval_seconds, 60)
        self.assertEqual(p.order, ("sage", "glacier", "lavender", "amber", "rose"))
        self.assertEqual(
            [a.hex for a in p.order_accents()],
            ["#8ABFA3", "#83B8D5", "#C5A1D9", "#D9AA79", "#D58F99"],
        )
        self.assertEqual(p.colors["panel"], "#202A30")
        self.assertEqual(p.colors["deep"], "#151D23")
        self.assertEqual(p.colors["border"], "#354943")
        self.assertEqual(p.colors["candidate_text"], "#D1DCD5")
        self.assertEqual(p.colors["label_text"], "#82958C")
        self.assertEqual(p.colors["aux_text"], "#849B91")
        self.assertEqual(p.colors["preedit_text"], "#AFC2B8")
        self.assertEqual(
            (p.geometry["panel_radius"], p.geometry["highlight_radius"], p.geometry["small_radius"]),
            (8, 5, 2),
        )
        self.assertEqual(
            (p.geometry["content_margin_h"], p.geometry["content_margin_v"]),
            (6, 3),
        )
        self.assertEqual(
            (p.geometry["text_margin_h"], p.geometry["text_margin_v"]),
            (4, 3),
        )
        self.assertEqual(
            (p.geometry["highlight_margin"], p.geometry["highlight_slice"]),
            (5, 5),
        )

    def test_contrast_validation_and_lookups(self) -> None:
        p = palette()
        for item in p.contrast_report():
            self.assertGreaterEqual(item["ratio"], item["minimum"], item)
        # aliases: id, English, Chinese, hex
        self.assertEqual(p.resolve_accent("Sage").id, "sage")
        self.assertEqual(p.resolve_accent("冰蓝").id, "glacier")
        self.assertEqual(p.resolve_accent("#C5A1D9").id, "lavender")
        with self.assertRaises(PaletteError):
            p.resolve_accent("blue")
        self.assertEqual(p.next_id("rose"), "sage")
        self.assertEqual(contrast_ratio("#D1DCD5", "#202A30") > 10, True)

    def test_invalid_palette_is_rejected(self) -> None:
        raw = json.loads(PALETTE_PATH.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            bad = dict(raw)
            bad["rotation"] = dict(raw["rotation"], order=["sage", "rose"])
            path = Path(tmp) / "palette.json"
            path.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(PaletteError):
                load_palette(path)
            bad = json.loads(json.dumps(raw))
            bad["geometry"]["highlight_margin"] = raw["geometry"]["highlight_slice"] + 1
            path.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(PaletteError):
                load_palette(path)
            bad = json.loads(json.dumps(raw))
            bad["colors"]["candidate_text"] = "#303030"
            path.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(PaletteError):
                load_palette(path)


class BundleTests(unittest.TestCase):
    def test_bundle_validates(self) -> None:
        p = palette()
        manifest = validate_bundle(BUNDLE, PALETTE_PATH)
        self.assertEqual(manifest["interval_seconds"], 60)
        self.assertEqual(set(manifest["files"]), set(expected_image_names(p)) | set(expected_config_names(p)))
        self.assertEqual(len(manifest["files"]), 42)
        for accent in p.accents:
            conf = (BUNDLE / "variants" / f"theme-{accent.id}.conf").read_text(encoding="utf-8")
            self.assertEqual(accent_marker(conf), accent.id)
            root, sections = parse_theme_conf(conf)
            # GKeyFile (used by fcitx5-gtk's client-side panel) rejects root keys.
            self.assertEqual(root, {})
            self.assertNotIn("SupportedScale", root)
            self.assertNotIn("AccentColorField", sections)
            self.assertNotIn("Overlay", sections["InputPanel/Background"])
            self.assertEqual(sections["InputPanel/Highlight"]["Image"], f"highlight-{accent.id}.png")
            self.assertEqual(sections["InputPanel/Highlight"]["Color"], accent.hex)
            self.assertEqual(sections["InputPanel/ContentMargin"]["Left"], "6")
            self.assertEqual(sections["InputPanel/ContentMargin"]["Right"], "6")
            self.assertEqual(sections["InputPanel/ContentMargin"]["Top"], "3")
            self.assertEqual(sections["InputPanel/ContentMargin"]["Bottom"], "3")
            self.assertEqual(sections["InputPanel/TextMargin"]["Left"], "4")
            self.assertEqual(sections["InputPanel/TextMargin"]["Right"], "4")
            self.assertEqual(sections["InputPanel/TextMargin"]["Top"], "3")
            self.assertEqual(sections["InputPanel/TextMargin"]["Bottom"], "3")
            for side in ("Left", "Right", "Top", "Bottom"):
                self.assertEqual(
                    sections["InputPanel/Highlight/Margin"][side],
                    str(p.geometry["highlight_slice"]),
                )
            self.assertEqual(sections["InputPanel/Highlight/HighlightClickMargin"]["Left"], str(p.geometry["highlight_click_margin"]))
            self.assertEqual(sections["InputPanel/Background/Margin"]["Left"], str(p.geometry["panel_slice"]))
            self.assertEqual(sections["InputPanel"]["CandidateLabelColor"], "#82958C")
            self.assertEqual(sections["InputPanel"]["NormalColor"], "#D1DCD5")
            self.assertEqual(sections["InputPanel"]["HighlightColor"], "#AFC2B8")

    def test_each_variant_switches_only_accent_references(self) -> None:
        p = palette()
        texts = {}
        for a in p.accents:
            texts[a.id] = (BUNDLE / "variants" / f"theme-{a.id}.conf").read_text(encoding="utf-8")
        for a in p.accents:
            for b in p.accents:
                if a.id == b.id:
                    continue
                ta = texts[a.id].replace(f"-{a.id}.png", "-ACCENT.png").replace(a.hex, "#ACCENT")
                tb = texts[b.id].replace(f"-{b.id}.png", "-ACCENT.png").replace(b.hex, "#ACCENT")
                ta = re.sub(r"# isoline-theme accent: \w+", "# ACCENT MARKER", ta)
                tb = re.sub(r"# isoline-theme accent: \w+", "# ACCENT MARKER", tb)
                self.assertEqual(ta, tb, f"variant diff beyond accent: {a.id} vs {b.id}")

    def test_tampering_is_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "bundle"
            shutil.copytree(BUNDLE, copy)
            target = copy / "panel.png"
            data = bytearray(target.read_bytes())
            data[-1] ^= 0xFF
            target.write_bytes(bytes(data))
            with self.assertRaises(BundleError):
                validate_bundle(copy, PALETTE_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "bundle"
            shutil.copytree(BUNDLE, copy)
            (copy / "prev-sage.png").unlink()
            with self.assertRaises(BundleError):
                validate_bundle(copy, PALETTE_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "bundle"
            shutil.copytree(BUNDLE, copy)
            raw = json.loads(PALETTE_PATH.read_text(encoding="utf-8"))
            raw["colors"]["panel"] = "#202A31"
            pal = Path(tmp) / "palette.json"
            pal.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaises(BundleError):
                validate_bundle(copy, pal)

    def test_config_validator_rejects_foreign_fields(self) -> None:
        p = palette()
        text = (BUNDLE / "variants" / "theme-sage.conf").read_text(encoding="utf-8")
        images = {name for name in expected_image_names(p) if not name.endswith("@2x.png")}
        validate_theme_conf_text(text, p, "sage", images)
        with self.assertRaises(BundleError):
            validate_theme_conf_text(text.replace("accent: sage", "accent: rose"), p, "sage", images)
        with self.assertRaises(BundleError):
            validate_theme_conf_text(text + "\n[AccentColorField]\n0=Input Panel Background\n", p, "sage", images)
        with self.assertRaises(BundleError):
            validate_theme_conf_text(text.replace("highlight-sage.png", "highlight-rose.png"), p, "sage", images)
        # fcitx5-gtk's GKeyFile parser rejects root-level keys before [section].
        with self.assertRaises(BundleError):
            validate_theme_conf_text(
                text.replace("[Metadata]\n", "SupportedScale=2\n\n[Metadata]\n", 1),
                p,
                "sage",
                images,
            )
        self.assertEqual(read_active_accent(BUNDLE / "theme.conf"), "sage")


class ImageGeometryTests(unittest.TestCase):
    def test_panel_and_highlight_geometry(self) -> None:
        panel = Image.open(BUNDLE / "panel.png").convert("RGBA")
        self.assertEqual(panel.size, (64, 64))
        # True rounded silhouette: pixels outside the 8px corner arcs are
        # transparent so there is no square backing layer under the border.
        for point in ((0, 0), (63, 0), (0, 63), (63, 63)):
            self.assertLessEqual(panel.getpixel(point)[3], 20, point)
        self.assertLessEqual(panel.getpixel((1, 0))[3], 40)
        self.assertLessEqual(panel.getpixel((0, 1))[3], 40)
        alpha_extrema = panel.getchannel("A").getextrema()
        self.assertLessEqual(alpha_extrema[0], 20)
        self.assertEqual(alpha_extrema[1], 255)
        self.assertEqual(panel.getpixel((6, 6))[3], 255)
        fill = parse_hex("#202A30")
        # Centre stretch region and the entire content zone must be flat.
        for y in range(13, 51):
            for x in range(15, 50):
                px = panel.getpixel((x, y))
                self.assertEqual(px[:3], fill, (x, y, px))
                self.assertEqual(px[3], 255)
        # Border colour on the top edge, fully opaque.
        r, g, b = parse_hex("#354943")
        top = panel.getpixel((32, 0))
        self.assertEqual(top[3], 255)
        self.assertLess(abs(top[0] - r) + abs(top[1] - g) + abs(top[2] - b), 30)

        highlight = Image.open(BUNDLE / "highlight-sage.png").convert("RGBA")
        self.assertEqual(highlight.size, (40, 40))
        self.assertLessEqual(highlight.getpixel((0, 0))[3], 20)
        self.assertLessEqual(highlight.getpixel((0, 1))[3], 40)
        self.assertEqual(highlight.getpixel((3, 3))[3], 255)
        self.assertEqual(highlight.getpixel((20, 20))[:3], parse_hex("#8ABFA3"))
        # @2x is exactly double and has the same logical design.
        with Image.open(BUNDLE / "panel@2x.png") as panel2:
            self.assertEqual(panel2.size, (128, 128))
            p2 = panel2.convert("RGBA")
            self.assertEqual(p2.getpixel((64, 64))[:3], fill)
            self.assertEqual(p2.getpixel((64, 64))[3], 255)
            for point in ((0, 0), (127, 0), (0, 127), (127, 127)):
                self.assertLessEqual(p2.getpixel(point)[3], 20, point)
            self.assertEqual(p2.getchannel("A").getextrema()[1], 255)
        with Image.open(BUNDLE / "highlight-amber@2x.png") as highlight2:
            self.assertEqual(highlight2.size, (80, 80))
            self.assertEqual(highlight2.convert("RGBA").getpixel((40, 40))[:3], parse_hex("#D9AA79"))

    def test_panel_corners_are_clean_and_symmetric(self) -> None:
        # Top-right and bottom-left used to carry contour arcs / ticks. The
        # panel art is now symmetric, so all four 9-slice corner tiles must be
        # exact mirrors of each other at both scales.
        slice_logical = palette().geometry["panel_slice"]
        for filename, scale in (("panel.png", 1), ("panel@2x.png", 2)):
            with Image.open(BUNDLE / filename) as raw:
                panel = raw.convert("RGBA")
            size = slice_logical * scale
            width, height = panel.size
            tiles = {
                "top-left": panel.crop((0, 0, size, size)),
                "top-right": panel.crop((width - size, 0, width, size)),
                "bottom-left": panel.crop((0, height - size, size, height)),
                "bottom-right": panel.crop((width - size, height - size, width, height)),
            }
            reference = tiles["top-left"]
            self.assertIsNone(
                ImageChops.difference(tiles["top-right"], ImageOps.mirror(reference)).getbbox(),
                f"{filename}: top-right corner has decoration or asymmetry",
            )
            self.assertIsNone(
                ImageChops.difference(tiles["bottom-left"], ImageOps.flip(reference)).getbbox(),
                f"{filename}: bottom-left corner has decoration or asymmetry",
            )
            self.assertIsNone(
                ImageChops.difference(
                    tiles["bottom-right"], ImageOps.flip(ImageOps.mirror(reference))
                ).getbbox(),
                f"{filename}: bottom-right corner is asymmetric",
            )
            # No bright tick marks or contour strokes may remain in any tile.
            # Border (#354943) and the subtle rim are the brightest art pixels.
            for label, tile in tiles.items():
                brightest = max(
                    max(pixel[:3]) for pixel in tile.get_flattened_data() if pixel[3] == 255
                )
                self.assertLessEqual(brightest, 90, f"{filename}: {label} still has decoration")

    def test_input_panel_and_highlight_interiors_are_fully_opaque(self) -> None:
        p = palette()
        # Both the panel and the selected-candidate highlight have true rounded
        # corners. Only the four radius-sized corner tiles may contain
        # transparent/antialiased pixels; the whole interior, border ring and
        # straight edges must stay fully opaque.
        targets = [("panel.png", p.geometry["panel_radius"])]
        for accent in p.accents:
            targets.append(
                (f"highlight-{accent.id}.png", p.geometry["highlight_radius"])
            )
        for name, logical_radius in targets:
            for suffix, scale in (("", 1), ("@2x", 2)):
                stem, ext = name.rsplit(".", 1)
                filename = f"{stem}{suffix}.{ext}"
                radius_px = logical_radius * scale
                with Image.open(BUNDLE / filename) as raw:
                    im = raw.convert("RGBA")
                width, height = im.size
                pixels = im.load()
                for y in range(height):
                    in_corner_y = y < radius_px or y >= height - radius_px
                    for x in range(width):
                        if in_corner_y and (x < radius_px or x >= width - radius_px):
                            continue
                        self.assertEqual(
                            pixels[x, y][3],
                            255,
                            f"{filename}: pixel ({x}, {y}) is not opaque; "
                            "only the outer rounded corner tiles may be transparent",
                        )
                for point in ((0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)):
                    self.assertLessEqual(
                        pixels[point[0], point[1]][3],
                        20,
                        f"{filename}: corner {point} should be transparent",
                    )
                self.assertEqual(im.getchannel("A").getextrema()[1], 255, filename)
        # The straight border ring must be opaque too (regression: translucent
        # rim drawing used to leave the border at alpha ~169).
        panel = Image.open(BUNDLE / "panel.png").convert("RGBA")
        for point in ((32, 1), (32, 2), (1, 32), (2, 32), (62, 32), (32, 62)):
            self.assertEqual(panel.getpixel(point)[3], 255, point)

    def test_nine_slice_keeps_corners_and_has_no_holes(self) -> None:
        p = palette()
        m = p.geometry["panel_slice"]
        source = Image.open(BUNDLE / "panel.png").convert("RGBA")
        for w, h in ((80, 52), (300, 120), (720, 360)):
            out = compose_tiles(source, w, h, m, m, m, m)
            # corners are pixel-identical copies, never stretched
            for sx, sy in ((0, 0), (64 - m, 0), (0, 64 - m), (64 - m, 64 - m)):
                dx, dy = (0 if sx == 0 else w - m), (0 if sy == 0 else h - m)
                a = source.crop((sx, sy, sx + m, sy + m))
                b = out.crop((dx, dy, dx + m, dy + m))
                self.assertIsNone(ImageChops.difference(a, b).getbbox(), (w, h, sx, sy))
            # interior (including tile seams) is fully opaque and flat
            for y in range(m + 1, h - m - 1, 7):
                for x in range(m + 1, w - m - 1, 11):
                    px = out.getpixel((x, y))
                    self.assertEqual(px[3], 255, (w, h, x, y))
                    self.assertEqual(px[:3], parse_hex(p.colors["panel"]), (w, h, x, y))
            # top border stays continuous and fully opaque across the stretched tile
            for x in range(m, w - m, 13):
                self.assertEqual(out.getpixel((x, 0))[3], 255)
            # true rounded corners: the outer corner pixels are transparent
            # (no opaque deep-coloured square backing underneath).
            for px, py in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
                self.assertLessEqual(out.getpixel((px, py))[3], 20, (w, h, px, py))
            out_alpha = out.getchannel("A").getextrema()
            self.assertLessEqual(out_alpha[0], 20)
            self.assertEqual(out_alpha[1], 255)

        # 2x panel behaves the same at physical scale.
        m2 = m * 2
        source2 = Image.open(BUNDLE / "panel@2x.png").convert("RGBA")
        out2 = compose_tiles(source2, 600, 240, m2, m2, m2, m2)
        for sx, sy in ((0, 0), (128 - m2, 0), (0, 128 - m2), (128 - m2, 128 - m2)):
            dx, dy = (0 if sx == 0 else 600 - m2), (0 if sy == 0 else 240 - m2)
            a = source2.crop((sx, sy, sx + m2, sy + m2))
            b = out2.crop((dx, dy, dx + m2, dy + m2))
            self.assertIsNone(ImageChops.difference(a, b).getbbox())
        self.assertEqual(out2.getpixel((300, 120))[3], 255)
        self.assertLessEqual(out2.getpixel((0, 0))[3], 20)
        out2_alpha = out2.getchannel("A").getextrema()
        self.assertLessEqual(out2_alpha[0], 20)
        self.assertEqual(out2_alpha[1], 255)

    def test_fractional_scale_synthesis_has_no_seams(self) -> None:
        # Approximate what Fcitx does at device scale 1.2: choose the @2x
        # image and paint 9-slice tiles into the rounded physical grid.
        source = Image.open(BUNDLE / "panel@2x.png").convert("RGBA")
        for logical_w, logical_h, scale in ((100, 56, 1.2), (180, 64, 1.5), (240, 80, 2.0)):
            tw, th = round(logical_w * scale), round(logical_h * scale)
            margin_logical = palette().geometry["panel_slice"]
            ml = round(margin_logical * scale)
            m2 = margin_logical * 2
            out = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
            xs_src = [0, m2, source.width - m2, source.width]
            ys_src = [0, m2, source.height - m2, source.height]
            xs_dst = [0, ml, tw - ml, tw]
            ys_dst = [0, ml, th - ml, th]
            for row in range(3):
                for col in range(3):
                    tile = source.crop((xs_src[col], ys_src[row], xs_src[col + 1], ys_src[row + 1]))
                    dw = xs_dst[col + 1] - xs_dst[col]
                    dh = ys_dst[row + 1] - ys_dst[row]
                    if dw <= 0 or dh <= 0:
                        continue
                    tile = tile.resize((dw, dh), Image.Resampling.LANCZOS)
                    out.alpha_composite(tile, (xs_dst[col], ys_dst[row]))
            for y in range(ml + 2, th - ml - 2, 5):
                for x in range(ml + 2, tw - ml - 2, 9):
                    self.assertEqual(out.getpixel((x, y))[3], 255, (logical_w, logical_h, scale, x, y))
            for x in range(ml, tw - ml, 7):
                self.assertEqual(out.getpixel((x, 1))[3], 255, (logical_w, logical_h, scale, x))
            self.assertLessEqual(out.getpixel((0, 0))[3], 20)
            out_alpha = out.getchannel("A").getextrema()
            self.assertLessEqual(out_alpha[0], 20)
            self.assertEqual(out_alpha[1], 255)

    def test_page_icons_and_menu_icons_are_transparent_pngs(self) -> None:
        for name in ("prev-sage.png", "next-sage.png", "menu-arrow.png"):
            im = Image.open(BUNDLE / name).convert("RGBA")
            self.assertEqual(im.getpixel((0, 0))[3], 0)
            alpha = im.getchannel("A")
            self.assertGreater(alpha.getextrema()[1], 200)
        with Image.open(BUNDLE / "menu-check.png") as raw_check:
            check = raw_check.convert("RGBA")
        colors = {px[:3] for px in check.get_flattened_data() if px[3] == 255}
        self.assertIn(parse_hex("#8ABFA3"), colors)


if __name__ == "__main__":
    unittest.main()
