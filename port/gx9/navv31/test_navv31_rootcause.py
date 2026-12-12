#!/usr/bin/env python3
"""test_navv31_rootcause.py -- the NEGATIVE CONTROL: the released navv28 BIN next to navv31.

This suite is the evidence for reports/navv31-2026-12-12.md 2 ("why Fn2 was dead").  It runs the
SAME card profile and the SAME operator action against both images and asserts the difference:

  R1  with the scanned buffer shaped like a LIVE CAMERA FRAME (alpha byte not 0x00/0xFF), a tap
      that navv28 SWALLOWS (state stays pass, awaybad grows, nothing composed) opens the menu on
      navv31, which records the heuristic's verdict in awaypix= and composes anyway.
  R2  a tap seen as exactly ONE press sample: navv28 stays in pass (it needs the RELEASE sample
      too, and it acts only on that one); navv31 opens the menu.
  R3  a release sample with no press: BOTH do nothing (the control -- the fix is not "any key
      activity toggles").
  R4  after 300 pass-through exchanges with no log_periodic() call: navv28's card still says
       when=install / apass=0 (the flight is invisible), navv31's says when=final / apass>0
       (AWAYLOG=1 rewrites the summary from the pass branch).
  R5  the counter that WOULD have told the operator something on navv28: awaysw= grows even though
      the menu never appeared -- the two facts together are the diagnosis.

usage: python port/gx9/navv31/test_navv31_rootcause.py \
           --bin28 out/GX9LDR_NAVV28.BIN --nm28 port/gx9/navv28/out/navanav.nm.txt \
           --bin31 port/gx9/navv31/out/navv31.sealed.bin --nm31 port/gx9/navv31/out/navanav.nm.txt
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv31_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402

PASSES, FAILS = [], []
LUT_PATH = b"a:\\NOVALUT.BIN"
BUS_BIT = 0x10000000


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def card_cfg(**kw):
    base = dict(FRAMES=6000, HOLD=0, DRAW=1, PROBE=0, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=9, SEL=0,
                EXITWATCH=0, AWAY=1, LUTHOOK=1, LUTSTR=4)
    base.update(kw)
    return T.keyed_cfg(**base).replace(b"KEY_BACK=0x80", b"KEY_BACK=0x480")


class Flight:
    """one payload + one CFG + the card files, with the harness's own symbol table per image."""

    def __init__(self, tag, blob, cfg, nm, lut):
        self.tag = tag
        self.blob = blob
        self.cfg = cfg
        self.syms = H.load_syms(str(nm))
        self.m = H.Machine(blob, cfg)
        self.m.files[LUT_PATH] = bytearray(lut)
        T.write_key(self.m, 0)
        self.m.start_audit()
        self.m.entry()
        if self.m.error:
            raise SystemExit("%s entry faulted: %s" % (tag, self.m.error))
        self.lut = lut

    def tok(self, k):
        return H.tok(self.m, k)

    def live(self):
        H.call(self.m, self.syms, "log_periodic")
        return self

    def wrapper(self):
        self.m.wrapper()

    def tap(self, word=0x480):
        T.write_key(self.m, word)
        self.m.wrapper()
        T.write_key(self.m, 0)
        self.m.wrapper()

    def front(self):
        rec = int(self.tok("rec"), 16)
        idx = self.m.u16(rec + 0x0E)
        a = self.m.u32(rec + 0x10) & ~BUS_BIT
        b = self.m.u32(rec + 0x14) & ~BUS_BIT
        return (a if idx == 1 else b), (b if idx == 1 else a), self.m.u16(rec + 0x0C)

    def paint_live(self):
        front, back, stride = self.front()
        n = (stride // 4) * 720
        buf = bytearray(4 * n)
        for i in range(n):
            struct.pack_into("<I", buf, 4 * i, 0xFF000000 | ((i * 2654435761) & 0x00FFFFFF))
        for base in (front, back):
            self.m.uc.mem_write(base, bytes(buf))
        return front, stride


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin28", default=str(ROOT / "out" / "GX9LDR_NAVV28.BIN"))
    ap.add_argument("--nm28", default=str(ROOT / "port" / "gx9" / "navv28" / "out" / "navanav.nm.txt"))
    ap.add_argument("--bin31", default=str(HERE / "out" / "navv31.sealed.bin"))
    ap.add_argument("--nm31", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    b28, b31 = Path(a.bin28).read_bytes(), Path(a.bin31).read_bytes()
    lut = (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()
    nm28, nm31 = Path(a.nm28), Path(a.nm31)
    ck(nm28.exists() and nm31.exists(), "both symbol tables are present (per-binary addresses)",
       "%s / %s" % (nm28.name, nm31.name))
    ck(len(lut) == 2948, "the inverted NOVALUT.BIN is present", len(lut))

    # =====================================================================================
    print("\nR1 a LIVE-FRAME shaped scan-out buffer: navv28 swallows the tap, navv31 opens the menu")
    f28 = Flight("navv28", b28, card_cfg(), nm28, lut)
    f31 = Flight("navv31", b31, card_cfg(), nm31, lut)
    for f, other in ((f28, f31), (f31, f28)):
        front, stride = f.paint_live()
        g = H.call(f.m, f.syms, "front_looks_like_pixels", front, stride)
        ck(g != 0, "%s: the install-time heuristic refuses this buffer" % f.tag, "0x%02X" % g)
        f.tap()
        for _ in range(35):
            f.wrapper()
        f.live()
        state = f.tok("awaystate")
        if f.tag == "navv28":
            ck(state == "pass", "R1 navv28: the tap left the flight in pass (no menu)",
               state)
            ck(f.tok("awaybad") not in (None, "0"),
               "R1 navv28: awaybad= counts the swallowed composition", f.tok("awaybad"))
            ck(f.tok("composed") in (None, "0"), "R1 navv28: nothing was ever composed",
               f.tok("composed"))
        else:
            ck(state == "menu", "R1 navv31: the tap STILL opens the menu", state)
            ck(f.tok("awaypix") not in (None, "0x00"),
               "R1 navv31: awaypix= records the heuristic's verdict", f.tok("awaypix"))
            ck(f.tok("awaybad") in (None, "0"), "R1 navv31: awaybad=0 (nothing swallowed)",
               f.tok("awaybad"))
            ck(f.tok("composed") == "1", "R1 navv31: one composition happened", f.tok("composed"))

    # =====================================================================================
    print("\nR2 one PRESS sample, no release yet: navv28 stays pass, navv31 opens the menu")
    g28 = Flight("navv28", b28, card_cfg(), nm28, lut)
    g31 = Flight("navv31", b31, card_cfg(), nm31, lut)
    for g in (g28, g31):
        T.write_key(g.m, 0x480)
        g.wrapper()
        g.live()
        if g.tag == "navv28":
            ck(g.tok("awaystate") == "pass",
               "R2 navv28: one press sample is not an event (it acts on the release)",
               g.tok("awaystate"))
            ck(g.tok("awaysw") == "0", "R2 navv28: awaysw=0 -- nothing happened yet")
        else:
            ck(g.tok("awaystate") == "menu",
               "R2 navv31: the press sample alone is the tap", g.tok("awaystate"))
            ck(g.tok("awaytap") == "1", "R2 navv31: awaytap=1")

    print("\nR2b the same two machines, after the release sample arrives")
    for g in (g28, g31):
        T.write_key(g.m, 0)
        g.wrapper()
        g.live()
    ck(g28.tok("awaystate") == "menu",
       "R2b navv28: the release is what finally opened the menu (one sample too late)",
       g28.tok("awaystate"))
    ck(g31.tok("awaystate") == "menu" and g31.tok("awaytap") == "1",
       "R2b navv31: the release changed nothing (the toggle already happened)",
       g31.tok("awaytap"))

    # =====================================================================================
    print("\nR3 control: a release sample with no press does nothing on EITHER image")
    h28 = Flight("navv28", b28, card_cfg(), nm28, lut)
    h31 = Flight("navv31", b31, card_cfg(), nm31, lut)
    for h in (h28, h31):
        T.write_key(h.m, 0)
        h.wrapper()
        h.live()
        ck(h.tok("awaystate") == "pass", "%s: still pass after a lone low sample" % h.tag,
           h.tok("awaystate"))

    # =====================================================================================
    print("\nR4 observability: 300 pass-through exchanges, no external log write")
    p28 = Flight("navv28", b28, card_cfg(), nm28, lut)
    p31 = Flight("navv31", b31, card_cfg(), nm31, lut)
    for p in (p28, p31):
        for _ in range(300):
            p.wrapper()
        txt = p.m.logtext()
        first = txt.splitlines()[0] if txt else ""
        if p.tag == "navv28":
            ck("when=install" in txt, "R4 navv28: the card still says when=install (blind)")
            ck(p.tok("apass") in (None, "0"),
               "R4 navv28: apass= is still the install-time 0", p.tok("apass"))
        else:
            ck("when=final" in txt, "R4 navv31: the pass branch rewrote the summary (when=final)",
               first[:48])
            ck(p.tok("apass") not in (None, "0"),
               "R4 navv31: and apass= is a live number", p.tok("apass"))
            ck(p.tok("keyreads") not in (None, "0"),
               "R4 navv31: keyreads= proves the hook polled the key word", p.tok("keyreads"))

    # =====================================================================================
    print("\nR5 the counters that WOULD have told the operator: navv28 toggles the switch counter "
          "and shows nothing")
    q28 = Flight("navv28", b28, card_cfg(), nm28, lut)
    q28.paint_live()
    q28.tap()
    for _ in range(35):
        q28.wrapper()
    q28.live()
    ck(q28.tok("awaysw") not in (None, "0"),
       "R5 navv28: awaysw= grew (the key WAS decoded)", q28.tok("awaysw"))
    ck(q28.tok("awaystate") == "pass",
       "R5 navv28: but the screen never changed hands -> the two facts ARE the diagnosis")
    ck(q28.tok("awayent") in (None, "0"),
       "R5 navv28: awayent= stayed 0 (no composition)", q28.tok("awayent"))

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        return 1
    print("PASS -- %d checks: the two navv28 defects (the install-time pixel heuristic and the "
          "release-triggered two-sample protocol) are reproduced on the navv28 BIN and are gone on "
          "navv31, and the pass flight is no longer invisible on the card." % len(PASSES))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
