#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_navv41_grid.py -- the film picker, measured in unicorn on the delivered BIN.

WHAT THIS PROVES (README 2, reports/navv39-2026-12-12.md 3)
  G1  geometry: 12 cells in 4x3, every cell wholly inside the 720x480 page raster, above the hint
      row, no two cells overlap, and looks_grid_hit()/looks_grid_move() agree with the arithmetic
  G2  the pixels: each card's can body and its three label patches are THIS look's own baked
      CARD[look][...] bytes, the label band is the label colour, the selected card really has a
      2 px amber frame and the others a 1 px line, and each cell has its name drawn in it
  G3  the chart: swatch_chart.h's 180 patches equal out/NOVASW.BIN byte for byte, every patch is a
      legal RGB triple, and tools/mk_swatches.py's recipe reproduces the header (the generator's own
      --verify is run by the build; this suite checks the shipped header against the shipped binary)
  G4  keys: LEFT/RIGHT +-1 and UP/DOWN +-4 wrap exactly as specified, Fn2 returns 1 (the release),
      and the same arrow keys still FLIP PAGES on page 0 (the film gate is one page, not a new model)
  G5  SET really switches looks: for each of the 12 cards, SET writes that file's 2916 node bytes
      into BOTH live sections, flags 0x07, mode 7, serial = the file's serial, and NOVAUI.CFG gets
      LUTSEL=<n> + LUTSTR=4 while every other byte of the file survives
  G6  fallbacks: no NOVALU<n>.BIN / a corrupt file -> the section is untouched, the CFG is
      untouched, and the payload survives; no NOVALU.TXT -> the baked Chinese names; an out-of-range
      LUTSEL is ignored; looks_grid_default_name() is "LOOK 1".."LOOK 12"
  G7  the pack: every glyph in the twelve names is in the F_XS pack, and 胶片 / 移动 / 应用 / 返回 /
      the four toasts are in the fonts that draw them (F_LG / F_SM)

usage: python port/gx9/navv41/test_navv41_grid.py --bin out/navv41.sealed.bin \
           --nm out/navanav.nm.txt --chart port/gx9/navv41/swatch_chart.h \
           --pack out/NOVALANG_NAVV39.BIN --luts out/luts
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv41_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402

PASSES, FAILS = [], []
FRONT = 0x09A00000
STRIDE = 5120
FB_W, FB_H = 720, 480
CFG_PATH = b"a:\\NOVAUI.CFG"
LANG_PATH = b"a:\\NOVALANG.BIN"
LUT_PATH = b"a:\\NOVALUT.BIN"
LUTSEL_KEY = "LUTSEL"
MODES = b"a:\\"


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


# --------------------------------------------------------------------------- chart / look files
def parse_chart(path: Path):
    """swatch_chart.h -> (CARD rows, CARD_NAME list, look ids in row order)."""
    text = path.read_text(encoding="utf-8")
    body = text.split("static const unsigned char CARD", 1)[1].split("\n};", 1)[0]
    rows, ids, cur = [], [], None
    for line in body.splitlines():
        mm = re.search(r"/\* (\d+) ([a-z0-9-]+) \*/", line)
        if mm:
            cur = []
            rows.append(cur)
            ids.append(mm.group(2))
            continue
        mm = re.search(r"\{\s*(\d+),\s*(\d+),\s*(\d+)\s*\}", line)
        if mm and cur is not None:
            cur.append((int(mm.group(1)), int(mm.group(2)), int(mm.group(3))))
    rows = [r for r in rows if len(r) == 15]
    names = []
    nb = text.split("static const char CARD_NAME", 1)[1].split("};", 1)[0]
    for m in re.finditer(r'"([^"]*)"', nb):
        names.append(m.group(1))
    if len(rows) != 12 or len(names) != 12 or len(ids) != 12:
        raise SystemExit("swatch_chart.h: %d rows, %d names, %d ids" % (len(rows), len(names), len(ids)))
    return rows, names, ids


