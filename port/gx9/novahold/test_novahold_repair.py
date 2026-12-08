#!/usr/bin/env python3
"""test_novahold_repair.py -- prove that REPAIR=1 puts a damaged frozen frame back.

    python port/gx9/novahold/test_novahold_repair.py

The risk this covers
--------------------
`reports/nova-hold.md` names it as the biggest remaining risk of the L3 payload: the freeze stops the
firmware's *exchange*, but nothing stops another writer (the GUI task, or a plane we do not own) from
scribbling into the scan-out buffer we froze.  Before this, the payload only *measured* that
(`intact=ok/n`); a damaged frame stayed damaged until the periodic RERENDER tick -- or forever, with
the default RERENDER=0.

REPAIR=1 (default) re-composes the page on the first sampled exchange that finds it damaged, so the
cost is paid only when something actually wrote, not on every frame (that is what RERENDER=1 would
cost: ~25 ms per exchange).

The test
--------
  1. run the payload, let it compose the page                 -> snapshot "pristine"
  2. scribble 4 KiB into the frozen buffer                    -> the frame is now wrong
  3. drive exchanges until the payload's sample tick fires    -> repair must happen
  4. the buffer must be byte-identical to "pristine" again    -> proof it was put back
  5. the final log must say repairs>=1                        -> proof it was *our* repair
Negative control: the same run with REPAIR=0 must leave the pixels damaged.
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
import test_novahold_unicorn as H            # noqa: E402

BUFS = (("A", 0x09A2C800), ("B", 0x09DB0800))
SPAN = 480 * 5120
SCRIBBLE = 4096
STRIDE_PX = 1280          # the buffer row is 5120 B = 1280 px; the page occupies the left 720
PAGE_PX = 720
PAGE_ROW_BYTES = PAGE_PX * 4


def page_diff(a: bytes, b: bytes):
    """first (x, y) where the two buffers differ INSIDE the page columns, or None.

    Only x < 720 is ours: compose() writes the 720-px page and deliberately leaves the remaining
    560 px of each scan-out row to whoever put them there.  Comparing those too would fail on
    bytes we never claim.
    """
    for y in range(SPAN // (STRIDE_PX * 4)):
        o = y * STRIDE_PX * 4
        for i in range(PAGE_ROW_BYTES):
            if a[o + i] != b[o + i]:
                return (i // 4, y)
    return None


def kvint(log: bytes, key: str):
    for ln in log.replace(b"\r", b"").split(b"\n"):
        for tok in ln.split(b" "):
            if tok.startswith(key.encode() + b"="):
                v = tok.split(b"=", 1)[1]
                try:
                    return int(v, 0)
                except ValueError:
                    return None
    return None


CFG_KEY = b"a:" + b"\\\\" + b"NOVAHOLD.CFG"


def run(payload, cfg):
    """The payload asks for a:\\NOVAHOLD.CFG (two literal backslashes, like the LOG path); the harness
    plants the single-backslash spelling, so plant it again under the real key -- without this the
    payload silently runs on defaults and the sampling cadence changes."""
    m = H.Machine(payload, cfg)
    m.files[CFG_KEY] = bytearray(cfg)
    m.entry()
    return m


def painted_buffer(m):
    fb, snap = m.fb_after(), m.snap_fb
    for name, addr in BUFS:
        o = addr - H.FB_MAP[0]
        if any(fb[o + i:o + i + 4096] != snap[o + i:o + i + 4096] for i in range(0, SPAN, 4096)):
            return name, addr
    return None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=os.path.join(ROOT, "out", "GX9LDR_NOVAHOLD_ZH.BIN"))
    a = ap.parse_args()
    payload = open(a.bin, "rb").read()
    fails = []

    def ck(ok, what, detail=""):
        print(("  [PASS] " if ok else "  [FAIL] ") + what + (("  (" + detail + ")") if detail else ""))
        if not ok:
            fails.append(what)

    # FRAMES=8 -> the sample tick (frames & 7 == 0) fires on the 8th exchange, and the 9th releases
    # and writes the final log.  HOLD=0/SETTLE=0 keep it deterministic.
    cfg_on = b"FRAMES=8\nHOLD=0\nSETTLE=0\nREPAIR=1\n"
    cfg_off = b"FRAMES=8\nHOLD=0\nSETTLE=0\nREPAIR=0\n"

    print("=== 1. compose, then damage the frozen frame ===")
    m = run(payload, cfg_on)
    ck(m.error is None, "entry ran without fault", m.error or "")
    name, addr = painted_buffer(m)
    ck(addr is not None, "the payload painted a page", f"{name} 0x{addr:08X}" if addr else "none")
    if addr is None:
        return 1
    o = addr - H.FB_MAP[0]
    pristine = m.fb_after()[o:o + SPAN]

    # scribble: a recognisable pattern that is definitely not the page
    m.uc.mem_write(addr, bytes([0xA5]) * SCRIBBLE)
    damaged = m.fb_after()[o:o + SPAN]
    ck(damaged != pristine, "the frame is really damaged before the repair", f"{SCRIBBLE} bytes")

    print("\n=== 2. drive the sample tick -> REPAIR must restore it ===")
    for _ in range(8):
        m.wrapper()
    after = m.fb_after()[o:o + SPAN]
    d = page_diff(after, pristine)
    ck(d is None, "REPAIR=1 restored the frozen frame inside the page",
       "page columns 0..719 identical to the pristine render" if d is None
       else f"first difference at ({d[0]},{d[1]})")

    print("\n=== 3. the log must attribute the repair to us ===")
    m.wrapper()                                  # 9th exchange: frames > cfg.frames -> release + log
    log = m.log()
    n = kvint(log, "repairs")
    ck(n is not None and n >= 1, "final log says repairs>=1", f"repairs={n}")
    print("        " + " ".join(t.decode() for t in log.split() if t.startswith((b"frames=", b"suppressed=", b"intact=", b"repairs="))))

    print("\n=== 4. negative control: REPAIR=0 must leave the damage ===")
    m2 = run(payload, cfg_off)
    ck(m2.error is None, "control ran without fault", m2.error or "")
    name2, addr2 = painted_buffer(m2)
    ck(addr2 == addr, "the control paints the same buffer", f"0x{addr2:08X}" if addr2 else "none")
    if addr2 is not None:
        o2 = addr2 - H.FB_MAP[0]
        m2.uc.mem_write(addr2, bytes([0xA5]) * SCRIBBLE)
        for _ in range(8):
            m2.wrapper()
        still = m2.fb_after()[o2:o2 + SCRIBBLE]
        ck(still == bytes([0xA5]) * SCRIBBLE, "REPAIR=0 leaves the scribble in place (the control is real)")
        m2.wrapper()
        n2 = kvint(m2.log(), "repairs")
        ck(n2 == 0, "REPAIR=0 never counts a repair", f"repairs={n2}")


    print("\n=== 5. band-level repair touches ONLY the damaged band ===")
    m5 = run(payload, b"FRAMES=8\nHOLD=0\nSETTLE=0\nREPAIR=1\n")
    o5 = 0x09DB0800 - H.FB_MAP[0]
    before = bytes(m5.fb_after()[o5:o5 + SPAN])
    # scribble inside band 5 only (band = 48 rows): rows 240..287, columns 0..63
    band5_off = o5 + 240 * 5120
    m5.uc.mem_write(0x09DB0800 + 240 * 5120, bytes([0xA5]) * (64 * 4 * 48))
    for _ in range(9):
        m5.wrapper()
    after5 = bytes(m5.fb_after()[o5:o5 + SPAN])
    d = page_diff(after5, before)
    ck(d is None, "the damaged band was restored", "" if d is None else f"still bad at ({d[0]},{d[1]})")
    log5 = m5.log()
    nb = kvint(log5, "rep_bands")
    ck(nb == 1, "and exactly ONE band was re-composed", f"rep_bands={nb}")
    nr = kvint(log5, "repairs")
    ck(nr == 1, "one repair event", f"repairs={nr}")
    print()
    if fails:
        print(f"FAIL ({len(fails)})")
        for f in fails:
            print("  - " + f)
        return 1
    print("PASS -- a damaged frozen frame is put back on the next sample tick, and only then")
    return 0


if __name__ == "__main__":
    sys.exit(main())
