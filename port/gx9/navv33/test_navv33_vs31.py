#!/usr/bin/env python3
r"""test_navv33_vs31.py -- "AWAY=1, no LUTSLOT" is the released navv31, byte for byte.

The other direction of the merge.  navv33 took navv31's rebuild of the Fn2 detector line by line;
this suite boots TWO REAL BINs -- out/GX9LDR_NAVV31.BIN (the released branch) and this build's
out/navv33.sealed.bin -- on the same AWAY card and compares everything a flight leaves behind:

    framebuffer window, whole-space store audit, every firmware patch word, both LUT section
    images, the card file set, every OUTPUT card file and the file-I/O counters, plus the log line
    for line (gxld= masked; the beacon's first token NAVV31/NAVV33 masked -- that rename is the ONE
    string the merge deliberately changed, and every field after it still has to match).

A card that spells no LUTSLOT/LUTNAME is the case navv32 called "navv28's path": navv33 must be
navv31 there, so the LUT slot machinery must cost an AWAY card nothing.

SCENARIOS (AWAY=1, NO slot key spelled)
  S1   LUTHOOK=1 LUTSTR=4 + a:\NOVALUT.BIN          (the delivery card)
  S1b  LUTSTR=2                                     (a strength rung)
  S3   LUTHOOK=1, no LUT file                       (awaylut=0, no section write)
  S4   LUTHOOK=0                                    (factory control)
  S5   two taps                                      (menu and back)
  S6   LUTPROBE=1                                    (observe-only)
  S12  EXITWATCH=1 + Fn2
  N2   AWAYBOTH=0 + one tap                          (navv28's front-only paint)
  N3   AWAYDB=1 + two press samples
  N4   AWAYLOG=0 + 205 exchanges                     (navv28's silence restored)
  N5   AWAYDOT=1 + one tap                           (the marker)
  N6   AWAYKEY=0x80 spelled explicitly
  N7   the 2 s HOLD                                  (menu -> notice -> release, both flights)
  N8   the beacon: tap, then the WATCHDOG task writes a:\NAVAWAY.LOG on both
  N9   fire both patched apply sites in a PASS flight (the relay path)

PLUS
  X2  the recognised-key count is navv31's when the card spells none of the three navv33 keys
  X2b ... and exactly three more when it spells AWAYDB/AWAYBOTH/AWAYLOG (nothing else is new)
  X3  navv33 adds NO slot token to an AWAY card that spells no slot (lutslot=/lutfile= absent)

usage: python port/gx9/navv33/test_navv33_vs31.py --bin out/navv33.sealed.bin \
           --parent31 out/GX9LDR_NAVV31.BIN [--nm out/navanav.nm.txt]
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

import navv33_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402
import navv33_bins as B                                     # noqa: E402

PASSES, FAILS = [], []
BCN_PATH = b"a:\\NAVAWAY.LOG"
LUT_SITE_A = 0x0403F31E
LUT_SITE_A_ORIG = 0xFB37F7FF
LUT_SITE_B = 0x0403F7B6
LUT_SITE_B_ORIG = 0xB8EBF7FF
MIN_CHECKS = 110


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def hw_cfg(**kw):
    """the hardware cards' key masks: KEY_BACK=0x480 already CONTAINS the AF/AE bit (0x400)."""
    return B.cfg_of(**kw).replace(b"KEY_BACK=0x80", b"KEY_BACK=0x480")


TAP = 0x480


def tap_post(m):
    T.write_key(m, TAP)
    m.wrapper()
    T.write_key(m, 0)
    m.wrapper()


def hold_post(m):
    """press -> the menu takes the screen; still held 2 s -> EXIT_HARD + the notice; the notice
    deadline -> the one release.  The same driver on both BINs, so the state machines have to
    agree at every step."""
    T.write_key(m, TAP)
    m.wrapper()
    m.clock += 2100
    m.wrapper()
    m.clock += 2100
    m.wrapper()


def beacon_post(m):
    tap_post(m)
    H.call(m, SYMS, "nova_wd_tick")


def relay_post(m):
    m.uc.mem_write(0x0403E990, b"\x70\x47")        # the firmware apply stands in as bx lr
    B.fire_apply(m, B.LUT_IMG1 + B.SEC_OFF, 0x0403F322)
    m.uc.mem_write(0x0403E990, b"\x00\x00\x00\x00")


SYMS = {}


