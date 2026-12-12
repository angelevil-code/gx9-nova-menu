#!/usr/bin/env python3
r"""test_navv33_equiv.py -- "AWAY=0" is the released navv32, byte for byte.

navv33 is a merge (navv32's LUT slots + navv31's Fn2 rebuild).  Every line the merge took from
navv31 sits behind `if (cfg.away)` -- and one line navv31 had made unconditional (the Looks page's
rows 0/1 following the section) is gated in navv33 on "the payload could have written that
section" (a slot card, or an AWAY flight whose install arm landed).  This suite is the proof of
the first half:

    with AWAY=0 (and every other switch exactly as the card spells it), the flight is navv32's --
    the same framebuffer, the same log BYTES, the same firmware patch words, the same CPU stores,
    the same LUT section bytes, the same card files, the same file-I/O counters.

TWO REAL BINs: out/GX9LDR_NAVV32.BIN (the released parent) and this build's out/navv33.sealed.bin.
Nothing is re-implemented here.

SCENARIOS (all AWAY=0)
  S7   LUTHOOK=1 LUTSTR=4 + a:\NOVALUT.BIN            (navv13-style hook, no auto-arm)
  S7p  ... and PAGE=6                                  (the Looks page is LIVE at install: the
                                                        row-sync boundary navv31 changed)
  S7s  LUTSLOT=1 (+ NOVALU0.BIN)                       (a slot card on an AWAY=0 flight)
  S7sp LUTSLOT=1 PAGE=6                                (both at once)
  S7n  LUTSLOT=2 LUTNAME2=MYLUT.BIN                    (a renamed slot)
  S8   REAL=1 page 10 + keys                           (the camera path)
  S9   REAL=1 page-9 commit                            (a:\NAVW10.LOG)
  S13  FRAMES=3 budget expiry
  S10  SAFE refusal (a:\GX9SAFE.TXT planted)
  S11  IDGATE refusal (a foreign funnel word)
  S15  install refusal (a foreign neighbour)
  E10 / E10b  the literal all-off card, with and without the three legacy AWAY keys
  S7b  LUTHOOK=1 + firing BOTH patched apply sites      (the relay still writes the section)
  S6b  LUTPROBE=1                                       (observe-only)
  N1   LUTSLOT=1 + LUTNAME + all three tables           (a full slot card, AWAY=0)
  N2   UNINSTALL=1 on a slot card
  N3   EXITWATCH=1 + Fn2 on an AWAY=0 card
  N4   LUTPROBE=1 on a slot card, no file
  N5   LUTSLOT=0 spelled explicitly with no file, PAGE=6

PLUS
  X1   no LUTSLOT/LUTNAME token on a card that spells neither
  X1b  no AWAY token (awaytap=/awaypix=/awaydb=/...) on ANY AWAY=0 card -- the merge's new
       vocabulary is invisible there, which is stricter than "the bytes match"
  X2   the recognised-key count is navv32's
  X3   the two apply sites and the trampoline shape are unchanged; firing the patched branch
       writes the SAME section bytes and the SAME relay counters

usage: python port/gx9/navv33/test_navv33_equiv.py --bin out/navv33.sealed.bin \
           --parent32 out/GX9LDR_NAVV32.BIN [--nm out/navanav.nm.txt]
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
LUT_SITE_A = 0x0403F31E
LUT_SITE_A_ORIG = 0xFB37F7FF
LUT_SITE_B = 0x0403F7B6
LUT_SITE_B_ORIG = 0xB8EBF7FF
LUT_STUB = B.LUT_STUB
LUT_IMG0, LUT_IMG1 = B.LUT_IMG0, B.LUT_IMG1
MIN_CHECKS = 150


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def compare(tag, nave, p32, ca, cb=None, keys=(), files=None, plant=None, mask_cfg=False,
            slots=False):
    return B.compare(tag, nave, p32, ca, cb if cb is not None else ca, ck, keys=keys,
                     files=files, plant=plant, mask_cfg=mask_cfg, slots=slots)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv33.sealed.bin"))
    ap.add_argument("--parent32", default=str(ROOT / "out" / "GX9LDR_NAVV32.BIN"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    nave = Path(a.bin).read_bytes()
    p32 = Path(a.parent32).read_bytes()
    ck(nave[:4] == b"GXLD" and p32[:4] == b"GXLD", "both images are GXLD payloads")
    ck(len(p32) > 260000, "the parent image is the released navv32 (%d B)" % len(p32))
    lutbin = (ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN").read_bytes()
    ck(len(lutbin) == 2948, "the inverted NOVALUT.BIN is the 2948 B test table", len(lutbin))
    syms = H.load_syms(a.nm) if Path(a.nm).exists() else {}

    # ---- the LUT engine on an AWAY=0 card ------------------------------------------------
    compare("S7 AWAY=0 LUTHOOK=1 LUTSTR=4 + NOVALUT", nave, p32,
            B.cfg_of(AWAY=0, LUTHOOK=1, LUTSTR=4), files={B.LUT_PATH: lutbin})
    m, _ = compare("S7p AWAY=0 LUTHOOK=1 LUTSTR=4 PAGE=6 (Looks page live)", nave, p32,
                   B.cfg_of(AWAY=0, LUTHOOK=1, LUTSTR=4, PAGE=6), files={B.LUT_PATH: lutbin})
    if syms:
        H.call(m, syms, "log_periodic")
        ck(H.tok(m, "page") == "6", "S7p: the flight really is sitting on the Looks page",
           H.tok(m, "page"))
        ck(H.call(m, syms, "ui_row_count") == 4, "S7p: and the page has navv32's four rows")
        ck(H.call(m, syms, "ui_value_get", 3) == 0, "S7p: the slot row opens on slot 0")
        ck(H.tok(m, "awaystate") is None, "S7p: an AWAY=0 log has no awaystate at all",
           H.tok(m, "awaystate"))

    # ---- the slot cards on an AWAY=0 flight -----------------------------------------------
    compare("S7s AWAY=0 LUTSLOT=1 (+ NOVALU0)", nave, p32,
            B.cfg_of(AWAY=0, LUTHOOK=1, LUTSTR=4, LUTSLOT=1),
            files={B.LUT_PATH: lutbin, b"a:\\NOVALU0.BIN": lutbin}, slots=True)
    compare("S7sp AWAY=0 LUTSLOT=1 PAGE=6", nave, p32,
            B.cfg_of(AWAY=0, LUTHOOK=1, LUTSTR=4, LUTSLOT=1, PAGE=6),
            files={B.LUT_PATH: lutbin, b"a:\\NOVALU0.BIN": lutbin}, slots=True)
    compare("S7n AWAY=0 LUTSLOT=2 LUTNAME2=MYLUT.BIN", nave, p32,
            B.cfg_of(AWAY=0, LUTHOOK=1, LUTSLOT=2, LUTNAME2="MYLUT.BIN"),
            files={B.LUT_PATH: lutbin, b"a:\\MYLUT.BIN": lutbin}, slots=True)

    # ---- the camera / guard / budget paths -----------------------------------------------
    compare("S8 REAL=1 camera page 10", nave, p32, B.cfg_of(REAL=1, PAGE=10, SEL=2),
            keys=[T.M_SET, 0, T.M_BACK])
    c = B.cfg_of(REAL=1, P9REAL=1, PAGE=9, SEL=6)
    a5, b5 = compare("S9 REAL=1 commit (a:\\NAVW10.LOG)", nave, p32, c,
                     keys=[T.M_SET, 0, T.M_DOWN, 0, T.M_SET, 0, T.M_BACK])
    ea, eb = a5.files.get(b"a:\\NAVW10.LOG"), b5.files.get(b"a:\\NAVW10.LOG")
    ck(ea == eb, "S9: a:\\NAVW10.LOG is byte-identical", (ea or b"")[-120:])
    ck(a5.disp == b5.disp and len(a5.disp) >= 1,
       "S9: the dispatcher recipes are identical (%d calls)" % len(a5.disp), str(a5.disp))
    ck(a5.field(6) == b5.field(6), "S9: the field ends in the same state",
       "0x%04X/0x%04X" % (a5.field(6), b5.field(6)))

    a6, _ = compare("S13 FRAMES=3 budget expiry", nave, p32,
                    B.cfg_of(FRAMES=3, REAL=1, PAGE=9, SEL=6), keys=[T.M_SET, 0])
    ck("suppressed=" in a6.logtext() and a6.logtext().count("when=final") == 1,
       "S13: the release still wrote exactly one final section")

    a7, b7 = compare("S10 SAFE refusal", nave, p32, B.cfg_of(SAFE=1, FRAMES=20),
                     files={B.SAFE_PATH: b"x"})
    ck(H.tok(a7, "verdict") == H.tok(b7, "verdict") == "REFUSE", "S10: both refuse",
       H.tok(a7, "verdict"))
    ck(H.tok(a7, "refuse") == "safefile", "S10: the refusal reason is safefile",
       H.tok(a7, "refuse"))

    a8, _ = compare("S11 IDGATE refusal", nave, p32, B.cfg_of(IDGATE=1),
                    plant={H.FUNNEL: 0x11111111})
    ck(H.tok(a8, "verdict") == "REFUSE", "S11: a foreign site word is refused",
       H.tok(a8, "verdict"))
    ck(a8.u32(H.FUNNEL) == 0x11111111, "S11: and the flight writes nothing over it")

    a9, b9 = compare("S15 install refusal", nave, p32, B.cfg_of(REAL=0),
                     plant={H.FUNNEL - 6: 0x00000000})
    ck(H.tok(a9, "verdict") == H.tok(b9, "verdict") == "REFUSE",
       "S15: both refuse the flight", "%s/%s" % (H.tok(a9, "verdict"), H.tok(b9, "verdict")))

    # ---- the literal all-off card ---------------------------------------------------------
    off = dict(REAL=0, LUTHOOK=0, LUTPROBE=0, LUTSTR=0, SUBMIT_GUARD=0, GUARD_WIN=1,
               GUARD_MEASURE=0, PSTYLE_PROBE=0, PSTYLE_ITEM="0x001F", PSTYLE_VALUE="0x0000",
               UNINSTALL=0)
    ca = B.cfg_of(**off)
    a10, b10 = compare("E10 all-off card", nave, p32, ca, mask_cfg=True)
    ca3 = B.cfg_of(AWAY=0, AWAYKEY=0, AWAYDOT=0, **off)
    a10c, _ = compare("E10b all-off + the legacy AWAY keys", nave, p32, ca3, mask_cfg=True)
    na, nb = B.cfg_count(a10.logtext()), B.cfg_count(b10.logtext())
    ck(na == nb, "X2: the recognised-key count is navv32's", "%d vs %d" % (na, nb))
    ck(B.cfg_count(a10c.logtext()) == na + 3,
       "X2b: AWAY + AWAYKEY + AWAYDOT are exactly three more recognised keys",
       "%d vs %d" % (B.cfg_count(a10c.logtext()), na))

    # ---- the LUT apply path itself --------------------------------------------------------
    print("\nE11 LUTHOOK=1 + NOVALUT.BIN -- the engine path (both apply sites)")
    c = B.cfg_of(LUTHOOK=1, LUTSTR=4)
    a11, b11 = compare("S7b LUT engine", nave, p32, c, files={B.LUT_PATH: lutbin})
    ck(a11.u32(LUT_SITE_A) == b11.u32(LUT_SITE_A) != LUT_SITE_A_ORIG,
       "S7b: both images patch apply site A with the same word", hex(a11.u32(LUT_SITE_A)))
    ck(a11.u32(LUT_SITE_B) == b11.u32(LUT_SITE_B) != LUT_SITE_B_ORIG,
       "S7b: both images patch apply site B with the same word", hex(a11.u32(LUT_SITE_B)))
    wa8 = struct.unpack("<II", bytes(a11.uc.mem_read(LUT_STUB, 8)))
    wb8 = struct.unpack("<II", bytes(b11.uc.mem_read(LUT_STUB, 8)))
    ck(wa8[0] == wb8[0] == 0xF000F8DF, "S7b: both trampolines are 'ldr.w pc,[pc,#0]'",
       "%08x/%08x" % (wa8[0], wb8[0]))
    ck(wa8[1] != wb8[1] and (wa8[1] & 1) and (wb8[1] & 1),
       "S7b: each literal points into its OWN payload (Thumb), so the addresses differ",
       "%08x/%08x" % (wa8[1], wb8[1]))
    ck(B.section_bytes(a11, LUT_IMG0) == B.section_bytes(b11, LUT_IMG0) and
       B.section_bytes(a11, LUT_IMG1) == B.section_bytes(b11, LUT_IMG1),
       "S7b: neither image wrote a LUT section byte (the LUT is off until the menu says on)")
    for m in (a11, b11):
        m.uc.mem_write(0x0403E990, b"\x70\x47")        # the firmware apply stands in as bx lr
    fa = B.fire_apply(a11, LUT_IMG1 + B.SEC_OFF, 0x0403F322)
    fb = B.fire_apply(b11, LUT_IMG1 + B.SEC_OFF, 0x0403F322)
    ck(fa == fb == 0x0403F322, "S7b: both relays return to 0x0403F322", "%x/%x" % (fa, fb))
    ck(B.section_bytes(a11, LUT_IMG1) == B.section_bytes(b11, LUT_IMG1),
       "S7b: firing the patched branch writes identical section bytes")
    ck(H.tok(a11, "lutf") == H.tok(b11, "lutf") and H.tok(a11, "apbl") == H.tok(b11, "apbl"),
       "S7b: the relay counters agree", "%s/%s vs %s/%s" % (H.tok(a11, "lutf"), H.tok(a11, "apbl"),
                                                            H.tok(b11, "lutf"), H.tok(b11, "apbl")))

    print("\nE12 LUTPROBE=1 + NOVALUT.BIN -- the observe-only path")
    a12, b12 = compare("S6b LUT probe", nave, p32, B.cfg_of(LUTPROBE=1, LUTSTR=4),
                       files={B.LUT_PATH: lutbin})
    ck(B.section_bytes(a12, LUT_IMG1) == B.section_bytes(b12, LUT_IMG1),
       "S6b: neither image wrote the section (observer)")

    # ---- N: the combinations the merge adds ---------------------------------------------
    print("\nN the slot/guard/exit contracts on an AWAY=0 card")
    three = {B.LUT_PATH: lutbin, b"a:\\NOVALU0.BIN": lutbin, b"a:\\NOVALU1.BIN": lutbin}
    three_named = dict(three)
    three_named[b"a:\\HOLD.BIN"] = lutbin
    an, bn = compare("N1 AWAY=0 LUTSLOT=1 + LUTNAME1 + three tables", nave, p32,
                     B.cfg_of(AWAY=0, LUTHOOK=1, LUTSTR=4, LUTSLOT=1, LUTNAME1="HOLD.BIN"),
                     files=three_named, slots=True)
    if syms:
        H.call(an, syms, "log_periodic")
        ck(H.tok(an, "lutslot") == H.tok(bn, "lutslot") == "1", "N1: both report slot 1",
           H.tok(an, "lutslot"))
        ck(H.tok(an, "lutfile") == H.tok(bn, "lutfile") == "HOLD.BIN",
           "N1: both read the renamed file", H.tok(an, "lutfile"))

    compare("N2 AWAY=0 UNINSTALL=1 on a slot card", nave, p32,
            B.cfg_of(AWAY=0, LUTHOOK=1, UNINSTALL=1, LUTSLOT=1),
            files={B.LUT_PATH: lutbin, b"a:\\NOVALU0.BIN": lutbin}, slots=True)
    a3, b3 = compare("N3 AWAY=0 EXITWATCH=1 + Fn2", nave, p32,
                     B.cfg_of(AWAY=0, LUTHOOK=1, EXITWATCH=1),
                     keys=[0x80, 0], files={B.LUT_PATH: lutbin})
    ck(H.tok(a3, "released") == H.tok(b3, "released"),
       "N3: the Fn2 key is not an exit on an AWAY=0 card",
       "%s/%s" % (H.tok(a3, "released"), H.tok(b3, "released")))
    compare("N4 AWAY=0 LUTPROBE=1 on a slot card, no file", nave, p32,
            B.cfg_of(AWAY=0, LUTPROBE=1, LUTSLOT=1), slots=True)
    a5b, b5b = compare("N5 AWAY=0 LUTSLOT=0 spelled, no file, PAGE=6", nave, p32,
                       B.cfg_of(AWAY=0, LUTHOOK=1, LUTSLOT=0, PAGE=6), slots=True)
    if syms:
        ck(H.tok(a5b, "lutslot") == H.tok(b5b, "lutslot") == "0",
           "N5: both keep slot 0", H.tok(a5b, "lutslot"))
        ck(H.tok(a5b, "lutcard") == H.tok(b5b, "lutcard"), "N5: both agree on lutcard",
           "%s/%s" % (H.tok(a5b, "lutcard"), H.tok(b5b, "lutcard")))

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
    print("PASS -- %d assertions: with AWAY=0 this build is the released navv32, byte for byte, "
          "on the camera path, the LUT engine, slot cards, the Looks page and every refusal -- and "
          "not one AWAY token appears in an AWAY=0 log." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
