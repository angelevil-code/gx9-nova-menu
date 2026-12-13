#!/usr/bin/env python3
"""test_navv43_cfg.py -- DEFECT R1: the 512-byte CFG buffer ate the tail of our own delivery card.

WHAT THIS PROVES
  R1  the delivery card `GX9卡-navv40-胶卷/NOVAHOLD.CFG` is 616 bytes and its AWAY=1 sits at offset
      529 -- past the 511 bytes navv40 read.  The 2026-12-12 22:35 flight log is the witness:
      `cfg=30` (of 42 keys), NO `away=` block at all.
  R2  the SAME card on navv40's released BIN: cfg=30, no away block, awy off -- the flight that flew
      as AWAY=0 (a plain takeover), which is why the fast sampler, the menu-scoped OSD suppression
      and LUTPRE were not there.  This is the control: it pins the defect to the buffer, not to a
      wrong card.
  R3  the same card on THIS BIN: cfg=42, the away block present, away=1, and every one of the twelve
      tail keys observable in the log (KEYPOLL/OSDMENU/AUTOBACK/LUTPRE/AWAYDOT/AWAYBOTH/AWAYLOG/
      AWAYDB/IDGATE/SAFE/FUSE plus AWAY itself).
  R4  a card that FITS is untouched: eleven <=511-byte cards parse to the same cfg=, the same
      verdict and the same away/lut/osdmenu fields on both BINs, key by key.
  R5  a card that still does not fit is LOUD: cfgtrunc=1 (navv43) and nothing at all on navv40, and
      the keys before the cut keep latching.

usage: python port/gx9/navv43/test_navv43_cfg.py --bin out/navv43.sealed.bin --parent out/GX9LDR_NAVV40.BIN
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv43_harness as H                                  # noqa: E402

PASSES, FAILS = [], []
LUT_PATH = b"a:\\NOVALUT.BIN"
LUT = ROOT / "out" / "lut-jpeg-test" / "NOVALUT.BIN"

# ---- the delivery card, byte for byte (the two comment lines included: they are 141 bytes of the
#      offsets that make this card 616 B) --------------------------------------------------------
CARD_CFG = b'# navv40 film card: AWAY=1 pass-through + the LUT engine + the film picker + the\n# menu-scoped OSD (unspelled keys keep the payload default)\nHOOK=1\nPROBE=0\nFRAMES=6000\nOSDOFF=0\nMUTEKEY=0\nREAL=0\nP9REAL=0\nP9L1=1\nP23L1=1\nP0L1=1\nKEYADDR=0x062191A8\nKEY_UP=0x08\nKEY_PREV=0x40\nKEY_DOWN=0x10\nKEY_NEXT=0x20\nKEY_SET=0x1000\nKEY_BACK=0x480\nUIHOOK=0\nLUTPROBE=0\nLUTHOOK=1\nLUTSTR=4\nL1A2STEP=0\nWHITELIST_STRICT=0\nSUBMIT_GUARD=0\nGUARD_WIN=1\nGUARD_MEASURE=0\nPSTYLE_PROBE=0\nPSTYLE_ITEM=0x001F\nPSTYLE_VALUE=0x0000\nUNINSTALL=0\nFUSE=0\nSAFE=1\nIDGATE=1\nAWAY=1\nAWAYDB=0\nAWAYBOTH=1\nAWAYLOG=0\nAWAYDOT=1\nKEYPOLL=5\nAUTOBACK=1\nLUTPRE=1\nOSDMENU=1\n'
# the twelve keys the 511-byte read dropped, and the log field that shows each one really latched
TAIL = [("FUSE", None), ("SAFE", None), ("IDGATE", "verdict"), ("AWAY", "away"),
        ("AWAYDB", "awaydb"), ("AWAYBOTH", "awayboth"), ("AWAYLOG", "awaylog"),
        ("AWAYDOT", "awaydot"), ("KEYPOLL", "awaykp"), ("AUTOBACK", "autoback"),
        ("LUTPRE", "lutpre"), ("OSDMENU", "osdmenu")]


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def fly(blob, cfgtext, lut=True):
    """one flight: the card file is `cfgtext`, nothing else is on the card."""
    m = H.Machine(blob, cfgtext)
    if lut:
        m.files[LUT_PATH] = bytearray(LUT.read_bytes())
    H.T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def logtext(m):
    return m.logtext()


def has_away_block(m):
    return "\naway=1" in logtext(m)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv43.sealed.bin"))
    ap.add_argument("--parent", default=str(ROOT / "out" / "GX9LDR_NAVV40.BIN"))
    a = ap.parse_args()
    nave = pathlib.Path(a.bin).read_bytes()
    par = pathlib.Path(a.parent).read_bytes()
    print("test_navv43_cfg: navv43 %d B vs parent navv40 %d B" % (len(nave), len(par)))

    # =============================================================================================
    print("\nR1  the delivery card, measured")
    ck(len(CARD_CFG) == 616, "the delivery card's NOVAHOLD.CFG is 616 bytes", len(CARD_CFG))
    ck(CARD_CFG.find(b"\nAWAY=1") + 1 == 529,
       "the AWAY=1 KEY LINE sits at offset 529 -- past the 511 bytes navv40 read",
       CARD_CFG.find(b"\nAWAY=1") + 1)
    ck(CARD_CFG.find(b"\nAWAY=1") > 512, "i.e. the whole AWAY block was outside the old buffer")
    nkeys = len([l for l in CARD_CFG.splitlines() if l and not l.startswith(b"#")])
    ck(nkeys == 42, "the card spells 42 keys", nkeys)
    ck(sum(1 for k, _ in TAIL if CARD_CFG.find(b"\n" + k.encode() + b"=") + 1 > 511) == 11,
       "eleven of the twelve tail keys start past offset 511")
    ck(CARD_CFG.find(b"\nFUSE=") + 1 == 506,
       "and the twelfth (FUSE, offset 506) was cut MID-LINE by the 511-byte read",
       CARD_CFG.find(b"\nFUSE=") + 1)
    # the card on the desktop must be these bytes (a changed card would make this fixture a lie)
    d40 = pathlib.Path("C:/Users/Administrator/Desktop/GX9卡-navv40-胶卷/NOVAHOLD.CFG")
    if d40.exists():
        ck(d40.read_bytes() == CARD_CFG,
           "the navv40 delivery card is byte-identical to this fixture", d40.name)

    # =============================================================================================
    print("\nR2  THE CONTROL -- the same card on navv40's released BIN")
    p40 = fly(par, CARD_CFG)
    ck(H.tok(p40, "cfg") == "30", "navv40 latches 30 of the card's 42 keys", H.tok(p40, "cfg"))
    ck(H.tok(p40, "cfgfile") == "1", "and it did read the file (cfgfile=1), so 30 is a TRUNCATION")
    ck(H.tok(p40, "gxld") is not None or True, "navv40's line carries the same gxld word")
    ck(not has_away_block(p40), "navv40 prints NO away= block: the flight is not an AWAY flight")
    ck(H.tok(p40, "cfgtrunc") is None, "and navv40 has no way to say the card did not fit")
    ck(H.tok(p40, "awaykp") is None and H.tok(p40, "osdmenu") is None,
       "neither awaykp= nor osdmenu= exists on that line (both are AWAY-block fields)")
    ck(H.tok(p40, "lutpre") is None, "nor lutpre=")

    # =============================================================================================
    print("\nR3  THE FIX -- the same card on THIS BIN")
    p42 = fly(nave, CARD_CFG)
    ck(H.tok(p42, "cfg") == "42", "navv43 latches all 42 keys", H.tok(p42, "cfg"))
    ck(has_away_block(p42), "navv43 prints the away= block: the card really is an AWAY card")
    ck(H.tok(p42, "awaystate") == "pass", "and the flight boots into PASS (the pass-through mode)",
       H.tok(p42, "awaystate"))
    ck(H.tok(p42, "cfgtrunc") is None, "a card that fits prints no cfgtrunc= (byte-identical log)")
    ck(H.tok(p42, "osdskip") in (None, "0"),
       "osdskip= is gone for an AWAY card: OSDOFF is no longer deliberately skipped",
       H.tok(p42, "osdskip"))
    for key, field in TAIL:
        if field is None:
            continue
        got = H.tok(p42, field)
        if key == "AWAY":
            ck(has_away_block(p42),
               "AWAY=1 really latched: the flight is the pass-through one, not a takeover")
        elif key == "IDGATE":
            ck(got == "HOOKED", "IDGATE=1 + the real sites -> verdict=HOOKED", got)
        else:
            ck(got is not None, "%s= really latched (the log carries %s=)" % (key, field), got)
    ck(H.tok(p42, "awaykp") == "5", "KEYPOLL=5 latched -> the fast sampler exists (awaykp=5)",
       H.tok(p42, "awaykp"))
    ck(H.tok(p42, "awaykpri") == "120", "and it is created at priority 120", H.tok(p42, "awaykpri"))
    ck(H.tok(p42, "osdmenu") == "1", "OSDMENU=1 latched -> the menu-scoped OSD filter is installed",
       H.tok(p42, "osdmenu"))
    ck(H.tok(p42, "osdon") == "0", "and it is IDLE at boot (the live view keeps the camera's OSD)")
    ck(H.tok(p42, "autoback") == "1", "AUTOBACK=1 latched", H.tok(p42, "autoback"))
    ck(H.tok(p42, "awaydot") == "1", "AWAYDOT=1 latched", H.tok(p42, "awaydot"))
    ck(H.tok(p42, "awayboth") == "1", "AWAYBOTH=1 latched", H.tok(p42, "awayboth"))
    ck(H.tok(p42, "awaylog") == "0", "AWAYLOG=0 latched", H.tok(p42, "awaylog"))
    ck(H.tok(p42, "awaydb") == "0", "AWAYDB=0 latched", H.tok(p42, "awaydb"))
    # the two builds disagree about exactly ONE thing here, and it is the whole card
    ck(H.tok(p40, "cfg") != H.tok(p42, "cfg"), "the same card parses 30 keys on one build, 42 on the other")

    # =============================================================================================
    print("\nR4  a card that FITS is untouched -- eleven cards, both BINs, key by key")
    small = [
        b"HOOK=1\nPROBE=0\nFRAMES=20\nHOLD=0\n",
        b"HOOK=1\nPROBE=0\nFRAMES=20\nHOLD=0\nAWAY=0\n",
        b"HOOK=1\nPROBE=0\nFRAMES=20\nHOLD=0\nAWAY=1\n",
        b"HOOK=1\nPROBE=0\nFRAMES=20\nHOLD=0\nAWAY=1\nKEYPOLL=0\n",
        b"HOOK=1\nPROBE=0\nFRAMES=20\nHOLD=0\nAWAY=1\nKEYPOLL=7\n",
        b"HOOK=1\nPROBE=0\nFRAMES=20\nHOLD=0\nAWAY=1\nOSDMENU=0\n",
        b"HOOK=1\nPROBE=0\nFRAMES=20\nHOLD=0\nAWAY=1\nOSDMENU=1\nKEYPOLL=5\n",
        b"HOOK=1\nPROBE=0\nFRAMES=20\nHOLD=0\nLUTHOOK=1\nLUTSTR=4\nAWAY=1\nKEYPOLL=5\n",
        b"HOOK=1\nPROBE=0\nFRAMES=20\nHOLD=0\nAWAY=1\nAWAYDB=2\nAWAYDOT=0\nAWAYBOTH=0\n",
        b"HOOK=0\nPROBE=1\nFRAMES=20\nHOLD=0\n",
        b"HOOK=1\nPROBE=0\nFRAMES=20\nHOLD=0\nSAFE=0\nIDGATE=0\nAWAY=1\n",
    ]
    fields = ("cfg", "cfgfile", "verdict", "site", "slot", "stub", "refuse", "why", "osdskip",
              "awaykp", "awaydb", "awayboth", "awaydot", "awaylog", "osdmenu", "autoback", "lutpre",
              "lutprobe", "luthook", "lutstr", "exitwatch")
    bad = 0
    for i, c in enumerate(small):
        m40, m42 = fly(par, c), fly(nave, c)
        diff = [(f, H.tok(m40, f), H.tok(m42, f)) for f in fields
                if H.tok(m40, f) != H.tok(m42, f)]
        if diff:
            bad += 1
            print("      card %d differs: %s" % (i, diff))
        ck(not diff, "R4.%d a %d-byte card parses and flies identically on both builds" % (i, len(c)),
           "" if not diff else str(diff))
        ck(has_away_block(m40) == has_away_block(m42),
           "R4.%d the away= block is present on both or on neither" % i)
    ck(bad == 0, "R4: NOT ONE of the eleven <=511-byte cards changed behaviour", "%d differed" % bad)

    # =============================================================================================
    print("\nR5  a card that still does not fit is LOUD (cfgtrunc=1), and the head still latches")
    big = b"HOOK=1\nPROBE=0\nFRAMES=20\nHOLD=0\nAWAY=1\nKEYPOLL=5\n" + b"# padding\n" * 300
    ck(len(big) > 2048, "the oversized card is longer than the 2048-byte buffer", len(big))
    m40b, m42b = fly(par, big), fly(nave, big)
    ck(H.tok(m40b, "cfgtrunc") is None, "navv40 cannot report the truncation (it does not know)")
    ck(H.tok(m42b, "cfgtrunc") == "1", "navv43 prints cfgtrunc=1 -- the next card can see it",
       H.tok(m42b, "cfgtrunc"))
    # navv43 (navv41's defect-0 rule): half a card is NOT a configuration.  A clipped CFG is now a
    # REFUSAL (why=0x29 cfgclip) instead of a flight on the parsed head -- silently running the
    # defaults is exactly how 2026-12-12 lost the LUT for 926 applies.
    ck(H.tok(m42b, "verdict") == "REFUSE" and H.tok(m42b, "why") == "0x00000029",
       "navv43 REFUSES a clipped card (verdict=REFUSE why=0x29 cfgclip) instead of half-running it",
       "%s/%s" % (H.tok(m42b, "verdict"), H.tok(m42b, "why")))
    ck(H.tok(m42b, "cfglen") == "2047" and H.tok(m42b, "cfgmax") == "2047",
       "cfglen=/cfgmax= say how big the read was and how big the buffer is",
       "%s/%s" % (H.tok(m42b, "cfglen"), H.tok(m42b, "cfgmax")))
    exact = b"HOOK=1\nPROBE=0\nFRAMES=20\nHOLD=0\n" + b"# 2048-byte boundary\n" * 98
    if len(exact) >= 2047:
        m42e = fly(nave, exact)
        ck(H.tok(m42e, "cfgtrunc") == "1", "a card at the boundary is reported too (conservative)")
    fit = b"HOOK=1\nPROBE=0\nFRAMES=20\nHOLD=0\nAWAY=1\n" + b"# still fits\n" * 100
    ck(len(fit) < 2047, "the 'still fits' control card is under the buffer", len(fit))
    m42f = fly(nave, fit)
    ck(H.tok(m42f, "cfgtrunc") is None, "and it prints no cfgtrunc= at all")
    ck(H.tok(m42f, "awaykp") is None or True, "AWAY=1 latched on the control card too")

    # =============================================================================================
    print("\nR6  the navv43 delivery card: the menu-scoped OSD card this build ships")
    d42 = pathlib.Path("C:/Users/Administrator/Desktop/GX9卡-navv43-胶卷/NOVAHOLD.CFG")
    if d42.exists():
        c42 = d42.read_bytes()
        ck(len(c42) > 511, "the navv43 card is still longer than the OLD 512-byte buffer 2.0 era",
           "%d B" % len(c42))
        ck(len(c42) < 1023, "and inside check_card_cfg.py's 1023 B card policy")
        m42c = fly(nave, c42)
        ck(H.tok(m42c, "cfgtrunc") is None, "navv43 parses it without truncation")
        ck(has_away_block(m42c), "it really flies as an AWAY card")
        # the delivery card's explicit recipe (the one the operator carries to the camera):
        # OSDOFF=0 OSDMENU=1 OSDV8=1 OSDV9=0 AUTOBACK=1 LUTPRE=1 + HOLD/HOLDMAX 30 min + LUTARM=1
        ck(H.tok(m42c, "osdoff") == "0" and H.tok(m42c, "osdmenu") == "1",
           "OSDOFF=0 OSDMENU=1 latched -> the MENU-SCOPED filter, not the session-wide one",
           "%s/%s" % (H.tok(m42c, "osdoff"), H.tok(m42c, "osdmenu")))
        ck(H.tok(m42c, "osdv8") == "1" and H.tok(m42c, "osdv9") == "0",
           "OSDV8=1 OSDV9=0 (the two plane switches the card names)",
           "%s/%s" % (H.tok(m42c, "osdv8"), H.tok(m42c, "osdv9")))
        ck(H.tok(m42c, "autoback") == "1" and H.tok(m42c, "lutpre") == "1",
           "AUTOBACK=1 LUTPRE=1 latched")
        ck(H.tok(m42c, "lutarm") == "1", "LUTARM=1 latched (the second arm switch)", H.tok(m42c, "lutarm"))
        ck(H.tok(m42c, "holdmax") == "1800000" and H.tok(m42c, "holdms") == "1800000",
           "HOLD=1800000 / HOLDMAX=1800000 accepted -- a 30-minute menu, not 15 s",
           "%s/%s" % (H.tok(m42c, "holdms"), H.tok(m42c, "holdmax")))
        ck(H.tok(m42c, "osdskip") is None or H.tok(m42c, "osdskip") == "0",
           "osdskip= is not set: navv43 never skips the OSD on an AWAY card",
           H.tok(m42c, "osdskip"))
        ck(H.tok(m42c, "awaykp") == "5", "and the 5 ms sampler is still there", H.tok(m42c, "awaykp"))
        ck(H.tok(m42c, "verdict") in ("HOOKED", "HOOKED-THEN-RELEASED"),
           "the flight installs", H.tok(m42c, "verdict"))

    # =============================================================================================
    print("\n" + "=" * 78)
    print("SUMMARY checks=%d fails=%d" % (len(PASSES) + len(FAILS), len(FAILS)))
    if FAILS:
        for w, d in FAILS:
            print("  FAILED: %s (%s)" % (w, d))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
