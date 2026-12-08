#!/usr/bin/env python3
"""make_page_pngs.py -- render what the payload itself puts on the GX9 panel, one PNG per page.

Why: the unicorn harness runs the REAL payload image (out/GX9LDR_NAVV3.BIN) and the payload paints
the front buffer with its own renderer, so a dump of that buffer is the screen, not a mock-up.  This
turns each page (English and with out/cjk/NOVALANG.BIN on the card) into a PNG so a human can check
the layout before a flight: the title, the four visible rows, the scroll on page 1, the card, the
key hints, and the accent colour of the selected row.

    python port/gx9/navv3/make_page_pngs.py [--bin out/GX9LDR_NAVV3.BIN] [--out DIR]

exit 0 = every page rendered (PIL missing => PNGs are skipped, the payload runs are still checked).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "novanav"))
import test_novanav_keys as T                             # noqa: E402

H = T.H
FRAME = T.FRAME
PACK = ROOT / "out" / "cjk" / "NOVALANG.BIN"
TITLES = {0: "Interface", 1: "Image Quality", 2: "Exposure", 3: "Focus"}
STRIDE_B = 1280 * 4          # the scan-out stride the firmware record gives: 1280 px = 5120 B


def osd_to_rgb(words):
    out = bytearray()
    for w in words:
        out += bytes(((w >> 24) & 0xFF, (w >> 16) & 0xFF, (w >> 8) & 0xFF))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "out" / "GX9LDR_NAVV3.BIN"))
    ap.add_argument("--out", default=str(HERE / "out"))
    ap.add_argument("--no-zh", action="store_true")
    args = ap.parse_args()

    payload = Path(args.bin).read_bytes()
    if payload[:4] != b"GXLD":
        raise SystemExit("not a GXLD payload: " + args.bin)
    pack = PACK.read_bytes() if PACK.exists() and not args.no_zh else None
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)

    try:
        from PIL import Image
    except ImportError:
        Image = None
        print("PIL not available -- only running the payloads, no PNGs")

    try:
        T.SYMS = T.load_syms(HERE / "out" / "navanav.readelf.txt")
    except OSError:
        T.SYMS = {}

    for zh in ((False, True) if pack else (False,)):
        for page in range(4):
            kind = "zh" if zh else "en"
            # page 1 opens on its fifth row in the second picture, so the scroll is visible too
            sel = 4 if (page == 1 and zh) else 0
            cfg = T.cfgtxt(PAGE=page, SEL=sel, FRAMES=2)
            m = T.machine(payload, cfg)
            if zh:
                m.files[b"a:\\NOVALANG.BIN"] = bytearray(pack)
            T.write_key(m, 0)
            m.entry()
            if m.error:
                raise SystemExit(f"page {page} ({kind}) faulted: {m.error}")
            # the panel's stride is 1280 px (5120 B) while the page is 720 px wide: read row by row
            words = []
            for y in range(H.SCR_H):
                row = m.rd(H.FB_A + y * STRIDE_B, H.SCR_W * 4)
                words.extend(int.from_bytes(row[x:x + 4], "little") for x in range(0, H.SCR_W * 4, 4))
            name = outdir / f"navv3-page{page}-{kind}.png"
            if Image is not None:
                img = Image.frombytes("RGB", (H.SCR_W, H.SCR_H), bytes(osd_to_rgb(words)))
                img.save(name)
            print(f"page {page} {kind:2s}  sel={sel}  ui={TITLES[page]!r}  -> {name}")

    # one accent picture: page 0, row 3 (Accent colour) selected, ACCENT=1 (Leica red) on the card.
    # It is the same page as navv3-page0-zh.png except for the accent colour, which is what P4
    # measures: the rail/values/icon/highlight recolour and nothing else moves.
    cfg = T.cfgtxt(PAGE=0, SEL=3, VAL3=1, FRAMES=2)
    m = T.machine(payload, cfg)
    if pack is not None:
        m.files[b"a:\\NOVALANG.BIN"] = bytearray(pack)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit(f"accent picture faulted: {m.error}")
    words = []
    for y in range(H.SCR_H):
        row = m.rd(H.FB_A + y * STRIDE_B, H.SCR_W * 4)
        words.extend(int.from_bytes(row[x:x + 4], "little") for x in range(0, H.SCR_W * 4, 4))
    name = outdir / "navv3-page0-accent1-zh.png"
    if Image is not None:
        Image.frombytes("RGB", (H.SCR_W, H.SCR_H), bytes(osd_to_rgb(words))).save(name)
    print(f"page 0 sel=3 ACCENT=1 (Leica red)  -> {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
