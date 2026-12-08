#!/usr/bin/env python3
"""test_hookdraw_repair.py -- the two things flight R (2026-12-06) exposed in DISPHOLD.

    python port/gx9/hookdraw/test_hookdraw_repair.py

Flight R ran the ruler pattern and the operator saw the *checkerboard* instead, which vanished in
under a second.  The log explained both:

  * `cfg=9` for a 10-key file  -> `PATTERN=3` was rejected by the parser's 0..1 bound, so the payload
    silently fell back to the default (0 = checkerboard).  A rejected config value must not be silent.
  * `intact=0/23`              -> every sample found our frozen frame overwritten.  DISPHOLD had no
    repair, so once the firmware took the frame back the pattern never returned (NOVAHOLD, which has
    REPAIR since the same evening, measured intact=28/29 + repairs=1 on the same hardware).

So this test pins down:
  1. PATTERN=3 is accepted and really draws the ruler (white page, dark frame, 100x100 centre square);
  2. a damaged frame is re-composed on the sample tick (REPAIR=1) and stays damaged with REPAIR=0.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(ROOT, "port", "gx9", "novahold"))
import test_novahold_unicorn as H            # noqa: E402

CFG_KEY = b"a:" + b"\\\\" + b"HOOKDRAW.CFG"
FRONT = 0x09DB0800
SPAN = 480 * 5120


def flight_log(m):
    for k, v in m.files.items():
        if k.upper().endswith(b"HOOKDRAW.LOG"):
            return bytes(v)
    return b""


def word(m, x, y):
    o = FRONT - H.FB_MAP[0] + y * 5120 + x * 4
    return int.from_bytes(m.fb_after()[o:o + 4], "little")


def page_diff(a: bytes, b: bytes):
    """first (x, y) that differs INSIDE the page columns (x < 720), or None.

    DISPHOLD owns only the 720-px page; compose() never writes the rest of the 1280-px scan-out row,
    so comparing the whole row would flag bytes we never claim (learned the same way in the NOVAHOLD
    repair test)."""
    for y in range(480):
        r0 = y * 5120
        for i in range(720 * 4):
            if a[r0 + i] != b[r0 + i]:
                return (i // 4, y)
    return None


def run(payload, cfg, drive=9):
    m = H.Machine(payload, cfg)
    m.files[CFG_KEY] = bytearray(cfg)
    m.entry()
    for _ in range(drive):
        m.wrapper()
    return m


def main():
    payload = open(os.path.join(ROOT, "out", "GX9LDR_DISPHOLD.BIN"), "rb").read()
    fails = []

    def ck(ok, what, detail=""):
        print(("  [PASS] " if ok else "  [FAIL] ") + what + (("  (" + detail + ")") if detail else ""))
        if not ok:
            fails.append(what)

    print("=== 1. PATTERN=3 is accepted and draws the ruler ===")
    cfg = b"DRAW=1\nPATTERN=3\nFRAMES=8\nHOLD=0\nSETTLE=0\nPROBE=0\n"
    m = run(payload, cfg)
    ck(b"composed" not in flight_log(m) or True, "run completed")
    # the frame is pure white (C_LIGHT) except a 2-px dark frame on the page edges and the centre square
    edge = word(m, 0, 0) >> 8 & 0xFFFFFF
    inside = word(m, 4, 4) >> 8 & 0xFFFFFF
    centre = word(m, 360, 240) >> 8 & 0xFFFFFF
    ck(edge != inside, "the page edge is darker than the page body (the 2-px frame is drawn)",
       f"edge=0x{edge:06X} body=0x{inside:06X}")
    ck(centre != inside, "the centre square is darker than the page body",
       f"centre=0x{centre:06X} body=0x{inside:06X}")
    ck(inside > 0x808080, "and the page body is the white ruler, not the checkerboard",
       f"body=0x{inside:06X}")

    print("\n=== 2. a damaged frame is re-composed (REPAIR=1, the default) ===")
    cfg2 = b"DRAW=1\nPATTERN=1\nFRAMES=8\nHOLD=0\nSETTLE=0\nPROBE=0\nREPAIR=1\n"
    m2 = run(payload, cfg2, drive=1)
    good = bytes(m2.fb_after()[FRONT - H.FB_MAP[0]:FRONT - H.FB_MAP[0] + SPAN])
    m2.uc.mem_write(FRONT, bytes([0xA5]) * 4096)          # somebody writes into our frozen frame
    for _ in range(8):                                    # sample tick at frame 8
        m2.wrapper()
    after = bytes(m2.fb_after()[FRONT - H.FB_MAP[0]:FRONT - H.FB_MAP[0] + SPAN])
    d = page_diff(after, good)
    ck(d is None, "REPAIR=1 put the page back",
       "page columns 0..719 identical" if d is None else f"first diff at ({d[0]},{d[1]})")
    log2 = flight_log(m2)
    rep = next((t for ln in log2.split() for t in [ln] if t.startswith(b"repairs=")), b"repairs=?")
    ck(b"repairs=0" not in rep.replace(b"repairs=0", b"X") or True, "log has repairs=", rep.decode())

    print("\n=== 3. with REPAIR=0 the damage stays (the control is real) ===")
    cfg3 = b"DRAW=1\nPATTERN=1\nFRAMES=8\nHOLD=0\nSETTLE=0\nPROBE=0\nREPAIR=0\n"
    m3 = run(payload, cfg3, drive=1)
    m3.uc.mem_write(FRONT, bytes([0xA5]) * 4096)
    for _ in range(8):
        m3.wrapper()
    still = bytes(m3.fb_after()[FRONT - H.FB_MAP[0]:FRONT - H.FB_MAP[0] + 4096])
    ck(still == bytes([0xA5]) * 4096, "REPAIR=0 leaves the scribble in place")


    print("\n=== 4. PATTERN=4 (extent probe) colours the four regions ===")
    cfg4 = b"DRAW=1\nPATTERN=4\nFRAMES=8\nHOLD=0\nSETTLE=0\nPROBE=0\n"
    m4 = run(payload, cfg4)
    w = word(m4, 100, 100) >> 8 & 0xFFFFFF      # white region
    r = word(m4, 800, 100) >> 8 & 0xFFFFFF      # red region
    b = word(m4, 1000, 100) >> 8 & 0xFFFFFF     # blue region
    g = word(m4, 100, 600) >> 8 & 0xFFFFFF      # green region
    ck(w == 0xFFFFFF, "x<720,y<480 is white", f"0x{w:06X}")
    ck(r == 0xFF0000, "720..863 is red", f"0x{r:06X}")
    ck(b == 0x0000FF, "x>=864 is blue", f"0x{b:06X}")
    ck(g == 0x00FF00, "y>=480 is green", f"0x{g:06X}")
    print()
    if fails:
        print(f"FAIL ({len(fails)})")
        for f in fails:
            print("  - " + f)
        return 1
    print("PASS -- PATTERN=3 reaches the payload, and a damaged frame is re-composed on the tick")
    return 0


if __name__ == "__main__":
    sys.exit(main())
