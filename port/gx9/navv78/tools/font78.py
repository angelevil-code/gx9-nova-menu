#!/usr/bin/env python3
"""font78.py -- the ONE source of the toast's two bitmap faces.

FACE 1, 5x7 (TOASTFONT=5x7, the default): 37 glyphs x 5 bytes = 185 B.  The artwork is
navv72's table EXACTLY (which is the project's navv58-overlay face); navv75 does not redraw it,
so "the big face did not change" is a property the gate can check byte for byte.

FACE 2, 3x5 (TOASTFONT=3x5, "很小的字就行"): 37 glyphs x 3 bytes = 111 B.  The designs follow
the well-known Tom Thumb 3x5 pixel face (Brian J. Swetland, CC0 / public domain), which is the
mature implementation of exactly this problem -- a 3 px wide uppercase alphabet -- rather than
something invented here.  Three pairs are genuinely ambiguous at 3 px and are called out in
private/toast-position-study.md and the report:
    M/N   (M = 101/111/111/101/101, N = 110/101/101/101/101)
    W     (101/101/111/111/101)
Of the seven delivery names only UMAX400 contains one of them (M), so the shipped set is
readable; a future name with M+N adjacent would not be.

Usage:
    python tools/font78.py --write   regenerate font78.inc
    python tools/font78.py --check   fail if font78.inc does not match
    python tools/font78.py --preview render the seven names 1:1 into preview/*.png
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
INC = ROOT / "font78.inc"
PREVIEW = ROOT / "preview"

CHARS = " " + "ABCDEFGHIJKLMNOPQRSTUVWXYZ" + "0123456789"
NAMES = ["PORTRA4", "PORTRA8", "UMAX400", "250D", "500T", "TRIX400", "OFF"]

# ---- face 1: 5 columns x 7 rows, '1' = ink, row 0 = top (navv72's table, unchanged) ----------
G5 = {
    " ": ("00000",) * 7,
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01110", "10001", "10000", "10111", "10001", "10001", "01111"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "J": ("00111", "00010", "00010", "00010", "00010", "10010", "01100"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "Q": ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "11011", "10001"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00010", "00100", "01000", "11111"),
    "3": ("11111", "00010", "00100", "00010", "00001", "10001", "01110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("00110", "01000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00010", "01100"),
}

# ---- face 2: 3 columns x 5 rows (Tom Thumb's shapes; M/N/W as documented above) --------------
G3 = {
    " ": ("000",) * 5,
    "A": ("010", "101", "111", "101", "101"),
    "B": ("110", "101", "110", "101", "110"),
    "C": ("011", "100", "100", "100", "011"),
    "D": ("110", "101", "101", "101", "110"),
    "E": ("111", "100", "110", "100", "111"),
    "F": ("111", "100", "110", "100", "100"),
    "G": ("011", "100", "101", "101", "011"),
    "H": ("101", "101", "111", "101", "101"),
    "I": ("111", "010", "010", "010", "111"),
    "J": ("001", "001", "001", "101", "010"),
    "K": ("101", "101", "110", "101", "101"),
    "L": ("100", "100", "100", "100", "111"),
    "M": ("101", "111", "111", "101", "101"),
    "N": ("110", "101", "101", "101", "101"),
    "O": ("010", "101", "101", "101", "010"),
    "P": ("110", "101", "110", "100", "100"),
    "Q": ("010", "101", "101", "110", "011"),
    "R": ("110", "101", "110", "101", "101"),
    "S": ("011", "100", "010", "001", "110"),
    "T": ("111", "010", "010", "010", "010"),
    "U": ("101", "101", "101", "101", "111"),
    "V": ("101", "101", "101", "101", "010"),
    "W": ("101", "101", "111", "111", "101"),
    "X": ("101", "101", "010", "101", "101"),
    "Y": ("101", "101", "010", "010", "010"),
    "Z": ("111", "001", "010", "100", "111"),
    "0": ("111", "101", "101", "101", "111"),
    "1": ("010", "110", "010", "010", "111"),
    "2": ("110", "001", "010", "100", "111"),
    "3": ("110", "001", "010", "001", "110"),
    "4": ("101", "101", "111", "001", "001"),
    "5": ("111", "100", "110", "001", "110"),
    "6": ("011", "100", "111", "101", "111"),
    "7": ("111", "001", "010", "010", "010"),
    "8": ("111", "101", "111", "101", "111"),
    "9": ("111", "101", "111", "001", "110"),
}


def columns(rows, width: int) -> list[int]:
    out = []
    for c in range(width):
        byte = 0
        for r, row in enumerate(rows):
            if row[c] == "1":
                byte |= 1 << r
        out.append(byte)
    return out


def table(g, width: int, rows_n: int, name: str):
    if set(g) != set(CHARS):
        raise SystemExit("font78: %s artwork and CHARS disagree" % name)
    if len(CHARS) != 37:
        raise SystemExit("font78: %s character count is %d, want 37" % (name, len(CHARS)))
    for ch, rows in g.items():
        if len(rows) != rows_n or any(len(r) != width or set(r) - set("01") for r in rows):
            raise SystemExit("font78: %s glyph %r is not %d rows x %d columns of 0/1"
                             % (name, ch, rows_n, width))
    return [(ch, columns(g[ch], width)) for ch in CHARS]


def render_inc() -> str:
    big = table(G5, 5, 7, "5x7")
    small = table(G3, 3, 5, "3x5")
    lines = [
        "/* GENERATED by tools/font78.py -- do not edit by hand.",
        " * face 5x7: 37 glyphs x 5 bytes = 185 B.  Column-major, bit 0 = top row.",
        " * face 3x5: 37 glyphs x 3 bytes = 111 B.  Column-major, bit 0 = top row.",
        " * The 5x7 artwork is navv72's byte for byte (navv58-overlay's face). */",
        "#ifndef FONT78_INC",
        "#define FONT78_INC",
        "#define FONT_N 37",
        "#define FONT5_COLS 5",
        "#define FONT5_ROWS 7",
        "#define FONT3_COLS 3",
        "#define FONT3_ROWS 5",
        '#define FONT_CHARS " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"',
        "static const unsigned char FONT5X7[FONT_N][FONT5_COLS] = {",
    ]
    for ch, cols in big:
        lines.append("    { %s },  /* '%s' */" % (", ".join("0x%02X" % b for b in cols), ch))
    lines += ["};", "static const unsigned char FONT3X5[FONT_N][FONT3_COLS] = {"]
    for ch, cols in small:
        lines.append("    { %s },  /* '%s' */" % (", ".join("0x%02X" % b for b in cols), ch))
    lines += ["};", "#endif", ""]
    return "\n".join(lines)


# ---- previews: the plate exactly as toast75.c builds it, 1:1, on the real panel photo -------
def plate(name: str, font: int) -> list[list[int]]:
    """The plate as a grid of 0/1 ink, laid out like t75_build()."""
    if font == 5:
        cell, gw, rows, tw, th, g = 6, 5, 7, 49, 9, G5
    else:
        cell, gw, rows, tw, th, g = 4, 3, 5, 33, 7, G3
    grid = [[0] * tw for _ in range(th)]
    textw = (len(name) - 1) * cell + gw
    x0 = 1 + ((tw - 2 - textw) >> 1)
    for i, ch in enumerate(name):
        art = g[ch]
        for c in range(gw):
            for r in range(rows):
                if art[r][c] == "1":
                    grid[1 + r][x0 + i * cell + c] = 1
    return grid


def render_preview(font: int, path: Path) -> None:
    from PIL import Image, ImageDraw

    tw, th = (49, 9) if font == 5 else (33, 7)
    scale = 8
    colw, rowh = tw * 3 * 8 + 40, th * 3 * 8 + 30      # 1:1 strip of all seven names
    names = NAMES
    W, H = max(colw, 8 * tw + 40), len(names) * (th + 10) + 30
    im = Image.new("RGB", (W, H), (24, 24, 26))
    d = ImageDraw.Draw(im)
    y = 10
    for nm in names:
        grid = plate(nm, font)
        for r in range(th):
            for c in range(tw):
                x = 10 + c * 8
                color = (245, 245, 245) if grid[r][c] else (0, 0, 0)
                d.rectangle([x, y + r * 8, x + 7, y + r * 8 + 7], fill=color)
        d.text((10 + tw * 8 + 8, y + 2), "%s  %dx%d" % (nm, tw, th), fill=(150, 200, 150))
        y += th * 8 + 10
    im.save(path)
    print("font78: preview %s (%dx%d, 1:1 plates at 8x zoom)" % (path.name, W, H))


def main(argv: list[str]) -> int:
    want = render_inc().encode()
    if "--write" in argv:
        INC.parent.mkdir(parents=True, exist_ok=True)
        INC.write_bytes(want)
        print("font78: wrote %s (185 B 5x7 + 111 B 3x5 glyphs)" % INC)
        return 0
    if "--check" in argv:
        got = INC.read_bytes() if INC.is_file() else b""
        ok = got == want
        print("font78: %s" % ("OK" if ok else "MISMATCH"))
        return 0 if ok else 1
    if "--preview" in argv:
        PREVIEW.mkdir(parents=True, exist_ok=True)
        render_preview(5, PREVIEW / "font-5x7-names.png")
        render_preview(3, PREVIEW / "font-3x5-names.png")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