def main() -> int:
    global SYMS
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv33.sealed.bin"))
    ap.add_argument("--parent31", default=str(ROOT / "out" / "GX9LDR_NAVV31.BIN"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    nave = Path(a.bin).read_bytes()
    p31 = Path(a.parent31).read_bytes()
    ck(nave[:4] == b"GXLD" and p31[:4] == b"GXLD", "both images are GXLD payloads")
    ck(len(p31) > 260000, "the parent image is the released navv31 (%d B)" % len(p31))
    lutbin = (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()
    ck(len(lutbin) == 2948, "the inverted NOVALUT.BIN is the 2948 B test table", len(lutbin))
    SYMS = H.load_syms(a.nm)
    F = {B.LUT_PATH: lutbin}

    def cmp(tag, ca, cb=None, keys=(), post=None, files=None):
        return B.compare(tag, nave, p31, ca, cb if cb is not None else ca, ck, keys=keys,
                         files=F if files is None else files, post=post, away=True)

    # ---- the delivery card and its rungs -------------------------------------------------
    m1, _ = cmp("S1 AWAY=1 LUTHOOK=1 LUTSTR=4 (the delivery card)", hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4))
    H.call(m1, SYMS, "log_periodic")
    ck(H.tok(m1, "awaystate") == "pass" and H.tok(m1, "awaylut") == "1",
       "S1: the merged build still boots into PASS with the LUT armed",
       "%s/%s" % (H.tok(m1, "awaystate"), H.tok(m1, "awaylut")))
    ck(H.tok(m1, "awaytap") == "0" and H.tok(m1, "awaydb") == "0",
       "S1: the detector is idle and the debounce default is 0 (navv31's)")
    cmp("S1b AWAY=1 LUTHOOK=1 LUTSTR=2", hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=2))
    cmp("S3 AWAY=1 LUTHOOK=1 without a LUT file", hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4),
        files={})
    cmp("S4 AWAY=1 LUTHOOK=0 (control)", hw_cfg(AWAY=1, LUTHOOK=0, LUTSTR=4))
    def two_taps(m):
        tap_post(m)
        tap_post(m)
    m5, _ = cmp("S5 AWAY=1 tap, tap", hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4), post=two_taps)
    H.call(m5, SYMS, "log_periodic")
    ck(H.tok(m5, "awaytap") == "2" and H.tok(m5, "awaysw") == "2",
       "S5: both builds decoded TWO tap edges and two screen switches",
       "%s/%s" % (H.tok(m5, "awaytap"), H.tok(m5, "awaysw")))
    ck(H.tok(m5, "awaystate") == "pass", "S5: and ended back in pass-through",
       H.tok(m5, "awaystate"))
    cmp("S6 AWAY=1 LUTPROBE=1", hw_cfg(AWAY=1, LUTPROBE=1, LUTSTR=4))
    m12, _ = cmp("S12 AWAY=1 EXITWATCH=1 + Fn2", hw_cfg(AWAY=1, LUTHOOK=1, EXITWATCH=1),
                 keys=[TAP, 0])
    H.call(m12, SYMS, "log_periodic")
    ck(H.tok(m12, "awaystate") == "menu", "S12: the tap opened the menu on both",
       H.tok(m12, "awaystate"))

    # ---- the three navv31 keys, one at a time --------------------------------------------
    cmp("N2 AWAYBOTH=0 + one tap", hw_cfg(AWAY=1, LUTHOOK=1, AWAYBOTH=0), post=tap_post)
    cmp("N3 AWAYDB=1 + two press samples", hw_cfg(AWAY=1, LUTHOOK=1, AWAYDB=1),
        keys=[TAP, 0, TAP, 0])
    m4, _ = cmp("N4 AWAYLOG=0 + 205 exchanges", hw_cfg(AWAY=1, LUTHOOK=1, AWAYLOG=0),
                post=lambda m: [m.wrapper() for _ in range(205)])
    ck(H.tok(m4, "awaylog") == "0", "N4: both flights log awaylog=0", H.tok(m4, "awaylog"))
    cmp("N5 AWAYDOT=1 + one tap", hw_cfg(AWAY=1, LUTHOOK=1, AWAYDOT=1), post=tap_post)
    cmp("N6 AWAYKEY=0x80 spelled explicitly", hw_cfg(AWAY=1, LUTHOOK=1, AWAYKEY="0x80"),
        post=tap_post)

    # ---- the hold, the beacon, the relay --------------------------------------------------
    m7, _ = cmp("N7 the 2 s HOLD (menu -> notice -> release)", hw_cfg(AWAY=1, LUTHOOK=1),
                post=hold_post)
    H.call(m7, SYMS, "log_periodic")
    ck(H.tok(m7, "exit") == "hard" and H.tok(m7, "released") == "1",
       "N7: both flights exit through the one path", "%s/%s" % (H.tok(m7, "exit"),
                                                                H.tok(m7, "released")))
    ck(H.tok(m7, "restore") == "ok" and H.tok(m7, "verdict") == "HOOKED-THEN-RELEASED",
       "N7: and both restore with the notice", H.tok(m7, "verdict"))
    ck(int(H.tok(m7, "awayfn2")) >= 2000, "N7: the press duration is >= 2 s", H.tok(m7, "awayfn2"))

    m8, _ = cmp("N8 the beacon (tap then WATCHDOG)", hw_cfg(AWAY=1, LUTHOOK=1, EXITWATCH=1),
                post=beacon_post)
    b33 = bytes(m8.files.get(BCN_PATH, b"")).decode("latin-1")
    ck(bool(b33), "N8: navv33's watchdog wrote a:\\NAVAWAY.LOG", len(b33))
    ck(b33.startswith("NAVV33 away=1 state=menu"), "N8: the merged build's own first token",
       b33.splitlines()[0][:40] if b33 else "")
    ck("tap=1" in b33 and "awaykey=0x00000080" in b33,
       "N8: and the same fields navv31 wrote", b33.splitlines()[0][:120] if b33 else "")
    ck(" lutslot=" not in b33,
       "N8: a card that spells no slot adds no slot field to the beacon")

    a9, b9 = cmp("N9 fire both patched apply sites in PASS", hw_cfg(AWAY=1, LUTHOOK=1),
                 post=relay_post)
    ck(a9.u32(LUT_SITE_A) == b9.u32(LUT_SITE_A) != LUT_SITE_A_ORIG and
       a9.u32(LUT_SITE_B) == b9.u32(LUT_SITE_B) != LUT_SITE_B_ORIG,
       "N9: both builds hold the same two patch words")
    ck(H.tok(a9, "lutf") == H.tok(b9, "lutf"), "N9: the relay counter agrees",
       "%s/%s" % (H.tok(a9, "lutf"), H.tok(b9, "lutf")))
    ck(B.section_bytes(a9, B.LUT_IMG1) == B.section_bytes(b9, B.LUT_IMG1),
       "N9: and the section bytes are identical")

    # ---- the key arithmetic --------------------------------------------------------------
    print("\nX2 the recognised-key count: navv31's, plus exactly the three merged keys")
    off = B.cfg_of(AWAY=1, LUTHOOK=1, LUTSTR=4)
    m_a, m_b = B.fly(nave, off, files=F), B.fly(p31, off, files=F)
    na, nb = B.cfg_count(m_a.logtext()), B.cfg_count(m_b.logtext())
    ck(na == nb, "X2: a card that spells none of the three keys recognises navv31's count",
       "%d vs %d" % (na, nb))
    on = hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, AWAYDB=1, AWAYBOTH=0, AWAYLOG=0)
    m_c, m_d = B.fly(nave, on, files=F), B.fly(p31, on, files=F)
    ck(B.cfg_count(m_c.logtext()) == B.cfg_count(m_d.logtext()),
       "X2b: navv33 accepts exactly the keys navv31 accepted (it added none of its own)",
       "%d vs %d" % (B.cfg_count(m_c.logtext()), B.cfg_count(m_d.logtext())))
    on2 = hw_cfg(AWAY=1, LUTHOOK=1, LUTSTR=4, LUTSLOT=0)
    m_e, m_f = B.fly(nave, on2, files=F), B.fly(p31, on2, files=F)
    ck(B.cfg_count(m_e.logtext()) == B.cfg_count(m_f.logtext()) + 1,
       "X2c: ... plus navv32's LUTSLOT where navv31 has no such key",
       "%d vs %d" % (B.cfg_count(m_e.logtext()), B.cfg_count(m_f.logtext())))
    ck("lutslot=" not in m_a.logtext() and "lutfile=" not in m_a.logtext(),
       "X3: an AWAY card that spells no slot prints no slot token")

    # ------------------------------------------------------------------ summary
    print("\nSUMMARY passes=%d fails=%d" % (len(PASSES), len(FAILS)))
    if FAILS:
        for w, d in FAILS[:30]:
            print("  FAILED:", w, d)
        print("FAIL")
        return 1
    if len(PASSES) < MIN_CHECKS:
        print("FAIL -- only %d assertions (the delivery requires >= %d)" % (len(PASSES), MIN_CHECKS))
        return 1
    print("PASS -- %d assertions: with AWAY=1 and no slot key this build is the released navv31, "
          "byte for byte -- same frames, same log, same sections, same beacon, same release."
          % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
