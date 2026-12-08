#!/usr/bin/env python3
"""test_novahold_zh_oracle.py -- pixel-exact comparison: the payload's framebuffer vs the independent
Chinese page oracle.

    python port/gx9/novahold/test_novahold_zh_oracle.py

This closes the gap left by test_novahold_zh_diff.py.  The differential test proves the language pack
*changes* the picture; this one proves it changes it to exactly the right pixels.

The oracle (port/gx9/nova_ui/ui_oracle_zh.py) is the same independent re-implementation of gfx.c the
English page is verified against, with the card pack merged in and tr() applied at the two text
chokepoints -- so a wrong glyph, a wrong advance, or a wrong translation shows up as a pixel diff.
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "port", "gx9", "nova_ui"))

import test_novahold_unicorn as H            # noqa: E402
import ui_oracle_zh as Z                     # noqa: E402

PACK = os.path.join(ROOT, "out", "cjk", "NOVALANG.BIN")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zh", default=os.path.join(ROOT, "out", "GX9LDR_NOVAHOLD_ZH.BIN"))
    ap.add_argument("--pack", default=PACK)
    ap.add_argument("--png", default=os.path.join(ROOT, "out", "cjk", "oracle-zh.png"))
    a = ap.parse_args()

    fails = []

    def ck(ok, what, detail=""):
        print(("  [PASS] " if ok else "  [FAIL] ") + what + (("  (" + detail + ")") if detail else ""))
        if not ok:
            fails.append(what)

    print("=== 1. build the independent Chinese oracle ===")
    rows, info = Z.render_zh(a.pack)
    print(f"        glyphs from the pack : {info['glyphs_added']}")
    print(f"        strings translated   : {info['strings_translated']}")
    print(f"        text calls / glyphs  : {info['text_calls']} / {info['glyph_draws']}")
    ck(len(rows) == H.SCR_H if hasattr(H, "SCR_H") else len(rows) == 480, "oracle produced 480 rows",
       str(len(rows)))

    print("\n=== 2. run the payload with the same card file ===")
    pack = open(a.pack, "rb").read()
    m = H.Machine(open(a.zh, "rb").read(), None)
    m.files[b"a:\\NOVALANG.BIN"] = bytearray(pack)
    m.entry()
    ck(m.error is None, "entry ran without fault", m.error or "")

    print("\n=== 3. compare every pixel of the buffer the payload wrote ===")
    fb = m.fb_after()
    snap = m.snap_fb
    # which measured buffer did the payload paint?  (the freeze path writes the recorded FRONT)
    painted = []
    for name, addr in (("A 0x09A2C800", 0x09A2C800), ("B 0x09DB0800", 0x09DB0800)):
        o = addr - H.FB_MAP[0]
        n = sum(1 for i in range(0, 480 * 5120, 4096) if fb[o + i:o + i + 4096] != snap[o + i:o + i + 4096])
        print(f"        {name}: {n} / 90 blocks differ from the pre-run snapshot")
        if n:
            painted.append((name, addr))
    ck(len(painted) >= 1, "the payload painted at least one measured buffer", str([p[0] for p in painted]))

    ok_any = False
    SPAN = 480 * 5120
    for name, addr in painted:
        want = H.expected_fb_patch(snap, addr, rows, 5120)
        o = addr - H.FB_MAP[0]
        # compare ONLY the buffer we painted: the FB map is larger than one page, and the payload is
        # not expected to touch anything outside the scan-out buffer it froze.
        a_bytes, b_bytes = fb[o:o + SPAN], want[o:o + SPAN]
        snap_bytes = snap[o:o + SPAN]
        # Three regions, three different expectations:
        #   x <  720  our page          -> must equal the oracle
        #   720..864  the panel strip   -> must be the page background (U_BG through g_present)
        #   x >= 864  past the plane    -> must be untouched (still the pre-run snapshot)
        ROW = 5120
        PAGE_B = 720 * 4
        PAD_B = 864 * 4
        BG = bytes.fromhex("ff131010")           # 0x101013FF little-endian: RR GG BB AA
        bad_page = bad_pad = bad_beyond = None
        for y in range(480):
            r0 = y * ROW
            if bad_page is None:
                i = next((i for i in range(PAGE_B) if a_bytes[r0 + i] != b_bytes[r0 + i]), None)
                if i is not None:
                    bad_page = (i // 4, y, a_bytes[r0 + i], b_bytes[r0 + i])
            if bad_pad is None:
                # PANELW=864 (default): 720..863 is the page background, written as 32-bit pixels, so
                # step by 4 -- a byte-sliding window "matches" at unaligned offsets and lies.
                i = next((i for i in range(PAGE_B, PAD_B, 4) if a_bytes[r0 + i:r0 + i + 4] != BG), None)
                if i is not None:
                    bad_pad = (i // 4, y, a_bytes[r0 + i])
            if bad_beyond is None:
                i = next((i for i in range(PAD_B, ROW) if a_bytes[r0 + i] != snap_bytes[r0 + i]), None)
                if i is not None:
                    bad_beyond = (i // 4, y)
        if bad_page is None and bad_pad is None and bad_beyond is None:
            ck(True, f"{name}: page == oracle, strip == page background, nothing else touched",
               "720x480 = 345,600 px identical; 720..863 filled; 864+ untouched")
            ok_any = True
        else:
            if bad_page:
                ck(False, f"{name}: page == oracle",
                   f"first page diff at ({bad_page[0]},{bad_page[1]}): got 0x{bad_page[2]:02X} want 0x{bad_page[3]:02X}")
            else:
                ck(True, f"{name}: page == oracle", "345,600 px identical")
            ck(bad_pad is None, f"{name}: the 720..863 strip is the page background",
               "" if bad_pad is None else f"first off-colour at ({bad_pad[0]},{bad_pad[1]}): 0x{bad_pad[2]:02X}")
            ck(bad_beyond is None, f"{name}: nothing past x=864 was touched",
               "" if bad_beyond is None else f"first stray write at ({bad_beyond[0]},{bad_beyond[1]})")
    ck(ok_any, "at least one painted buffer matched the oracle exactly")

    print("\n=== 4. the same payload WITHOUT the pack must NOT match the Chinese oracle ===")
    m2 = H.Machine(open(a.zh, "rb").read(), None)
    m2.entry()
    fb2 = m2.fb_after()
    differs = False
    for name, addr in painted:
        want = H.expected_fb_patch(m2.snap_fb, addr, rows, 5120)
        if H.first_diff(fb2, want, H.FB_MAP[0]) is not None:
            differs = True
    ck(differs, "English fallback does not match the Chinese oracle (the oracle is not vacuous)")

    print()
    if fails:
        print(f"FAIL ({len(fails)})")
        return 1
    print("PASS -- the payload renders exactly the pixels the independent Chinese oracle predicts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
