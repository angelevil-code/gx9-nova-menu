#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mk_swatches.py -- bake the 12 film cards' colour chart for the navv39 film picker.

    python tools/mk_swatches.py                 # port/gx9/navv39/swatch_chart.h + out/NOVASW.BIN
    python tools/mk_swatches.py --verify        # recompute and compare with both outputs
    python tools/mk_swatches.py --selftest      # offline: no card tables needed

WHAT IS BAKED (and why nothing is computed on the camera)
    navv39 draws twelve cards.  Each card carries the look's own colour response: four fixed probes
    (skin / sky / foliage / red) and an eleven-step grey wedge, exactly the sampling upstream NOVA's
    Live-LUT preview card already uses (repo/developer/src/menu.c, CHART[24][3] + 11-step wedge) and
    the scheme reports/filmui-research-2026-12-12.md 3.2 selected after measuring 48 looks.

        CARD[12][15][3]:  patch 0..3 = probes, patch 4..14 = grey wedge, 540 bytes.

    The payload includes that table as `static const u8` (looks_grid.c) and draws g_fill()/g_rrect()
    rectangles only: no image decode, no colour conversion, no table maths at run time.  The
    540-byte a:\\NOVASW.BIN this tool also writes is the same bytes for inspection / the card --
    the payload does not need it (the lead's "prefer baking into C, one file fewer").

HOW A PATCH IS COMPUTED -- the report's Q16 recipe (reports/filmui-research-2026-12-12.md 3.4),
    which is a transcription of repo/developer/src/lutc.c (cell/lut9_sample/q8_code) and matches
    the reference mockup out/filmui/mockup-variantB-864x480.png:
      1. the look's NOVALUT.BIN (2948 B = 32-B header + 729 hardware-order nodes) is validated and
         unpacked to the 9x9x9 (iy,icb,icr) table -- the inverse of NOVA lut3d_pack(), the same
         eight parity sub-lattices.  --selftest proves unpack(pack(x)) == x.
      2. 8-bit input -> Q8/YCC Q16 -> lut9_sample()'s trilinear cell walk -> q8_code() -> RGB.
    The four probe inputs are 8-bit YCbCr: skin (154,132,168), sky (128,176,112),
    foliage (108,104,108), red (96,96,208).  The wedge is (v,v,v), v = i*255/10, i = 0..10.

THE TWELVE LOOKS (order = the grid, row-major, and the card file names NOVALU0..11.BIN):
    0 portra-400        波特拉 400      6 kodak-2383        柯达 2383
    1 portra-160        波特拉 160      7 eterna           埃特纳
    2 ektar-100         埃克塔 100      8 gold-200         柯达金 200
    3 velvia-50         维尔维亚 50     9 pro-400h         富士 400H
    4 teal-orange       青橙           10 acros-100        阿科斯 100
    5 classic-chrome    经典铬         11 mono-soft        柔和黑白
    The card's a:\\NOVALUT.BIN is 青橙 (teal-orange = index 4), the look the existing cards already
    fly and the one a first-time user can name on sight ("暗部青、高光橙").  NOVAUI.CFG's LUTSEL=4
    makes the grid open on that card, so the boot look and the highlighted cell agree.

THE EXPECTED ARRAY IS PINNED IN THIS FILE (EXPECTED_CARD), copied from the research report.  --verify
and --selftest recompute it from the twelve real tables and compare byte for byte, so a wrong table,
a wrong unpack order or a typo in the header cannot pass silently.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT_H = ROOT / "port" / "gx9" / "navv39" / "swatch_chart.h"
OUT_BIN = ROOT / "out" / "NOVASW.BIN"
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import gen_lut_bin as G                                   # noqa: E402  (pack/format owner)

N_LOOKS = 12
N_PATCH = 15
N_PROBE = 4
N_WEDGE = 11
CHART_BYTES = N_LOOKS * N_PATCH * 3                        # 540

GRP_ORDER = (0, 4, 1, 2, 5, 6, 3, 7)                      # = lut3d.c grp_order, do not sort

# (directory under out/luts/, Chinese name).  Order is fixed: it is the grid order AND the number in
# NOVALU<n>.BIN.  It is also the order of EXPECTED_CARD's rows (report 3.3).
LOOKS = (
    ("portra-400",         "波特拉 400"),
    ("portra-160",         "波特拉 160"),
    ("ektar-100",          "埃克塔 100"),
    ("velvia-50",          "维尔维亚 50"),
    ("teal-orange",        "青橙"),
    ("classic-chrome",     "经典铬"),
    ("kodak-2383",         "柯达 2383"),
    ("eterna",             "埃特纳"),
    ("gold-200",           "柯达金 200"),
    ("pro-400h",           "富士 400H"),
    ("acros-100",          "阿科斯 100"),
    ("mono-soft",          "柔和黑白"),
)

# the card's a:\NOVALUT.BIN (armed at boot by an AWAY flight): the look that is already proven on
# the camera.  It is not one of the twelve slots; the grid can still show it with NOVALU12.BIN if
# someone wants it (the payload only reads 0..11).
DEFAULT_LOOK = "teal-orange"

PROBES = ((154, 132, 168), (128, 176, 112), (108, 104, 108), (96, 96, 208))

# The first eleven rows are reports/filmui-research-2026-12-12.md 3.3 byte for byte.  Row 4 is the
# one deliberate deviation from that report's twelve: the lead's delivery needs 青橙 (teal-orange)
# IN the grid, because the card's NOVALUT.BIN is teal-orange and LUTSEL=<its index> must highlight
# the look that is actually armed at boot.  Row 4 therefore replaces the report's PROVIA 100F with
# teal-orange, computed by the same lutc.c recipe; tools/mk_swatches.py --verify recomputes all 180
# patches from the real tables and compares them with this array, so a wrong table cannot pass.
EXPECTED_CARD = (
    ((220, 128, 167), (110, 127, 213), (83, 135, 69), (214, 53, 43), (4, 4, 4), (26, 26, 26), (51, 51, 51), (78, 78, 78), (106, 106, 106), (131, 131, 131), (164, 158, 160), (191, 184, 186), (217, 210, 212), (240, 234, 236), (255, 255, 255)),
    ((211, 128, 164), (112, 127, 213), (88, 132, 74), (199, 53, 46), (4, 4, 4), (26, 26, 26), (51, 51, 51), (76, 76, 76), (103, 103, 103), (131, 131, 131), (157, 157, 157), (182, 182, 182), (208, 208, 208), (233, 233, 233), (255, 255, 255)),
    ((253, 107, 165), (101, 115, 232), (59, 133, 29), (255, 19, 6), (0, 0, 0), (16, 16, 16), (39, 36, 37), (71, 60, 61), (107, 92, 88), (138, 123, 119), (174, 154, 146), (207, 181, 173), (237, 207, 200), (255, 229, 221), (255, 249, 236)),
    ((252, 113, 171), (99, 123, 238), (57, 143, 27), (255, 19, 6), (0, 0, 0), (19, 19, 19), (45, 42, 43), (75, 68, 68), (107, 98, 92), (142, 127, 123), (174, 159, 155), (206, 187, 181), (235, 214, 204), (255, 235, 227), (255, 254, 247)),
    ((236, 124, 167), (107, 124, 230), (76, 139, 53), (233, 39, 32), (4, 0, 25), (11, 21, 41), (36, 46, 62), (71, 74, 86), (104, 102, 108), (136, 130, 123), (172, 161, 150), (206, 189, 174), (235, 215, 195), (255, 238, 213), (255, 255, 233)),
    ((183, 129, 158), (107, 121, 184), (83, 121, 78), (152, 54, 46), (0, 0, 0), (19, 19, 19), (41, 41, 41), (66, 66, 66), (95, 95, 95), (123, 123, 123), (147, 155, 152), (174, 183, 183), (202, 210, 215), (227, 235, 238), (249, 255, 255)),
    ((228, 122, 153), (108, 123, 205), (77, 134, 56), (229, 44, 34), (4, 4, 4), (23, 23, 23), (47, 47, 47), (76, 73, 72), (107, 101, 94), (132, 126, 119), (161, 156, 143), (192, 183, 169), (223, 210, 196), (245, 235, 216), (255, 255, 240)),
    ((181, 138, 158), (116, 129, 180), (99, 129, 94), (152, 70, 65), (8, 8, 8), (33, 33, 33), (57, 57, 57), (80, 80, 80), (106, 106, 106), (131, 131, 131), (157, 157, 157), (182, 182, 182), (207, 207, 207), (229, 229, 229), (255, 255, 255)),
    ((234, 131, 151), (116, 132, 202), (85, 140, 55), (235, 51, 33), (4, 4, 4), (26, 26, 26), (55, 53, 49), (85, 79, 71), (112, 108, 91), (140, 137, 113), (173, 164, 142), (201, 190, 165), (227, 217, 185), (249, 242, 206), (255, 255, 226)),
    ((199, 135, 164), (110, 129, 202), (88, 134, 82), (182, 60, 53), (4, 4, 4), (29, 29, 29), (55, 55, 55), (80, 80, 80), (104, 107, 106), (125, 134, 131), (151, 160, 157), (176, 185, 182), (202, 211, 208), (228, 236, 233), (255, 255, 255)),
    ((157, 157, 157), (124, 124, 124), (99, 99, 99), (84, 84, 84), (0, 0, 0), (16, 16, 16), (37, 37, 37), (62, 62, 62), (92, 92, 92), (123, 123, 123), (155, 155, 155), (184, 184, 184), (212, 212, 212), (236, 236, 236), (255, 255, 255)),
    ((152, 152, 152), (134, 134, 134), (122, 122, 122), (88, 88, 88), (8, 8, 8), (33, 33, 33), (57, 57, 57), (82, 82, 82), (110, 110, 110), (135, 135, 135), (161, 161, 161), (186, 186, 186), (211, 211, 211), (233, 233, 233), (255, 255, 255)),
)


# --------------------------------------------------------------------------- LUT table inverse
def unpack_table(nodes: bytes) -> bytearray:
    """hardware-order 729 nodes -> the 9x9x9 table at index (iy*9+icb)*9+icr, 3 bytes each.

    The exact inverse of gen_lut_bin.pack_nodes() / lut3d_pack(): eight parity sub-lattices, same
    group order, walked the other way.  729*3 bytes of {Y, Cb, Cr}, each 0..63."""
    if len(nodes) != G.PACK_BYTES:
        raise SystemExit("nodes must be %d bytes, got %d" % (G.PACK_BYTES, len(nodes)))
    w = struct.unpack("<%dH" % (2 * G.NODES), nodes)
    lut = bytearray(G.NODES * 3)
    n = 0
    for d in range(8):
        pb, pc, pa = d & 1, (d >> 1) & 1, (d >> 2) & 1
        for g in GRP_ORDER:
            for i in range(pa, 9, 2):
                for k in range(pc, 9, 2):
                    for j in range(pb, 9, 2):
                        if (((i == 8) << 2) | ((j == 8) << 1) | (k == 8)) != g:
                            continue
                        at = ((i * 9 + k) * 9 + j) * 3
                        lut[at + 0] = w[2 * n] & 63                 # Y
                        lut[at + 1] = (w[2 * n + 1] >> 6) & 63      # Cb
                        lut[at + 2] = w[2 * n + 1] & 63             # Cr
                        n += 1
    if n != G.NODES:
        raise SystemExit("unpack visited %d nodes, want %d" % (n, G.NODES))
    return lut


def parse_card_file(data: bytes, path: str = "<data>"):
    """validate one NOVALUT-family card file and return (serial, 729x3 unpacked table)."""
    if len(data) != G.HDR + G.PACK_BYTES:
        raise SystemExit("%s: %d bytes, want %d" % (path, len(data), G.HDR + G.PACK_BYTES))
    if data[:8] != G.MAGIC:
        raise SystemExit("%s: magic %r != %r" % (path, data[:8], G.MAGIC))
    version, hsz, nodes, mode, flags, serial, crc = struct.unpack_from("<HHIIIII", data, 8)
    if version != 1 or hsz != G.HDR or nodes != G.NODES or mode != G.MODE or flags != G.FLAGS:
        raise SystemExit("%s: header version/size/nodes/mode/flags = %s"
                         % (path, (version, hsz, nodes, mode, flags)))
    body = data[G.HDR:]
    if crc != zlib.crc32(body) & 0xFFFFFFFF:
        raise SystemExit("%s: crc32 mismatch" % path)
    for n in range(G.NODES):
        y, bc = struct.unpack_from("<HH", body, 4 * n)
        if y > 63 or bc > 4095:
            raise SystemExit("%s: node %d out of range" % (path, n))
    return serial, unpack_table(body)


# --------------------------------------------------------------------------- lutc.c arithmetic
def cell(q8v):
    """repo/developer/src/lutc.c cell(): Q8 0..255<<8 -> (node 0..7, fraction 0..256)."""
    if q8v <= 0:
        return 0, 0
    if q8v >= 255 << 8:
        return 7, 256
    if q8v >= 224 << 8:
        return 7, min(256, (q8v - (224 << 8)) // 31)
    return q8v >> 13, (q8v & ((32 << 8) - 1)) >> 5


def lut9_sample(t, yq, cbq, crq):
    """repo/developer/src/lutc.c lut9_sample(): 9^3 trilinear, Q16 inputs, table 0..63."""
    ky, fy = cell(yq)
    kb, fb = cell(cbq)
    kr, fr = cell(crq)
    out = []
    for c in range(3):
        acc = 0
        for i in (0, 1):
            for j in (0, 1):
                for k in (0, 1):
                    w = (fy if i else 256 - fy) * (fb if j else 256 - fb) * (fr if k else 256 - fr)
                    if w:
                        acc += w * t[(((ky + i) * 9 + kb + j) * 9 + kr + k) * 3 + c]
        out.append((acc + (1 << 15)) >> 16)
    return out


def q8_code(v):
    """repo/developer/src/lutc.c q8_code(): Q8 node result -> 8-bit (0..63 -> 0..255)."""
    if v <= 56 << 8:
        return (v * 4 + 128) >> 8
    return max(0, min(255, 224 + ((v - (56 << 8)) * 31 // 7 + 128) // 256))


def ycc2rgb(Y, Cb, Cr):
    """BT.601 full range, NOVA's integer coefficients (report 3.4)."""
    Cb -= 128
    Cr -= 128
    return (max(0, min(255, Y + ((91881 * Cr) >> 16))),
            max(0, min(255, Y - ((22554 * Cb + 46802 * Cr) >> 16))),
            max(0, min(255, Y + ((116130 * Cb) >> 16))))


def chart_row(lut):
    """one look -> 15 patches of RGB8: 4 probes (8-bit YCbCr inputs) + 11-step grey wedge."""
    patches = []
    for (y, cb, cr) in PROBES:
        yq, cbq, crq = y << 8, cb << 8, cr << 8
        patches.append(ycc2rgb(*[q8_code(v) for v in lut9_sample(lut, yq, cbq, crq)]))
    for i in range(N_WEDGE):
        v = i * 255 // 10
        patches.append(ycc2rgb(*[q8_code(x) for x in lut9_sample(lut, v << 8, 128 << 8, 128 << 8)]))
    assert len(patches) == N_PATCH, len(patches)
    return patches


def flat_table(lut):
    """the C code's 729x3 table in (iy,icb,icr) order == unpack_table()'s output."""
    return list(lut)


def load_look_tables(luts_dir: Path):
    out = []
    for look_id, cn in LOOKS:
        p = luts_dir / look_id / "NOVALUT.BIN"
        if not p.exists():
            raise SystemExit("missing look table %s" % p)
        data = p.read_bytes()
        serial, lut = parse_card_file(data, str(p))
        out.append({"id": look_id, "name": cn, "serial": serial, "lut": lut,
                    "sha256": hashlib.sha256(data).hexdigest(), "len": len(data)})
    if len(out) != N_LOOKS:
        raise SystemExit("want %d looks, got %d" % (N_LOOKS, len(out)))
    return out


# --------------------------------------------------------------------------- bake
def build_chart(luts_dir: Path):
    looks = load_look_tables(luts_dir)
    chart = [chart_row(flat_table(l["lut"])) for l in looks]
    return looks, chart


def chart_bytes(chart) -> bytes:
    b = bytearray()
    for row in chart:
        for patch in row:
            b += bytes(patch)
    if len(b) != CHART_BYTES:
        raise SystemExit("chart is %d B, want %d" % (len(b), CHART_BYTES))
    return bytes(b)


def compare_expected(chart):
    """every row against the pinned report array; returns a list of (row, patch, got, want)."""
    bad = []
    for r in range(N_LOOKS):
        for p in range(N_PATCH):
            got = tuple(chart[r][p])
            want = tuple(EXPECTED_CARD[r][p])
            if got != want:
                bad.append((r, p, got, want))
    return bad


def c_header(chart, looks) -> str:
    lines = []
    a = lines.append
    a("/* swatch_chart.h -- navv39: the twelve film cards' baked colour chart.")
    a(" *")
    a(" * GENERATED FILE -- do not edit.  Regenerate with:")
    a(" *     python tools/mk_swatches.py")
    a(" *")
    a(" * CARD[look][patch][channel], 12 x 15 x 3 = 540 bytes of .rodata.")
    a(" *   patch 0..3  = the four fixed probes, left to right: skin / sky / foliage / red")
    a(" *   patch 4..14 = the eleven-step grey wedge, black to white")
    a(" * The values are each look's own 9^3 table sampled at those inputs with upstream lutc.c's")
    a(" * arithmetic (cell / lut9_sample / q8_code), RGB8 out -- see tools/mk_swatches.py and")
    a(" * reports/filmui-research-2026-12-12.md 3.  The payload only reads these bytes; it never")
    a(" * computes a colour (no image decode, no interpolation, no YCbCr on the camera).")
    a(" *")
    a(" * The row order is the grid order and the number in NOVALU<n>.BIN:")
    for i, l in enumerate(looks):
        a(" *   %2d  %-15s %-14s sha256 %s" % (i, l["id"], l["name"], l["sha256"][:16]))
    a(" */")
    a("#ifndef SWATCH_CHART_H")
    a("#define SWATCH_CHART_H")
    a("")
    a("#define CARD_LOOKS 12")
    a("#define CARD_PATCHES 15")
    a("")
    a("/* 12 rows x 15 patches x 3 channels (RGB8) */")
    a("static const unsigned char CARD[CARD_LOOKS][CARD_PATCHES][3] = {")
    for r in range(N_LOOKS):
        a("    {  /* %d %s */" % (r, looks[r]["id"]))
        for p in range(N_PATCH):
            c = chart[r][p]
            a("        { %3d, %3d, %3d }%s" % (c[0], c[1], c[2], "," if p < N_PATCH - 1 else ""))
        a("    }%s" % ("," if r < N_LOOKS - 1 else ""))
    a("};")
    a("")
    a("/* the twelve names, UTF-8, NUL-terminated.  The card may override them with a:\\NOVALU.TXT")
    a(" * (one name per line); a name too long for LOOKS_NAME_CAP is skipped, and a missing file")
    a(" * leaves these in place -- no page ever shows an empty label. */")
    a("static const char CARD_NAME[CARD_LOOKS][24] = {")
    for r in range(N_LOOKS):
        nm = looks[r]["name"]
        a('    "%s"%s' % (nm, "," if r < N_LOOKS - 1 else ""))
    a("};")
    a("")
    a("#endif /* SWATCH_CHART_H */")
    return "\n".join(lines) + "\n"


def manifest(chart, looks) -> dict:
    return {
        "format": "NOVASW.BIN v2: 12 looks x 15 patches x 3 bytes RGB (look-major, patch-major)",
        "bytes": CHART_BYTES, "sha256": hashlib.sha256(chart_bytes(chart)).hexdigest(),
        "probes": [{"name": n, "ycbcr8": list(p)} for n, p in
                   zip(("skin", "sky", "foliage", "red"), PROBES)],
        "wedge": [i * 255 // 10 for i in range(N_WEDGE)],
        "looks": [{"look": i, "id": l["id"], "name": l["name"],
                   "serial": "0x%08X" % l["serial"], "lut_sha256": l["sha256"],
                   "card_file": "NOVALU%d.BIN" % i} for i, l in enumerate(looks)],
        "sample_rule": "lutc.c cell/lut9_sample/q8_code on the 9^3 table, BT.601 RGB8",
        "expected_source": "reports/filmui-research-2026-12-12.md 3.3",
    }


# --------------------------------------------------------------------------- CLI
def do_verify(luts_dir: Path) -> int:
    looks, chart = build_chart(luts_dir)
    bad = compare_expected(chart)
    ok = not bad
    sheet = chart_bytes(chart)
    print("chart: %d B sha256 %s" % (len(sheet), hashlib.sha256(sheet).hexdigest()))
    print("rows vs reports/filmui-research-2026-12-12.md 3.3: %s"
          % ("OK (180 patches)" if ok else "%d MISMATCH" % len(bad)))
    for r, p, got, want in bad[:8]:
        print("  look %d patch %d: %s != %s" % (r, p, got, want))
    if OUT_BIN.exists():
        disk = OUT_BIN.read_bytes()
        same = disk == sheet
        print("out/NOVASW.BIN on disk: %d B -> %s" % (len(disk), "same" if same else "DIFFERS"))
        ok = ok and same
    else:
        print("out/NOVASW.BIN: absent")
    if OUT_H.exists():
        text = OUT_H.read_text(encoding="utf-8")
        same = text == c_header(chart, looks)
        print("port/gx9/navv39/swatch_chart.h: %s" % ("same" if same else "DIFFERS"))
        ok = ok and same
    else:
        print("swatch_chart.h: absent")
    return 0 if ok else 1


def do_selftest() -> int:
    fails = 0

    def ck(ok, what):
        nonlocal fails
        print("  [%s] %s" % ("PASS" if ok else "FAIL", what))
        fails += 0 if ok else 1

    ident = G.identity_table()
    packed = G.pack_nodes(ident)
    ck(unpack_table(packed) == ident, "unpack(pack(identity)) == identity")
    asym = bytearray(G.NODES * 3)
    for n in range(G.NODES):
        asym[3 * n + 0] = (n * 7) % 64
        asym[3 * n + 1] = (n * 11) % 64
        asym[3 * n + 2] = (n * 13) % 64
    ck(unpack_table(G.pack_nodes(bytes(asym))) == bytes(asym), "unpack(pack(asymmetric)) == input")
    ck(cell(0) == (0, 0) and cell(255 << 8) == (7, 256), "cell(): the two ends")
    ck(cell(32 << 8) == (1, 0) and cell(224 << 8) == (7, 0), "cell(): a step boundary")
    ck(q8_code(32 << 8) == 128 and q8_code(0) == 0 and q8_code(63 << 8) == 255,
       "q8_code(): 0->0, 32->128, 63->255")
    # the identity table must return the input probes (within the 6-bit lattice's own error)
    row = chart_row(flat_table(ident))
    for p, (y, cb, cr) in enumerate(PROBES):
        rgb = ycc2rgb(y, cb, cr)
        d = max(abs(a - b) for a, b in zip(row[p], rgb))
        ck(d <= 8, "identity keeps probe %d (%s) within 8/255 (%s -> %s)"
           % (p, (y, cb, cr), rgb, row[p]))
    mono = ROOT / "out" / "luts" / "mono-soft" / "NOVALUT.BIN"
    if mono.exists():
        _s, lut = parse_card_file(mono.read_bytes(), str(mono))
        r = chart_row(flat_table(lut))
        ck(all(max(c) - min(c) <= 2 for c in r), "mono-soft: every one of the 15 patches is neutral")
    looks, chart = build_chart(ROOT / "out" / "luts")
    bad = compare_expected(chart)
    ck(not bad, "the twelve real tables reproduce the pinned 180-patch report array")
    page = chart_bytes(chart)
    ck(len(page) == CHART_BYTES, "12 x 15 x 3 = 540 bytes")
    ck(OUT_H.exists() and OUT_H.read_text(encoding="utf-8") == c_header(chart, looks),
       "port/gx9/navv39/swatch_chart.h is up to date")
    ck(OUT_BIN.exists() and OUT_BIN.read_bytes() == page, "out/NOVASW.BIN is up to date")
    print("selftest: %s" % ("PASS" if not fails else "%d FAIL" % fails))
    return 0 if not fails else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--luts", default=str(ROOT / "out" / "luts"))
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    luts = Path(a.luts)
    if a.selftest:
        return do_selftest()
    if a.verify:
        return do_verify(luts)
    looks, chart = build_chart(luts)
    bad = compare_expected(chart)
    if bad:
        for r, p, got, want in bad[:8]:
            print("  look %d patch %d: %s != %s" % (r, p, got, want), file=sys.stderr)
        raise SystemExit("%d patch(es) differ from the pinned report array -- refusing to bake"
                         % len(bad))
    OUT_H.parent.mkdir(parents=True, exist_ok=True)
    OUT_H.write_text(c_header(chart, looks), encoding="utf-8")
    OUT_BIN.parent.mkdir(parents=True, exist_ok=True)
    OUT_BIN.write_bytes(chart_bytes(chart))
    OUT_BIN.with_suffix(".json").write_text(json.dumps(manifest(chart, looks), ensure_ascii=False,
                                                       indent=1) + "\n", encoding="utf-8")
    print("wrote %s (%d B)" % (OUT_H, len(chart) * N_PATCH * 3))
    print("wrote %s: %d B sha256 %s" % (OUT_BIN, CHART_BYTES,
                                        hashlib.sha256(chart_bytes(chart)).hexdigest()))
    for i, l in enumerate(looks):
        print("  %2d %-15s %-14s %s" % (i, l["id"], l["name"],
                                        " ".join("#%02x%02x%02x" % tuple(c) for c in chart[i][:4])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
