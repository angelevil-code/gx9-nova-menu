#!/usr/bin/env python3
"""test_navv20_equiv.py -- navv20 vs navv19 with LUTHOOK=0 LUTPROBE=0: the same flight.

WHAT THIS PROVES (delivery requirement: with both LUT switches off, navv20 is navv19)
  E1  the frozen framebuffer (0x384000 B)
  E2  the log text, after masking the one per-image value (`gxld=0x...` is each image's own GXLD
      size word); cfg= must be EQUAL because the test CFG spells no navv20-only key
  E3  the firmware patch words (funnel / mute2 / ui / osdoff / LUT site A and site B / stub slot)
  E4  the store audit (every CPU store in the firmware window)
  E5  the card file set and their bytes
  E6  no dispatcher recipe, no camera page, no wl=/strict= field
  E7  the LUT log block is ABSENT in both: lutf=/lutr=/apbl=/apfix=/lutlr= must not appear

The same key sequences are driven into both machines.  This is the safety half of the LR dispatch:
the new code cannot change a flight that does not ask for a LUT.

usage: python port/gx9/navv20/test_navv20_equiv.py --bin port/gx9/navv20/out/navv20.sealed.bin \
                                                    --parent out/GX9LDR_NAVV19.BIN
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / "navv19"))       # the parent's proven harness (read-only)

import navv19_harness as N                             # noqa: E402
import navv12_harness as P                             # noqa: E402
import test_novanav_keys as T                          # noqa: E402

H = T.H
PASSES, FAILS = [], []

LUT_SITE = 0x0403F31E
LUT_SITE2 = 0x0403F7B6
LUT_SITE_ORIG = 0xFB37F7FF
LUT_SITE2_ORIG = 0xB8EBF7FF


def ck(ok, what, detail=""):
    if ok:
        PASSES.append(what)
    else:
        FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    base = dict(FRAMES=8, HOLD=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=9, SEL=0,
                LUTPROBE=0, LUTHOOK=0)
    base.update(kw)
    return T.keyed_cfg(**base)


def mask_log(text: str):
    out = []
    for ln in text.replace("\r", "").splitlines():
        ln = re.sub(r"gxld=0x[0-9a-fA-F]+", "gxld=#", ln)
        out.append(ln)
    return out


def mask_file(data: bytes) -> bytes:
    return re.sub(rb"gxld=0x[0-9a-fA-F]+", b"gxld=#", bytes(data))


def words(m):
    return {"funnel": m.u32(N.FUNNEL), "mute2": m.u32(N.MUTE2_SITE),
            "ui": m.u32(N.UI_SITE), "osdoff": m.u32(N.OSDOFF_SITE),
            "lutA": m.u32(LUT_SITE), "lutB": m.u32(LUT_SITE2),
            "slot": m.u32(N.STUB_SLOT)}


def fly(payload, cfg, keys=()):
    m = N.boot(payload, cfg, audit=True)
    for w in keys:
        T.write_key(m, w)
        m.wrapper()
        T.write_key(m, 0)
        m.wrapper()
    return m


def scenario(tag, new, parent, cfg, keys=()):
    print("\n%s" % tag)
    a = fly(new, cfg, keys)
    b = fly(parent, cfg, keys)
    fa, fb = a.fb_snapshot(), b.fb_snapshot()
    ck(fa == fb, "%s: E1 the framebuffer is byte-identical" % tag,
       "" if fa == fb else "first diff at 0x%X"
       % next((k for k in range(len(fa)) if fa[k] != fb[k]), -1))
    ck(len(fa) == 0x384000, "%s: E1 the frame really was captured" % tag, "%d B" % len(fa))
    ck(a.writes == b.writes, "%s: E4 the store audit is identical (%d stores)" % (tag, len(a.writes)),
       "" if a.writes == b.writes else "%d vs %d" % (len(a.writes), len(b.writes)))
    wa, wb = words(a), words(b)
    ck(wa == wb, "%s: E3 every firmware patch word is identical" % tag,
       str({k: (hex(wa[k]), hex(wb[k])) for k in wa if wa[k] != wb[k]})[:160])
    ck(wa["lutA"] == LUT_SITE_ORIG and wa["lutB"] == LUT_SITE2_ORIG,
       "%s: E3 neither LUT apply branch was patched" % tag)
    ck(sorted(a.files) == sorted(b.files), "%s: E5 the card file set is identical" % tag,
       str(sorted(set(a.files) ^ set(b.files)))[:160])
    ck(all(mask_file(a.files[p]) == mask_file(b.files[p])
           for p in a.files if p in b.files and p != b"a:\\NOVAHOLD.CFG"),
       "%s: E5 every OUTPUT card file is byte-identical after masking gxld=" % tag)
    la, lb = mask_log(a.logtext()), mask_log(b.logtext())
    ck(la == lb, "%s: E2 the log is identical after masking gxld=" % tag,
       "" if la == lb else "first differing line: %r vs %r"
       % (next((x for x, y in zip(la, lb) if x != y), None),
          next((y for x, y in zip(la, lb) if x != y), None)))
    ck("wl=" not in a.logtext() and "strict=" not in a.logtext(),
       "%s: E6 no whitelist field is printed in REAL=0" % tag)
    ck(a.disp == b.disp == [], "%s: E6 no dispatcher recipe was sent" % tag, str(a.disp))
    ck(all(k not in a.logtext() and k not in b.logtext()
           for k in ("lutf=", "lutr=", "apbl=", "apfix=", "lutlr=", "lutlrn=", "lutprobe=")),
       "%s: E7 the LUT log block is absent in both flights" % tag)
    return a, b, la, lb


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv20.sealed.bin"))
    ap.add_argument("--parent", default=str(ROOT / "out" / "GX9LDR_NAVV19.BIN"))
    a = ap.parse_args()
    new = Path(a.bin).read_bytes()
    parent = Path(a.parent).read_bytes()
    ck(new[:4] == b"GXLD" and parent[:4] == b"GXLD", "both images are GXLD payloads")
    ck(new != parent, "navv20 and navv19 are different images (the LUT code really changed)")

    cfg = cfg_of()
    scenario("E-REAL0 boot", new, parent, cfg)
    scenario("E-REAL0 keys", new, parent, cfg,
             [T.M_DOWN, 0, T.M_DOWN, 0, T.M_UP, 0, T.M_SET, 0, T.M_SET, 0, T.M_BACK])
    for page in (0, 3, 9, 10, 12):
        c = cfg_of(PAGE=page, SEL=2)
        scenario("E-REAL0 page %d" % page, new, parent, c, [T.M_SET, 0, T.M_SET, 0, T.M_BACK])

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d checks: with LUTHOOK=0 LUTPROBE=0 navv20 is navv19 byte for byte (frame, "
          "log, patch words, stores, card files); neither LUT branch is touched." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