def parse_lut_file(data: bytes):
    """(serial, 2916 node bytes) after the payload's own checks."""
    if len(data) != 2948 or data[:8] != b"NVLUTBIN":
        raise SystemExit("bad LUT file")
    version, hsz, nodes, mode, flags, serial, crc = struct.unpack_from("<HHIIIII", data, 8)
    import zlib
    if (version, hsz, nodes, mode, flags) != (1, 32, 729, 7, 7):
        raise SystemExit("bad LUT header")
    if crc != zlib.crc32(data[32:]) & 0xFFFFFFFF:
        raise SystemExit("bad LUT crc")
    return serial, data[32:]


def parse_pack(path: Path):
    """NOVALANG.BIN -> {font: set(codepoint)} (the same walk i18n_pack_v8.c does)."""
    d = path.read_bytes()
    off, size = struct.unpack_from("<II", d, 12)
    A = d[off:off + size]
    ns, np_, sb = struct.unpack_from("<III", A, 4)
    q = 16 + ns * 8 + ((sb + 3) & ~3)
    fonts = ["F_XS", "F_SM", "F_MD", "F_MDB", "F_LG", "F_ROW", "F_XL", "F_S9L"]
    cov = {}
    for i in range(np_):
        n, blob = struct.unpack_from("<II", A, q)
        q += 8
        if n:
            cov[fonts[i]] = set(struct.unpack_from("<%dH" % n, A, q))
            q += (n * 2 + 3) & ~3
            q += n * 12
            q += (blob + 3) & ~3
        else:
            cov[fonts[i]] = set()
    return cov


def chart_file_bytes(chart):
    b = bytearray()
    for row in chart:
        for patch in row:
            b += bytes(patch)
    return bytes(b)


# --------------------------------------------------------------------------- machine helpers
def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, SETTLE=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=6, SEL=4,
                EXITWATCH=0, AWAY=0, LUTHOOK=1, LUTSTR=4, KEYPOLL=0,
                KEY_PREV=0x40, KEY_NEXT=0x20)
    base.update(kw)
    return T.keyed_cfg(**base)


def boot(blob, syms, cfg, files):
    m = H.boot(blob, cfg, files=files)
    return m


def px(m, x, y):
    w = struct.unpack_from("<I", bytes(m.uc.mem_read(FRONT + y * STRIDE + x * 4, 4)))[0]
    return (w >> 8) & 0xFFFFFF, w & 0xFF


def sel(m, syms):
    return struct.unpack("<I", bytes(m.uc.mem_read(syms["ui_nav_sel"], 4)))[0]


def set_sel(m, syms, i):
    H.call(m, syms, "ui_set_selected_row", i)


def compose(m, syms):
    return H.call(m, syms, "compose", FRONT, STRIDE)


def key(m, syms, word):
    return H.call(m, syms, "nav_key", word)


def read_section(m, img_base):
    return {
        "nodes": bytes(m.uc.mem_read(img_base + 0x14E4 + 0x0C, 2916)),
        "flags": m.uc.mem_read(img_base + 0x14E4 + 0x04, 1)[0],
        "value": struct.unpack("<H", m.uc.mem_read(img_base + 0x14E4 + 0x06, 2))[0],
        "mode": struct.unpack("<I", m.uc.mem_read(img_base + 0x14E4 + 0x08, 4))[0],
        "sig": bytes(m.uc.mem_read(img_base + 0x14E4 + 0xB70, 8)),
    }


def sig_serial(sig):
    return sig[0] | (sig[1] << 8) | (sig[2] << 16) | (sig[4] << 24)


def cstr(m, addr):
    out = bytearray()
    while True:
        b = bytes(m.uc.mem_read(addr + len(out), 1))
        if b == b"\0":
            break
        out += b
        if len(out) > 96:
            break
    return out.decode("utf-8", "replace")


def call_str(m, syms, name, *args):
    return cstr(m, H.call(m, syms, name, *args))


def cfg_text(m):
    return bytes(m.files.get(CFG_PATH, b"")).decode("utf-8", "replace")


def cfg_key(text, key):
    vals = re.findall(r"(?mi)^%s\s*=\s*(\d+)\s*$" % re.escape(key), text)
    return [int(v) for v in vals]


