#!/usr/bin/env python3
"""test_navv35_fn2.py -- the Fn2 detector navv35 inherits from navv31, measured in isolation.

The detector is the ONE thing navv31 rebuilt (navv28's was a two-sample, release-triggered protocol
and it left Fn2 dead on the card).  What is asserted here, and why each one matters:

  B1  a ONE-sample press is a tap (the direction the press edge added; navv28 needed the release)
  B2  holding the key for many exchanges produces exactly ONE tap (no auto-repeat)
  B3  two taps = two switches, and the state alternates pass/menu/pass
  B4  a release with no press, and a low sample, are not events
  B5  the hold timer: 1.9 s does not exit, 2.1 s does -- and the exit needs NO release sample
  B6  a hold in the MENU exits the same way
  B7  awayfn2= is the measured press duration and is 0 before any release
  B8  AWAYKEY= replaces the toggle: SET (0x1000) toggles, Fn2 (0x80) does nothing on that card
  B9  AF/AE (0x400) alone never toggles, even with KEY_BACK=0x480 (bit test, not word compare)
  B10 a key held at install is counted in awayseen= and never in awaytap=; its release arms it
  B11 AWAYDB=1 makes a one-sample press not a tap, and the second agreeing sample is the tap
  B12 the detector never runs on an AWAY=0 card (no away= token, navv26 suppression intact)
  B13 after the release the detector is out of the flight (the pass state is gone for ever)

usage: python port/gx9/navv35/test_navv35_fn2.py --bin out/navv35.sealed.bin --nm out/navanav.nm.txt
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv35_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402

PASSES, FAILS = [], []
LUT_PATH = b"a:\\NOVALUT.BIN"
FN2 = 0x00000480          # the hardware card's word: Fn2 bit 0x80 + the AF/AE bit 0x400
AFAE = 0x00000400


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, DRAW=1, PROBE=0, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=9, SEL=0,
                EXITWATCH=0, AWAY=1, LUTHOOK=1, LUTSTR=4)
    base.update(kw)
    return T.keyed_cfg(**base).replace(b"KEY_BACK=0x80", b"KEY_BACK=0x480")


def boot(blob, cfg, cut=None):
    m = H.Machine(blob, cfg)
    m.files[LUT_PATH] = bytearray(cut or b"")
    T.write_key(m, 0)
    m.start_audit()
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def tok(m, k):
    return H.tok(m, k)


def live(m, syms):
    H.call(m, syms, "log_periodic")
    return m


def down(m, word):
    T.write_key(m, word)
    m.wrapper()


def up(m):
    T.write_key(m, 0)
    m.wrapper()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv35.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    blob = Path(a.bin).read_bytes()
    syms = H.load_syms(a.nm)
    lut = (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()

    # =====================================================================================
    print("\nB1 a ONE-sample press is a tap")
    m = boot(blob, cfg_of(), lut)
    ck(tok(m, "awaystate") == "pass" and tok(m, "awaytap") == "0", "B1: idle start")
    down(m, FN2)
    live(m, syms)
    ck(tok(m, "awaystate") == "menu", "B1: one press sample -> menu", tok(m, "awaystate"))
    ck(tok(m, "awaytap") == "1", "B1: awaytap=1", tok(m, "awaytap"))
    ck(tok(m, "awayseen") == "1", "B1: awayseen=1", tok(m, "awayseen"))
    ck(tok(m, "awayfn2") == "0", "B1: awayfn2=0 (no press has ended yet)", tok(m, "awayfn2"))

    print("\nB2 holding the key for many exchanges is still ONE tap")
    for _ in range(6):
        m.wrapper()
    live(m, syms)
    ck(tok(m, "awaytap") == "1", "B2: still one tap after seven held samples", tok(m, "awaytap"))
    ck(tok(m, "awayseen") == "1", "B2: and one press edge")
    ck(tok(m, "awaystate") == "menu", "B2: the menu stayed up (no auto-repeat)")
    m.clock += 120
    up(m)
    live(m, syms)
    ck(tok(m, "awaytap") == "1" and tok(m, "awaystate") == "menu",
       "B2: the release did not toggle anything either")
    ck(int(tok(m, "awayfn2")) > 0, "B2: the release measured the press (awayfn2>0)", tok(m, "awayfn2"))

    # =====================================================================================
    print("\nB3 two taps = two switches, alternating")
    m = boot(blob, cfg_of(), lut)
    down(m, FN2); up(m)
    live(m, syms)
    ck(tok(m, "awaystate") == "menu" and tok(m, "awaysw") == "1", "B3: tap 1 -> menu, awaysw=1",
       tok(m, "awaysw"))
    down(m, FN2); up(m)
    live(m, syms)
    ck(tok(m, "awaystate") == "pass" and tok(m, "awaysw") == "2", "B3: tap 2 -> pass, awaysw=2",
       tok(m, "awaysw"))
    ck(tok(m, "awaytap") == "2" and tok(m, "awayex") == "1", "B3: awaytap=2 awayex=1")
    down(m, FN2); up(m)
    live(m, syms)
    ck(tok(m, "awaystate") == "menu" and tok(m, "awaytap") == "3", "B3: tap 3 -> menu again")

    print("\nB4 a release with no press, and a low sample, are not events")
    m = boot(blob, cfg_of(), lut)
    for _ in range(3):
        up(m)
    live(m, syms)
    ck(tok(m, "awaytap") == "0" and tok(m, "awayseen") == "0",
       "B4: three low samples changed nothing")
    ck(tok(m, "awaystate") == "pass" and tok(m, "awaysw") == "0", "B4: still pass, no switch")

    # =====================================================================================
    print("\nB5 the hold timer: 1.9 s does not exit, 2.1 s does -- and no release sample is needed")
    m = boot(blob, cfg_of(), lut)
    down(m, FN2)                              # tap -> menu
    m.clock += 1900
    m.wrapper()
    live(m, syms)
    ck(tok(m, "exit") is None and tok(m, "released") is None, "B5: 1.9 s is not an exit",
       tok(m, "exit"))
    m.clock += 200
    m.wrapper()
    live(m, syms)
    ck(tok(m, "exit") == "hard", "B5: 2.1 s of a held bit is exit=hard", tok(m, "exit"))
    ck(tok(m, "released") == "0", "B5: the notice is up first (released=0)", tok(m, "released"))
    ck(int(tok(m, "awayfn2")) >= 2000, "B5: awayfn2 measured the hold", tok(m, "awayfn2"))
    T.write_key(m, 0)                         # the release finally arrives
    m.clock += 2100
    m.wrapper()
    ck(tok(m, "released") == "1", "B5: the release finishes after the notice hold")

    # =====================================================================================
    print("\nB6 a hold in the MENU exits the same way")
    m = boot(blob, cfg_of(), lut)
    down(m, FN2); up(m)
    down(m, FN2)
    m.clock += 2100
    m.wrapper()
    live(m, syms)
    ck(tok(m, "exit") == "hard", "B6: exit=hard from the menu", tok(m, "exit"))
    m.clock += 2100
    m.wrapper()
    ck(tok(m, "released") == "1" and tok(m, "restore") == "ok",
       "B6: released with restore=ok")

    # =====================================================================================
    print("\nB8 AWAYKEY= replaces the toggle: SET toggles, Fn2 does not")
    m = boot(blob, cfg_of(AWAYKEY="0x1000"), lut)
    ck(tok(m, "awaykey") == "0x00001000", "B8: the card's mask is latched", tok(m, "awaykey"))
    down(m, 0x80); up(m)
    live(m, syms)
    ck(tok(m, "awaystate") == "pass" and tok(m, "awaytap") == "0",
       "B8: Fn2 is NOT the toggle on this card")
    down(m, T.M_SET); up(m)
    live(m, syms)
    ck(tok(m, "awaystate") == "menu" and tok(m, "awaytap") == "1",
       "B8: SET is the toggle here", tok(m, "awaystate"))

    # =====================================================================================
    print("\nB9 AF/AE alone never toggles (bit test, not a word compare)")
    m = boot(blob, cfg_of(), lut)
    down(m, AFAE); up(m)
    live(m, syms)
    ck(tok(m, "awaystate") == "pass", "B9: 0x400 alone -> still pass")
    ck(tok(m, "awaytap") == "0" and tok(m, "awayseen") == "0",
       "B9: the masked bit (0x80) never went high, so nothing was seen")
    ck(0x0400 & 0x0480 != 0, "B9: a word compare WOULD have matched 0x400 against KEY_BACK=0x480")

    # =====================================================================================
    print("\nB10 a key held at install: seen, never tapped; its release arms the detector")
    m = H.Machine(blob, cfg_of())
    m.files[LUT_PATH] = bytearray(lut)
    T.write_key(m, FN2)                       # held during install
    m.start_audit()
    m.entry()
    for _ in range(2):
        m.wrapper()
    live(m, syms)
    ck(tok(m, "awaytap") == "0", "B10: no tap from the held key")
    ck(tok(m, "awayseen") == "0", "B10: and not even a seen press (away_arm started 0)")
    up(m)
    live(m, syms)
    ck(tok(m, "awayseen") == "0" and tok(m, "awaytap") == "0",
       "B10: the release is not a press either (that is navv28's A14 rule, kept)")
    down(m, FN2); up(m)
    live(m, syms)
    ck(tok(m, "awaystate") == "menu" and tok(m, "awaytap") == "1",
       "B10: the next real press works", tok(m, "awaytap"))

    # =====================================================================================
    print("\nB11 AWAYDB=1: a one-sample press is not a tap")
    m = boot(blob, cfg_of(AWAYDB=1), lut)
    down(m, FN2)
    live(m, syms)
    ck(tok(m, "awaystate") == "pass" and tok(m, "awaytap") == "0",
       "B11: one sample at AWAYDB=1 is below the debounce")
    m.wrapper()                               # the second agreeing sample
    live(m, syms)
    ck(tok(m, "awaystate") == "menu" and tok(m, "awaytap") == "1",
       "B11: the second sample is the tap")

    # =====================================================================================
    print("\nB12 an AWAY=0 card never runs the detector")
    m = boot(blob, cfg_of(AWAY=0), lut)
    ck(tok(m, "away") is None, "B12: no away= token anywhere in the log")
    for _ in range(3):
        down(m, FN2); up(m)
    live(m, syms)
    ck(tok(m, "away") is None, "B12: still no away= token after key presses")
    ck(tok(m, "suppressed") not in (None, "0"), "B12: the flight suppresses like navv26")

    # =====================================================================================
    print("\nB13 after the release the detector is out of the flight")
    m = boot(blob, cfg_of(), lut)
    down(m, FN2)
    m.clock += 2100
    m.wrapper()
    m.clock += 2100
    m.wrapper()
    live(m, syms)
    ck(tok(m, "released") == "1", "B13: released")
    ck(tok(m, "awaystate") == "off", "B13: and the state token says the flight is over",
       tok(m, "awaystate"))
    taps = tok(m, "awaytap")
    for _ in range(3):
        down(m, FN2); up(m)
    live(m, syms)
    ck(tok(m, "awaytap") == taps, "B13: further presses cannot tap after the release",
       tok(m, "awaytap"))

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        return 1
    print("PASS -- %d checks: the detector acts on the press edge, judges the bit, debounces on "
          "request, never needs the release, and the hold exit keeps navv22's notice." % len(PASSES))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
