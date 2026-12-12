#!/usr/bin/env python3
"""test_navv37_rootcause.py -- THE NEGATIVE CONTROL: the released navv31 BIN next to navv37.

This suite is the evidence for reports/navv37-2026-12-12.md 2 ("why 'keys=0' was misread").  It
runs the SAME card profile and the SAME operator action against both images and asserts the
difference:

  R1  THE CARD'S CASE -- a press that exists only BETWEEN two swaps:
        navv31: stays pass, keys=0, nothing suppressed        (the card log of 2026-12-12)
        navv37: opens the menu, awaytap=1, keys=1
  R2  THE POLL IS NOT MISSING IN NAVV31 -- counting the loads of 0x062191A8 over 100 exchanges
      gives 100 in BOTH images.  "The pass branch does not poll the key" is therefore FALSE:
      navv31 reads the word once per exchange, and so does navv37.  What changed is WHEN the
      press is looked for, not whether the word is read.
  R3  navv31's detector is ALIVE when the press survives to the swap (press sample in the same
      exchange opens the menu): the failure on the card was the SAMPLING, not the detector.
  R4  keys= is not the poll counter in navv31: a tap that DID open its menu still leaves keys=0;
      navv37 says keys=1 for the same press.
  R5  navv31 has no sampler at all (awaykp=/awaykptask=/awaypoll=/awayhit=/awayedge=/awayfed= are
      absent from its log); navv37 prints every one of them.
  R6  the CONTROL -- an idle flight of 200 exchanges: both suppress NOTHING (suppressed=0,
      passed=200).  Neither image fakes a suppression to make a key appear.

usage: python port/gx9/navv37/test_navv37_rootcause.py \\
           --bin31 out/GX9LDR_NAVV31.BIN --nm31 port/gx9/navv31/out/navanav.nm.txt \\
           --bin34 port/gx9/navv37/out/navv37.sealed.bin --nm34 port/gx9/navv37/out/navanav.nm.txt
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv37_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402

PASSES, FAILS = [], []
LUT_PATH = b"a:\\NOVALUT.BIN"
FN2 = 0x00000480
NAVV31_SHA = "eb515cc6b893462e083189c3845cc799f3762f8140662f7e7692a4156dd20e0b"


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
    def __init__(self, blob, cfg, lut):
        self.m = H.Machine(blob, cfg)
        self.m.files[LUT_PATH] = bytearray(lut)
        T.write_key(self.m, 0)
        self.m.start_audit()
        self.m.entry()
        if self.m.error:
            raise SystemExit("entry faulted: %s" % self.m.error)

    def tok(self, k):
        return H.tok(self.m, k)

    def live(self, syms):
        H.call(self.m, syms, "log_periodic")
        return self

    def wrapper(self, n=1):
        for _ in range(n):
            self.m.wrapper()
        return self

    def press_swapped(self, word=FN2, sampler=None):
        """the operator's press reaches the SWAP sample (navv31's only chance)."""
        T.write_key(self.m, word)
        self.m.wrapper()

    def press_between(self, word=FN2, sampler=None):
        """the card's case: the press lives entirely between two swaps.  With `sampler` given the
        navv37 sampler task takes its sample in the gap; navv31 has no such task."""
        T.write_key(self.m, word)
        if sampler is not None:
            H.call(self.m, sampler, "away_kp_sample")
        T.write_key(self.m, 0)
        self.m.wrapper()

    def release(self):
        T.write_key(self.m, 0)
        self.m.wrapper()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin31", default=str(ROOT / "out" / "GX9LDR_NAVV31.BIN"))
    ap.add_argument("--nm31", default=str(ROOT / "port" / "gx9" / "navv31" / "out" / "navanav.nm.txt"))
    ap.add_argument("--bin34", default=str(HERE / "out" / "navv37.sealed.bin"))
    ap.add_argument("--nm34", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    b31, b34 = Path(a.bin31).read_bytes(), Path(a.bin34).read_bytes()
    s31, s34 = H.load_syms(a.nm31), H.load_syms(a.nm34)
    lut = (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()

    print("\nR0 the two artefacts")
    ck(hashlib.sha256(b31).hexdigest() == NAVV31_SHA,
       "R0: the navv31 BIN is the RELEASED one (sha256 %s)" % NAVV31_SHA[:16])
    ck(len(b34) > 0 and b34 != b31, "R0: navv37 is a different image (%d vs %d B)"
       % (len(b34), len(b31)))
    ck("away_kp_sample" not in s31, "R0: navv31 has no sampler symbol")
    ck("away_kp_sample" in s34, "R0: navv37 does")

    # ---------------------------------------------------------------------------------------
    print("\nR1 THE CARD'S CASE: a press that lives only BETWEEN two swaps")
    f31 = Flight(b31, card_cfg(), lut).wrapper(5)
    f31.press_between()
    f31.live(s31)
    ck(f31.tok("awaystate") == "pass", "R1: navv31 stays in PASS -- the menu never came up",
       f31.tok("awaystate"))
    ck(f31.tok("awaytap") == "0", "R1: navv31 awaytap=0", f31.tok("awaytap"))
    ck(f31.tok("keys") == "0", "R1: navv31 keys=0 -- exactly the card log", f31.tok("keys"))
    ck(f31.tok("suppressed") == "0", "R1: navv31 suppressed=0 (the flag was never absent)")
    ck(f31.tok("awaypoll") is None, "R1: navv31 has no awaypoll= field at all")

    f34 = Flight(b34, card_cfg(), lut).wrapper(5)
    f34.press_between(sampler=s34)
    f34.live(s34)
    ck(f34.tok("awaystate") == "menu", "R1: navv37 opens the MENU on the same press",
       f34.tok("awaystate"))
    ck(f34.tok("awaytap") == "1", "R1: navv37 awaytap=1", f34.tok("awaytap"))
    ck(f34.tok("keys") == "1", "R1: navv37 keys=1 (the press is a decoded key event)",
       f34.tok("keys"))

    # ---------------------------------------------------------------------------------------
    print("\nR2 THE POLL IS NOT MISSING IN NAVV31: both images load the key word once per exchange")
    counts = {}
    for tag, blob, syms in (("navv31", b31, s31), ("navv37", b34, s34)):
        f = Flight(blob, card_cfg(), lut)
        n, _h = T.count_reads(f.m)
        f.wrapper(100)
        counts[tag] = n[0]
        ck(n[0] == 100, "R2: %s loads 0x062191A8 exactly once per exchange (100/100)" % tag, n[0])
    ck(counts["navv31"] == counts["navv37"],
       "R2: the two images read the key word the same number of times", counts)

    print("\nR2b the per-exchange poll counter agrees")
    f31 = Flight(b31, card_cfg(), lut).wrapper(100)
    f31.live(s31)
    f34 = Flight(b34, card_cfg(), lut).wrapper(100)
    f34.live(s34)
    ck(f31.tok("keyreads") == "100", "R2b: navv31 keyreads=100", f31.tok("keyreads"))
    ck(f34.tok("keyreads") == "100", "R2b: navv37 keyreads=100", f34.tok("keyreads"))

    # ---------------------------------------------------------------------------------------
    print("\nR3 navv31's detector is ALIVE when the press survives to the swap")
    f31 = Flight(b31, card_cfg(), lut).wrapper(3)
    f31.press_swapped()                       # the swap itself sees the press
    f31.release()
    f31.live(s31)
    ck(f31.tok("awaystate") == "menu",
       "R3: navv31 DOES open its menu when the press reaches the swap sample",
       f31.tok("awaystate"))
    ck(f31.tok("awaytap") == "1", "R3: awaytap=1", f31.tok("awaytap"))

    print("\nR4 keys= is NOT the poll counter on navv31")
    ck(f31.tok("keys") == "0",
       "R4: after a tap that opened its menu navv31 still prints keys=0", f31.tok("keys"))
    f34 = Flight(b34, card_cfg(), lut).wrapper(3)
    f34.press_swapped()
    f34.release()
    f34.live(s34)
    ck(f34.tok("awaystate") == "menu", "R4: navv37 opens the menu the same way")
    ck(f34.tok("keys") == "1", "R4: navv37 prints keys=1 for the same press", f34.tok("keys"))

    # ---------------------------------------------------------------------------------------
    print("\nR5 the sampler's fields exist only in navv37")
    for tag, f in (("navv31", f31), ("navv37", f34)):
        for k in ("awaykp", "awaykptask", "awaypoll", "awayhit", "awayedge", "awayfed"):
            present = f.tok(k) is not None
            ck(present == (tag == "navv37"),
               "R5: %s=%s on %s" % (k, "present" if present else "ABSENT", tag))
    ck(s34.get("away_kp_task") and s34.get("away_kp_start") and s34.get("away_kp_sample"),
       "R5: navv37 really carries the three sampler functions")
    ck(not any(n.startswith("away_kp") for n in s31),
       "R5: and navv31 carries none of them")

    # ---------------------------------------------------------------------------------------
    print("\nR6 the CONTROL: an idle flight suppresses NOTHING in either image")
    for tag, blob, syms in (("navv31", b31, s31), ("navv37", b34, s34)):
        f = Flight(blob, card_cfg(FRAMES=1, HOLD=0), lut).wrapper(200)
        f.live(syms)
        ck(f.tok("suppressed") == "0" and f.tok("asupp") == "0",
           "R6: %s suppresses nothing over 200 exchanges" % tag,
           "%s/%s" % (f.tok("suppressed"), f.tok("asupp")))
        ck(f.tok("apass") == "200", "R6: %s really passed 200 exchanges" % tag, f.tok("apass"))

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d checks: navv31 (the card's BIN) reads the key word once per exchange and still "
          "misses a press that lives between two swaps, its keys= counter cannot show any AWAY key "
          "event, and navv37 fixes both without faking a single suppression." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
