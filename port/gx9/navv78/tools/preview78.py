#!/usr/bin/env python3
"""preview78.py -- the three final 1:1 previews the lead asked for: one variant per picture.

  preview/final-bg0.png   glyphs + 2 px outline, alpha=0 background   (the user's "就是个字")
  preview/final-bg1.png   solid plate                                  (the proven look)
  preview/final-bg2.png   dark plate at alpha 0x60                     (the safe middle)

Each picture is 864x480 (the panel, 1:1) with ONE element and the element's pixel rectangle
labelled (x,y,w,h).  The element is the current look name, at TOASTPOS=1: centre x=432,
top y=58, plate 97x16 (5x7 face at TOASTSCALE=2).

usage: python tools/preview78.py
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "preview"
PHOTO = ROOT.parents[2] / "out" / "filmui" / "gx9-liveview-portra800.jpg"

sys.path.insert(0, str(HERE))
_spec = importlib.util.spec_from_file_location("font78", HERE / "font78.py")
F76 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(F76)

WHITE = (245, 245, 245)
BLACK = (0, 0, 0)
Y = 58
CX = 432
FILL = {1: 0x000000FF, 0: 0x00000000, 2: 0x00000060}


def geom(font=5, scale=2):
    gw, rows = {5: (5, 7), 3: (3, 5)}[font]
    cell = (gw + 1) * scale
    return 8 * cell + 1, rows * scale + 2, cell, gw * scale, rows, gw


def plate(name, bg, font=5, scale=2):
    tw, th, cell, gwp, rows, gcols = geom(font, scale)
    art = F76.G5 if font == 5 else F76.G3
    grid = [[FILL[bg]] * tw for _ in range(th)]
    textw = (len(name) - 1) * cell + gwp
    x0 = 1 + ((tw - 2 - textw) >> 1)
    for i, ch in enumerate(name):
        shape = art[ch]
        for col in range(gcols):
            for bit in range(rows):
                if shape[bit][col] != "1":
                    continue
                for dy in range(scale):
                    for dx in range(scale):
                        grid[1 + bit * scale + dy][x0 + i * cell + col * scale + dx] = 0xFFFFFFFF
    if bg != 1:
        for r in range(th):
            for c in range(tw):
                if grid[r][c] == 0xFFFFFFFF:
                    continue
                near = False
                for d in range(1, scale + 1):
                    for dr in range(-d, d + 1):
                        for dc in range(-d, d + 1):
                            rr, cc = r + dr, c + dc
                            if 0 <= rr < th and 0 <= cc < tw and grid[rr][cc] == 0xFFFFFFFF:
                                near = True
                if near:
                    grid[r][c] = 0x000000FF
    return tw, th, grid


def panel():
    from PIL import Image
    im = Image.open(PHOTO).convert("RGB")
    return im.crop((166, 300, 1020, 912)).resize((864, 480))


def one(bg, fname):
    from PIL import ImageDraw
    im = panel()
    tw, th, grid = plate("PORTRA8", bg)
    x = CX - (tw >> 1)
    for r in range(th):
        for c in range(tw):
            w = grid[r][c]
            px = (x + c, Y + r)
            if w == 0xFFFFFFFF:
                im.putpixel(px, WHITE)
            elif w == 0x000000FF:
                im.putpixel(px, BLACK)
            elif w == 0x00000060:
                cur = im.getpixel(px)
                a = 0x60 / 255.0
                im.putpixel(px, tuple(int(v * (1 - a)) for v in cur))
            # 0x00000000: leave the finder (the erase, if the plane blends)
    d = ImageDraw.Draw(im)
    d.rectangle([x - 2, Y - 2, x + tw + 1, Y + th + 1], outline=(0, 255, 0), width=1)
    d.text((x - 2, Y + th + 4), "rect: x=%d y=%d w=%d h=%d  TOASTBG=%d  TOASTSCALE=2"
           % (x, Y, tw, th, bg), fill=(0, 255, 0))
    d.rectangle([0, 462, 863, 479], fill=(24, 24, 28))
    d.text((6, 465), "TOASTBG=%d  %s  -- 1:1 on the panel (864x480), TOASTPOS=1"
           % (bg, {0: "glyphs + 2 px outline, alpha=0 background",
                   1: "solid plate", 2: "dark plate, alpha 0x60"}[bg]), fill=(170, 220, 170))
    im.save(OUT / fname)
    print("preview78:", fname, "rect=%d,%d %dx%d" % (x, Y, tw, th))


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    if not PHOTO.is_file():
        print("preview78: no photo")
        return 1
    one(0, "final-bg0.png")
    one(1, "final-bg1.png")
    one(2, "final-bg2.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
