#!/usr/bin/env python3
"""make_preview.py -- draw the 36 new strings from the PACK'S OWN glyph bitmaps.

This is not a font mock-up: every CJK pixel below comes from out/NOVALANG_NAVV19_ZH.BIN's glyph
packs (the same 4-bit RLE the firmware's gfx.c decodes), and every ASCII pixel comes from the same
Barlow face/size that generated the built-in fonts.  Rows are grouped by the font the renderer
draws them in.  It exists to make "no garbled / blank Chinese" inspectable without a camera.

usage: python3 port/gx9/i18n-navy/make_preview.py
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "cjk"))
sys.dont_write_bytecode = True

import fontlib             # noqa: E402
import verify_glyphs as VG  # noqa: E402

PACK = ROOT / "out" / "NOVALANG_NAVV19_ZH.BIN"
OUT = ROOT / "out" / "i18n-navy" / "preview-zh.png"
W = 1040
BG = (16, 16, 19)
DIM = (150, 150, 160)
TEXT = (242, 242, 245)
ACC = (255, 196, 0)
HEAD = (110, 110, 120)

FONTS = ["F_XS", "F_SM", "F_MD", "F_MDB", "F_LG", "F_ROW", "F_XL", "F_S9L"]
META = {"F_XS": ("Barlow-SemiBold.ttf", 13, 17), "F_SM": ("Barlow-Medium.ttf", 16, 22),
        "F_MD": ("Barlow-Medium.ttf", 20, 26), "F_LG": ("Barlow-SemiBold.ttf", 27, 36),
        "F_ROW": ("Barlow-Medium.ttf", 24, 32)}


def load_rows():
    """(font, english, chinese) for the new entries, grouped by the first draw font."""
    rows, fonts, key = [], None, None
    for raw in (HERE / "lang_zh_navy.txt").read_text(encoding="utf-8").splitlines():
        line = raw.rstrip("\n")
        if not line.strip():
            key = None
            continue
        if line.startswith("#"):
            continue
        if line.startswith("@"):
            k, _, v = line[1:].partition(" ")
            if k == "font":
                fonts = v.split() or []
            continue
        if line.startswith("= ") or line.startswith("=? "):
            if key is not None:
                rows.append((fonts[0] if fonts else "F_SM", key, line.split(" ", 1)[1]))
            key = None
            continue
        key = line
    return rows


def parse_pack():
    d, dirs = VG.parse(str(PACK))
    zh = [x for x in dirs if x["code"] == "zh"][0]
    return VG.parse_block(d, zh["off"], zh["size"])


def glyph_bytes(blk, font, ch):
    i = FONTS.index(font)
    pk = blk["packs"][i]
    cp = ord(ch)
    try:
        j = pk["cps"].index(cp)
    except ValueError:
        return None
    g = pk["glyphs"][j]
    if not g["w"] or not g["h"]:
        return None
    cov = VG.decode(pk["data"], g["off"], g["w"], g["h"])
    return cov, g["bx"], g["by"], g["w"], g["h"], g["adv16"]


def draw(img, x, ytop, s, font, colour, blk):
    px = img.load()
    pen = x * 16
    for ch in s:
        if ord(ch) < 0x100:
            file, size, _h = META[font]
            cov, bx, by, w, h, adv = fontlib.barlow_glyph(file, size, ch)
        else:
            g = glyph_bytes(blk, font, ch)
            if not g:
                cov, bx, by, w, h, adv = [], 0, 0, 0, 0, META[font][1] * 16
            else:
                cov, bx, by, w, h, adv = g
        gx = (pen + 8) // 16 + bx
        for row in range(h):
            yy = ytop + by + row
            if yy < 0 or yy >= img.height:
                continue
            for col in range(w):
                v = cov[row * w + col]
                if not v:
                    continue
                xx = gx + col
                if xx < 0 or xx >= img.width:
                    continue
                a = v / 15.0
                r, g, b = px[xx, yy]
                px[xx, yy] = (int(r + (colour[0] - r) * a), int(g + (colour[1] - g) * a),
                              int(b + (colour[2] - b) * a))
        pen += adv
    return (pen - x * 16 + 8) // 16


def main() -> int:
    blk = parse_pack()
    rows = load_rows()
    line_h = 46
    img = Image.new("RGB", (W, 50 + line_h * len(rows) + 20), BG)
    px = img.load()
    y = 18
    # a plain heading in the same Barlow face (ASCII only)
    draw(img, 16, 18, "NAVV19 ZH PACK - 36 NEW STRINGS (FROM THE PACK)", "F_SM", ACC, blk)
    y += 30
    for font, en, zh in rows:
        if font not in META:
            font = "F_SM"
        draw(img, 16, y, en, font, DIM, blk)
        draw(img, 520, y, zh, font, TEXT, blk)
        y += line_h
    img.save(OUT)
    print("%s: %d rows, %dx%d" % (OUT, len(rows), img.width, img.height))
    return 0


if __name__ == "__main__":
    sys.exit(main())