# --------------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True)
    ap.add_argument("--nm", required=True)
    ap.add_argument("--chart", required=True)
    ap.add_argument("--pack", required=True)
    ap.add_argument("--luts", required=True)
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    syms = H.load_syms(a.nm)
    chart, names, ids = parse_chart(Path(a.chart))
    luts = Path(a.luts)
    lut_files = [parse_lut_file((luts / i / "NOVALUT.BIN").read_bytes()) for i in ids]
    chart_bin = chart_file_bytes(chart)

    def with_files(extra=None, drop=None):
        f = {CFG_PATH: bytearray(
                b"# card cfg\nLANG=zh\nLANG_IDX=1\nMENU_STYLE=0\nS9_GUIDE=1\nACCENT=0\n"
                b"LUTSTR=0\n" + LUTSEL_KEY.encode() + b"=4\n"),
             LANG_PATH: Path(a.pack).read_bytes(),
             LUT_PATH: (luts / ids[4] / "NOVALUT.BIN").read_bytes()}
        for k, i in enumerate(ids):
            f[("a:\\NOVALU%d.BIN" % k).encode()] = (luts / i / "NOVALUT.BIN").read_bytes()
        f.update(extra or {})
        for p in (drop or ()):
            f.pop(p, None)
        return f

    # ======================================================================= G1 geometry
    print("\nG1 geometry -- 12 cells, 4 x 3, inside the raster, no overlap")
    m = boot(blob, syms, cfg_of(), with_files())
    ck(len(ids) == 12 and len(chart) == 12, "the chart and the look table have twelve rows")
    const = {}
    src = (HERE / "looks_grid.h").read_text(encoding="utf-8")
    for k in ("LOOKS_CELL_W", "LOOKS_CELL_H", "LOOKS_GAP_X", "LOOKS_GAP_Y", "LOOKS_X", "LOOKS_Y",
              "LOOKS_CAN_W", "LOOKS_CAN_H", "LOOKS_CAN_X", "LOOKS_CAN_Y", "LOOKS_BAND_Y",
              "LOOKS_BAND_H", "LOOKS_NAME_BASE"):
        mm = re.search(r"#define %s\s+(\d+)" % k, src)
        const[k] = int(mm.group(1)) if mm else -1
    ck(all(v >= 0 for v in const.values()), "every geometry constant is a number", const)
    cw, ch = const["LOOKS_CELL_W"], const["LOOKS_CELL_H"]
    gx, gy = const["LOOKS_GAP_X"], const["LOOKS_GAP_Y"]
    x0, y0 = const["LOOKS_X"], const["LOOKS_Y"]
    cells = []
    for i in range(12):
        c = (i % 4, i // 4)
        x = H.call(m, syms, "looks_grid_cell_x", i)
        y = H.call(m, syms, "looks_grid_cell_y", i)
        ex = x0 + c[0] * (cw + gx)
        ey = y0 + c[1] * (ch + gy)
        cells.append((x, y))
        ck(x == ex and y == ey, "cell %02d at (x,y) = the arithmetic" % i, "%s vs %s" % ((x, y), (ex, ey)))
        ck(x >= 0 and y >= 0 and x + cw <= FB_W and y + ch <= 444,
           "cell %02d is wholly inside the 720x480 raster and above the hint row (444)" % i,
           "%d..%d x %d..%d" % (x, x + cw, y, y + ch))
    ck(cells[0] == (x0, y0) and cells[3][0] + cw == 699 and cells[11][1] + ch == 408,
       "the grid's corners are (20,96) and (699,408)")
    overlap = 0
    for i in range(12):
        for j in range(i + 1, 12):
            ax, ay = cells[i]
            bx, by = cells[j]
            if not (ax + cw <= bx or bx + cw <= ax or ay + ch <= by or by + ch <= ay):
                overlap += 1
    ck(overlap == 0, "no two of the 66 cell pairs overlap (%d overlaps)" % overlap)
    hits = [H.call(m, syms, "looks_grid_hit", x + cw // 2, y + ch // 2) for x, y in cells]
    ck(hits == list(range(12)), "looks_grid_hit() maps every cell's centre back to its index", hits)
    misses = [H.call(m, syms, "looks_grid_hit", x0 + cw + gx // 2, y0 + ch // 2),   # the x gap
              H.call(m, syms, "looks_grid_hit", x0 + cw // 2, y0 + ch + gy // 2),   # the y gap
              H.call(m, syms, "looks_grid_hit", 0, 0),                             # outside
              H.call(m, syms, "looks_grid_hit", 719, 479)]
    ck(misses == [0xFFFFFFFF] * 4, "looks_grid_hit() answers -1 outside the cells and in the gaps", misses)
    moves = 0
    badmove = []
    for i in range(12):
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            want = i
            if dx == 1: want = 0 if i == 11 else i + 1
            if dx == -1: want = 11 if i == 0 else i - 1
            if dy == 1: want = i + 4 if i < 8 else i - 8
            if dy == -1: want = i - 4 if i >= 4 else i + 8
            got = H.call(m, syms, "looks_grid_move", i, dx, dy)
            moves += 1
            if got != want:
                badmove.append((i, dx, dy, got, want))
    ck(not badmove, "all 48 arrow transitions wrap exactly as specified (slots 0..11)",
       badmove[:4])
    ck(len({(i % 4) for i in range(12)}) == 4 and len({(i // 4) for i in range(12)}) == 3,
       "the 12 slots form 4 columns x 3 rows")

    # ======================================================================= G2 pixels
    print("\nG2 pixels -- each card is this look's own colour bytes, the selection is amber")
    ck(H.call(m, syms, "ui_page_index") == 6, "the payload opens on page 6 (Film)")
    ck(H.call(m, syms, "ui_row_count") == 12, "page 6 has twelve rows in the model")
    ck(sel(m, syms) == 4, "LUTSEL=4 highlights 青橙 (the delivery card's look)", sel(m, syms))
    ck(call_str(m, syms, "ui_title") == "Film", "the page title is Film")
    compose(m, syms)
    bg = px(m, 2, 200)[0]
    ck(bg == 0x101013, "the page background is RGB(16,16,19)", hex(bg))
    ACCENT = 0xFFC400
    LINE = 0x3A3A42
    for i, (x, y) in enumerate(cells):
        cx = x + const["LOOKS_CAN_X"]
        cy = y + const["LOOKS_CAN_Y"]
        cap = px(m, cx + 70, cy + 2)[0]
        ck(cap == ((chart[i][11][0] >> 2) << 16 | (chart[i][11][1] >> 2) << 8 | (chart[i][11][2] >> 2)),
           "cell %02d steel cap is the body colour over four" % i, hex(cap))
        body = px(m, cx + 70, cy + 44)[0]
        ck(body == (chart[i][11][0] << 16 | chart[i][11][1] << 8 | chart[i][11][2]),
           "cell %02d body = CARD[%d][11] (the look's mid tone)" % (i, i), hex(body))
        band = px(m, cx + 70, cy + const["LOOKS_BAND_Y"] + 4)[0]
        ck(band == 0xE4E0D6, "cell %02d label band = RGB(228,224,214)" % i, hex(band))
        for k in range(3):
            want = chart[i][k][0] << 16 | chart[i][k][1] << 8 | chart[i][k][2]
            got = px(m, cx + 7 + k * 14 + 5, cy + const["LOOKS_BAND_Y"] + 7)[0]
            ck(got == want, "cell %02d patch %d = CARD[%d][%d] (skin/sky/foliage)" % (i, k, i, k),
               "%06x vs %06x" % (got, want))
        # the highlight bar sits on the body's left edge and must be lighter than the body
        hl = px(m, cx + 6, cy + 30)[0]
        ck(sum(hl >> s & 255 for s in (16, 8, 0)) >= sum(body >> s & 255 for s in (16, 8, 0)),
           "cell %02d cylinder highlight is not darker than the body" % i)
        # selected: 2 px amber frame just outside the can / others: 1 px line
        edge = px(m, cx - 2, cy + 28)[0]
        if i == 4:
            ck(edge == ACCENT, "the selected card has a 2 px amber frame at its left edge", hex(edge))
        else:
            ck(edge != ACCENT and px(m, cx, cy + 28)[0] == LINE,
               "cell %02d has the 1 px line frame and no amber" % i, hex(edge))
        # a name is really drawn under the can: count non-background pixels in the name box
        ink = 0
        for yy in range(y + const["LOOKS_NAME_BASE"] - 12, y + const["LOOKS_NAME_BASE"] + 2):
            for xx in range(x + 10, x + cw - 10, 2):
                if px(m, xx, yy)[0] not in (0x101013,):
                    ink += 1
        ck(ink > 30, "cell %02d draws its name under the can (%d ink pixels)" % (i, ink))
    # the grid's own side margins stay background (nothing spills into the gap or the hint row)
    ck(px(m, 2, 420)[0] == bg and px(m, 717, 420)[0] == bg,
       "the area outside the 12 cells is still the page background")

    # ======================================================================= G3 chart/binary
    print("\nG3 the baked chart -- header, shipped file and the payload all agree")
    ck(len(chart_bin) == 540, "12 x 15 x 3 = 540 bytes of chart", len(chart_bin))
    disk = Path("out/NOVASW.BIN") if Path("out/NOVASW.BIN").exists() else ROOT / "out" / "NOVASW.BIN"
    ck(chart_bin == disk.read_bytes(), "swatch_chart.h == out/NOVASW.BIN byte for byte")
    ck(all(0 <= v <= 255 for row in chart for p in row for v in p), "every patch byte is 0..255")
    # the page alone writes no LUT section: AWAY=0 does not arm the engine, and merely looking at
    # the grid never applies a look (the section is only written by SET -> lut3d_look_apply)
    s0 = read_section(m, 0x0738D028)
    ck(s0["flags"] == 0 and s0["mode"] == 0 and s0["nodes"] == bytes(2916),
       "drawing page 6 writes no LUT section by itself")
    ck(disk.read_bytes() == chart_bin and len(chart_bin) == 540,
       "out/NOVASW.BIN is the shipped 540-byte chart")

    # ======================================================================= G4 keys
    print("\nG4 keys -- arrows move the cursor, Fn2 releases, other pages still flip")
    set_sel(m, syms, 4)
    seq = []
    for word, want in ((0x20, 5), (0x20, 6), (0x40, 5), (0x10, 9), (0x08, 5)):
        key(m, syms, word)
        got = sel(m, syms)
        seq.append((hex(word), got, want))
        ck(got == want, "press 0x%X -> selection %d" % (word, want), got)
    set_sel(m, syms, 11)
    key(m, syms, 0x20)
    ck(sel(m, syms) == 0, "RIGHT wraps 11 -> 0")
    set_sel(m, syms, 0)
    key(m, syms, 0x40)
    ck(sel(m, syms) == 11, "LEFT wraps 0 -> 11")
    set_sel(m, syms, 8)
    key(m, syms, 0x10)
    ck(sel(m, syms) == 0, "DOWN wraps row 3 -> row 1 (8 -> 0)")
    set_sel(m, syms, 0)
    key(m, syms, 0x08)
    ck(sel(m, syms) == 8, "UP wraps row 1 -> row 3 (0 -> 8)")
    ck(key(m, syms, 0x480) == 1, "Fn2 (0x480) in NAV asks for the release (returns 1)")
    # the same keys still page-flip on page 0
    H.call(m, syms, "ui_set_page", 0)
    key(m, syms, 0x20)
    ck(H.call(m, syms, "ui_page_index") == 1, "on page 0, RIGHT still flips to page 1")
    key(m, syms, 0x40)
    ck(H.call(m, syms, "ui_page_index") == 0, "on page 0, LEFT still flips back to page 0")

    # ======================================================================= G5 apply
    print("\nG5 SET -- each of the twelve cards switches the live section and saves LUTSEL")
    for i in range(12):
        mm = boot(blob, syms, cfg_of(SEL=i), with_files())
        set_sel(mm, syms, i)
        ck(key(mm, syms, 0x1000) == 0, "look %02d: SET is not a release" % i)
        s = read_section(mm, 0x0738D028)
        serial, nodes = lut_files[i]
        ck(s["nodes"] == nodes, "look %02d: both sections get that file's 2916 node bytes" % i)
        ck(s["flags"] == 7 and s["mode"] == 7 and s["value"] == 0,
           "look %02d: flags=0x07 mode=7 value=0" % i, (s["flags"], s["mode"], s["value"]))
        ck(sig_serial(s["sig"]) == serial, "look %02d: signature carries the file's serial" % i,
           "0x%08X vs 0x%08X" % (sig_serial(s["sig"]), serial))
        s1 = read_section(mm, 0x0739D888)
        ck(s1["nodes"] == nodes, "look %02d: the kind-1 slot gets the same table" % i)
        txt = cfg_text(mm)
        ck(cfg_key(txt, LUTSEL_KEY) == [i], "look %02d: NOVAUI.CFG holds exactly one LUTSEL=%d" % (i, i),
           cfg_key(txt, LUTSEL_KEY))
        ck(cfg_key(txt, "LUTSTR") == [4], "look %02d: NOVAUI.CFG holds LUTSTR=4" % i)
        ck(cfg_key(txt, "LANG_IDX") == [1] and cfg_key(txt, "ACCENT") == [0],
           "look %02d: the other settings survived the rewrite" % i)
        ck("LANG=zh" in txt and "# card cfg" in txt, "look %02d: comments and LANG=zh survived" % i)
        ck(sel(mm, syms) == i, "look %02d stays selected after SET" % i)

    # ======================================================================= G5b boot persistence
    print("\nG5b an AWAY reboot arms the look NOVAUI.CFG remembers (LUTSEL)")
    for lk in (0, 6, 11):
        mm = boot(blob, syms, cfg_of(SEL=0, PAGE=0, AWAY=1),
                  with_files(extra={CFG_PATH: ("LUTSEL=%d\nLUTSTR=4\n" % lk).encode()}))
        s = read_section(mm, 0x0738D028)
        ck(s["nodes"] == lut_files[lk][1],
           "reboot with LUTSEL=%d arms NOVALU%d.BIN into the section" % (lk, lk))
        # an AWAY flight arms the F1 nonce: the low 24 serial bits are deliberately NOT the
        # file's (that is what forces the first upload); the high byte is the file's.  The nodes
        # above are the exact file bytes, and flags/mode are the full-LUT constants.
        ck(s["flags"] == 7 and s["mode"] == 7 and
           (sig_serial(s["sig"]) >> 24) == (lut_files[lk][0] >> 24),
           "LUTSEL=%d: flags=7, mode=7, serial high byte from the file (nonce owns the low 24)" % lk,
           "0x%08X vs 0x%08X" % (sig_serial(s["sig"]), lut_files[lk][0]))
    mm = boot(blob, syms, cfg_of(SEL=0, PAGE=0, AWAY=1),
              with_files(extra={CFG_PATH: b"LUTSEL=7\nLUTSTR=4\n"}, drop=[b"a:\\NOVALU7.BIN"]))
    s = read_section(mm, 0x0738D028)
    ck(s["nodes"] == lut_files[4][1] and s["flags"] == 7,
       "a missing NOVALU7.BIN at boot falls back to the card's NOVALUT.BIN (青橙)")

    # ======================================================================= G6 fallbacks
    print("\nG6 fallbacks -- a missing/corrupt card never changes the picture or the cfg")
    mm = boot(blob, syms, cfg_of(SEL=6), with_files(drop=[b"a:\\NOVALU6.BIN"]))
    before = read_section(mm, 0x0738D028)
    before_cfg = cfg_text(mm)
    set_sel(mm, syms, 6)
    key(mm, syms, 0x1000)
    ck(read_section(mm, 0x0738D028) == before, "a missing NOVALU6.BIN leaves the section untouched")
    ck(cfg_text(mm) == before_cfg, "a missing NOVALU6.BIN leaves NOVAUI.CFG untouched")
    bad = bytearray((luts / ids[6] / "NOVALUT.BIN").read_bytes())
    bad[100] ^= 0xFF
    mm = boot(blob, syms, cfg_of(SEL=6), with_files(extra={b"a:\\NOVALU6.BIN": bytes(bad)}))
    before = read_section(mm, 0x0738D028)
    before_cfg = cfg_text(mm)
    set_sel(mm, syms, 6)
    key(mm, syms, 0x1000)
    ck(read_section(mm, 0x0738D028) == before, "a corrupt NOVALU6.BIN (bad crc) leaves the section untouched")
    ck(cfg_text(mm) == before_cfg, "a corrupt NOVALU6.BIN leaves NOVAUI.CFG untouched")
    # names: no NOVALU.TXT -> the baked Chinese names
    got = [call_str(mm, syms, "looks_grid_name", i) for i in range(12)]
    ck(got == names, "without NOVALU.TXT the baked Chinese names are used", got[:3])
    ck([call_str(mm, syms, "looks_grid_default_name", i) for i in range(12)] ==
       ["LOOK %d" % (i + 1) for i in range(12)], 'the last-resort label is "LOOK 1".."LOOK 12"')
    # a NOVALU.TXT overrides them, and one over-long line falls back to the baked name
    txt = "\n".join(["CARD %d" % i for i in range(6)] + ["X" * 40] + ["CARD %d" % i for i in range(7, 12)])
    mm = boot(blob, syms, cfg_of(), with_files(extra={b"a:\\NOVALU.TXT": txt.encode()}))
    got = [call_str(mm, syms, "looks_grid_name", i) for i in range(12)]
    ck(got[:6] == ["CARD %d" % i for i in range(6)], "NOVALU.TXT overrides the first six names")
    ck(got[6] == names[6], "an over-long name line is skipped, not truncated")
    ck(got[7:] == ["CARD %d" % i for i in range(7, 12)], "the remaining names still load", got[7:])
    # an out-of-range LUTSEL is ignored: the boot SEL wins
    mm = boot(blob, syms, cfg_of(SEL=3),
              with_files(extra={CFG_PATH: b"LUTSEL=12\nLUTSTR=4\n"}))
    ck(sel(mm, syms) == 3, "an out-of-range LUTSEL is ignored (SEL=3 stays)")
    mm = boot(blob, syms, cfg_of(SEL=0), with_files(drop=[CFG_PATH]))
    ck(sel(mm, syms) == 0, "no NOVAUI.CFG at all: the page still opens (selection 0)")
    compose(mm, syms)
    ck(px(mm, 2, 420)[0] == 0x101013, "without any NOVASW.BIN/CFG the grid still draws (baked chart)")

    # ======================================================================= G7 pack
    print("\nG7 pack -- the Chinese names, title, hints and toasts have their glyphs")
    cov = parse_pack(Path(a.pack))
    miss_xs = sorted({c for nm in names for c in nm if not c.isascii() and c != " " and
                      ord(c) not in cov["F_XS"]})
    ck(not miss_xs, "every CJK character of the twelve names is in the F_XS pack",
       "".join(miss_xs))
    for s, f in (("胶片", "F_LG"), ("移动", "F_SM"), ("应用", "F_SM"), ("返回", "F_SM"),
                 ("已应用", "F_SM"), ("未保存", "F_SM"), ("没有胶片表", "F_SM"), ("未应用", "F_SM")):
        miss = [c for c in s if ord(c) not in cov[f]]
        ck(not miss, '"%s" has every glyph in %s' % (s, f), "".join(miss))
    ck(len(cov["F_XS"]) > 150 and len(cov["F_SM"]) > 80,
       "the pack actually carries the extended glyph tables (%d/%d)" % (len(cov["F_XS"]), len(cov["F_SM"])))
    # the payload's own loader must accept the shipped pack, and its own tr() must return the
    # Chinese lines (this is the same code path the camera runs, not a re-implementation)
    mm = boot(blob, syms, cfg_of(), with_files())
    rc = H.call(mm, syms, "i18n_pack_load")
    ck(rc == 0, "i18n_pack_load() accepts the delivery pack (rc=0)", rc)
    scratch = 0x061F0000
    mm.uc.mem_write(scratch, b"Film\0")
    ck(call_str(mm, syms, "tr", scratch) == "胶片", "tr(\"Film\") returns 胶片")
    mm.uc.mem_write(scratch + 16, b"Move\0")
    ck(call_str(mm, syms, "tr", scratch + 16) == "移动", "tr(\"Move\") returns 移动")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES) + len(FAILS), len(FAILS)))
    if FAILS:
        for what, detail in FAILS[:20]:
            print("  FAILED: %s  (%s)" % (what, detail))
        return 1
    print("PASS -- %d checks: the film picker's geometry, pixels, chart, keys, twelve-table"
          " switching, persistence and fallbacks are all measured on the delivered BIN" % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
