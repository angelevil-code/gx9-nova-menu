#!/usr/bin/env python3
"""test_navv18_equiv.py -- navv18 vs navv17 with REAL=0: the same flight, byte for byte.

WHAT THIS PROVES (delivery requirement: REAL=0 behaves exactly like navv17)
  E1  the frozen framebuffer (0x384000 B)
  E2  the log text, after masking the one per-image value (`gxld=0x...` is each image's own
      GXLD size word); cfg= must be EQUAL because the test CFG spells no navv18 key
  E3  the firmware patch words
  E4  the store audit (every CPU store in the firmware window)
  E5  the card file set and their bytes
  E6  no dispatcher recipe, no camera page, no wl=/strict= field
  E7  a card that DOES spell WHITELIST_STRICT=1 is still navv17 in REAL=0: the only difference
      is cfg= (one more recognised key) and it is asserted, not normalised away silently.

The same key sequences are driven into both machines.  This is the REAL=0 half of the write
gate's safety: the gate code cannot change a zero-write flight.

usage: python port/gx9/navv18/test_navv18_equiv.py --bin port/gx9/navv18/out/navv18.sealed.bin \
                                                    --navv17 out/GX9LDR_NAVV17.BIN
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
sys.path.insert(0, str(HERE))

import navv18_harness as N            # noqa: E402
import navv12_harness as P            # noqa: E402
import test_novanav_keys as T         # noqa: E402

H = T.H
PASSES, FAILS = [], []


def ck(ok, what, detail=""):
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    base = dict(FRAMES=8, HOLD=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=9, SEL=0)
    base.update(kw)
    return T.keyed_cfg(**base)


def mask_log(text: str, mask_cfg: bool = False):
    """drop the per-image GXLD size word (and cfg= only when the test expects the new key)."""
    out = []
    for ln in text.replace("\r", "").splitlines():
        ln = re.sub(r"gxld=0x[0-9a-fA-F]+", "gxld=#", ln)
        if mask_cfg:
            ln = re.sub(r"cfg=\d+", "cfg=#", ln)
        out.append(ln)
    return out


def mask_file(data: bytes, mask_cfg: bool = False) -> bytes:
    """a:\\NOVAHOLD.LOG embeds the image's own gxld= word; mask it for the byte comparison."""
    out = re.sub(rb"gxld=0x[0-9a-fA-F]+", b"gxld=#", bytes(data))
    if mask_cfg:
        out = re.sub(rb"cfg=\d+", b"cfg=#", out)
    return out


def words(m):
    return {"funnel": m.u32(N.FUNNEL), "mute2": m.u32(N.MUTE2_SITE),
            "ui": m.u32(N.UI_SITE), "osdoff": m.u32(N.OSDOFF_SITE),
            "lut": m.u32(N.LUT_SITE), "slot": m.u32(N.STUB_SLOT)}


def fly(payload, cfg, keys=()):
    m = N.boot(payload, cfg)
    for w in keys:
        T.write_key(m, w)
        m.wrapper()
        T.write_key(m, 0)
        m.wrapper()
    return m


def scenario(tag, nav18, nav17, cfg18, cfg17, keys=(), mask_cfg=False):
    print("\n%s" % tag)
    a = fly(nav18, cfg18, keys)
    b = fly(nav17, cfg17, keys)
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
    ck(sorted(a.files) == sorted(b.files), "%s: E5 the card file set is identical" % tag,
       str(sorted(set(a.files) ^ set(b.files)))[:160])
    # NOVAHOLD.CFG is the TEST INPUT (E7 deliberately differs by one key), not payload output:
    # every file the flight itself writes/keeps is compared.
    ck(all(mask_file(a.files[p], mask_cfg) == mask_file(b.files[p], mask_cfg)
           for p in a.files if p in b.files and p != b"a:\\NOVAHOLD.CFG"),
       "%s: E5 every OUTPUT card file is byte-identical after masking gxld=" % tag)
    ra, rb = a.logtext(), b.logtext()
    la, lb = mask_log(ra, mask_cfg), mask_log(rb, mask_cfg)
    ck(la == lb, "%s: E2 the log is identical after masking gxld=" % tag,
       "" if la == lb else "first differing line: %r vs %r"
       % (next((x for x, y in zip(la, lb) if x != y), None),
          next((y for x, y in zip(la, lb) if x != y), None)))
    ck("wl=" not in a.logtext() and "strict=" not in a.logtext(),
       "%s: E6 no whitelist field is printed in REAL=0" % tag)
    ck(a.disp == b.disp == [], "%s: E6 no dispatcher recipe was sent" % tag, str(a.disp))
    return a, b, la, lb, ra, rb


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv18.sealed.bin"))
    ap.add_argument("--navv17", default=str(ROOT / "out" / "GX9LDR_NAVV17.BIN"))
    a = ap.parse_args()
    nav18 = Path(a.bin).read_bytes()
    nav17 = Path(a.navv17).read_bytes()
    ck(nav18[:4] == b"GXLD" and nav17[:4] == b"GXLD", "both images are GXLD payloads")

    cfg = cfg_of()
    scenario("E-REAL0 boot", nav18, nav17, cfg, cfg)
    scenario("E-REAL0 keys", nav18, nav17, cfg, cfg,
             [T.M_DOWN, 0, T.M_DOWN, 0, T.M_UP, 0, T.M_SET, 0, T.M_SET, 0, T.M_BACK])
    # every page of the model, including the pages navv18 would have made live in REAL=1
    for page in (0, 3, 9, 10, 12):
        c = cfg_of(PAGE=page, SEL=2)
        scenario("E-REAL0 page %d" % page, nav18, nav17, c, c, [T.M_SET, 0, T.M_SET, 0, T.M_BACK])
    # E7: an old navv17 card + the new key; REAL=0 must still be inert
    c18 = cfg_of(WHITELIST_STRICT=1)
    c17 = cfg_of()
    a18, b17, la, lb, ra, rb = scenario("E7 strict key on a REAL=0 card", nav18, nav17, c18, c17,
                                        [T.M_SET, 0, T.M_DOWN, 0, T.M_SET, 0, T.M_BACK],
                                        mask_cfg=True)
    # the only allowed difference is cfg= (navv18 recognised exactly one more key)
    c17_txt = [ln for ln in rb.splitlines() if "cfg=" in ln]
    c18_txt = [ln for ln in ra.splitlines() if "cfg=" in ln]
    try:
        n17 = int(re.search(r"cfg=(\d+)", " ".join(c17_txt)).group(1))
        n18 = int(re.search(r"cfg=(\d+)", " ".join(c18_txt)).group(1))
    except AttributeError:
        n17 = n18 = -1
    ck(n18 == n17 + 1, "E7: the new key is recognised exactly once (cfg 17->18)", "%d/%d" % (n17, n18))
    strip = lambda lines: [re.sub(r"cfg=\d+", "cfg=#", ln) for ln in lines]
    ck(strip(la) == strip(lb), "E7: after masking cfg= and gxld= the flights are identical",
       "differs")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d checks: REAL=0 is navv17 byte for byte (frame, log, patch words, stores, "
          "card files); WHITELIST_STRICT is inert when REAL=0." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
