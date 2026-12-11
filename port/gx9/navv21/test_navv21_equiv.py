#!/usr/bin/env python3
"""test_navv21_equiv.py -- navv21 vs navv20 with LUTHOOK=0 LUTPROBE=0: the same flight.

WHAT THIS PROVES (delivery requirement: with both LUT switches off, navv21 is navv20)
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

usage: python port/gx9/navv21/test_navv21_equiv.py --bin port/gx9/navv21/out/navv21.sealed.bin \
                                                    --parent out/GX9LDR_NAVV20.BIN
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
sys.path.insert(0, str(HERE.parent / "navv19"))       # the proven harness (read-only)
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parent))

from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,  # noqa: E402
                               UC_ARM_REG_LR)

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


def call3(m, addr, a, b, c):
    uc = m.uc
    uc.reg_write(UC_ARM_REG_R0, a & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_R1, b & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_R2, c & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_LR, 0x06FFFFF0 | 1)
    uc.emu_start(addr | 1, 0x06FFFFF0, count=2_000_000)
    return uc.reg_read(UC_ARM_REG_R0)


def load_syms(path: Path) -> dict:
    out = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] in "Tt":
            out[parts[2]] = int(parts[0], 16)
    return out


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
    ck(all(k not in a.logtext() and k not in b.logtext()
           for k in ("lutstr=", "lutstrp=", "lutstrsrc=", "lutstrset=", "lutcfgw=", "lutlive=")),
       "%s: E7 the navv21 strength fields are absent in both flights" % tag)
    ck(b"LUTSTR" not in a.files.get(b"a:\\NOVAUI.CFG", b""),
       "%s: E7 a LUTHOOK=0 LUTPROBE=0 flight never wrote a strength rung" % tag)
    return a, b, la, lb


# ---------------------------------------------------------------------------------------------
# E8 is a MODEL comparison, not a framebuffer one: the Looks page's strength row deliberately shows
# five rungs instead of navv20's four, so its pixels MUST differ.  What must not differ is every
# other part of the page model, and the row's " *" state on a card that asks for no engine.
# ---------------------------------------------------------------------------------------------
def cstr(m, ptr, cap=96):
    out = bytearray()
    while len(out) < cap:
        b = bytes(m.rd(ptr + len(out), 1))
        if b == b"\x00":
            break
        out += b
    return out.decode("latin-1", "replace")


def call2(m, addr, a, b):
    uc = m.uc
    uc.reg_write(UC_ARM_REG_R0, a & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_R1, b & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_LR, 0x06FFFFF0 | 1)
    uc.emu_start(addr | 1, 0x06FFFFF0, count=2_000_000)
    return uc.reg_read(UC_ARM_REG_R0)


def e8_page_model(new, parent, syms_new, syms_old, cfg):
    print("\nE8: the Looks page model (the strength row is the ONE intended difference)")
    a = N.boot(new, cfg)
    b = N.boot(parent, cfg)
    ck(call2(a, syms_new["nav_page_rows"], 6, 0) == call2(b, syms_old["nav_page_rows"], 6, 0) == 3,
       "E8: both payloads show 3 rows on the Looks page")
    for r in range(3):
        la = cstr(a, call2(a, syms_new["nav_page_row_label"], 6, r))
        lb = cstr(b, call2(b, syms_old["nav_page_row_label"], 6, r))
        ck(la == lb, "E8: row %d label is unchanged (%r)" % (r, la))
    for r in (0, 1):
        pa = call2(a, syms_new["nav_page_row_preview"], 6, r)
        pb = call2(b, syms_old["nav_page_row_preview"], 6, r)
        ck(pa == pb == 0, "E8: row %d is a real row in both" % r)
        ca = call2(a, syms_new["nav_page_row_choices"], 6, r)
        cb = call2(b, syms_old["nav_page_row_choices"], 6, r)
        ck(ca == cb, "E8: row %d has the same value count (%d)" % (r, ca))
        va = [cstr(a, call3(a, syms_new["nav_page_row_value"], 6, r, i)) for i in range(ca)]
        vb = [cstr(b, call3(b, syms_old["nav_page_row_value"], 6, r, i)) for i in range(cb)]
        ck(va == vb, "E8: row %d value strings are unchanged (%r)" % (r, va))
    ck(call2(a, syms_new["nav_page_row_preview"], 6, 2) == 1,
       "E8: navv21 keeps row 2 a PREVIEW when LUTHOOK=0 (the same ' *' as navv20)")
    ck(call2(b, syms_old["nav_page_row_preview"], 6, 2) == 1,
       "E8: navv20's row 2 is a preview (the reference state)")
    ca = call2(a, syms_new["nav_page_row_choices"], 6, 2)
    cb = call2(b, syms_old["nav_page_row_choices"], 6, 2)
    ck(cb == 4 and ca == 5, "E8: row 2 has 4 rungs in navv20 and 5 in navv21 (the one intended change)",
       "%d vs %d" % (cb, ca))
    ck(call2(a, syms_new["lut3d_strength"], 0, 0) == 4,
       "E8: a card with no LUTSTR starts at rung 4 in navv21 (100%, navv20's behaviour)")
    return a, b


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv21.sealed.bin"))
    ap.add_argument("--parent", default=str(ROOT / "out" / "GX9LDR_NAVV20.BIN"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    ap.add_argument("--parent-nm", default=str(HERE.parent / "navv20" / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    new = Path(a.bin).read_bytes()
    parent = Path(a.parent).read_bytes()
    syms_new = load_syms(Path(a.nm))
    syms_old = load_syms(Path(a.parent_nm))
    ck("nav_page_row_label" in syms_new and "nav_page_row_label" in syms_old,
       "both payloads export the page-model accessors (the E8 comparison has symbols to call)")
    ck(new[:4] == b"GXLD" and parent[:4] == b"GXLD", "both images are GXLD payloads")
    ck(new != parent, "navv21 and navv20 are different images (the strength code really changed)")

    cfg = cfg_of()
    scenario("E-REAL0 boot", new, parent, cfg)
    scenario("E-REAL0 keys", new, parent, cfg,
             [T.M_DOWN, 0, T.M_DOWN, 0, T.M_UP, 0, T.M_SET, 0, T.M_SET, 0, T.M_BACK])

    # E8: the Looks page MODEL -- labels, liveness and every other row identical; only the strength
    # row's value count changed, on purpose.  (Its pixels therefore differ, which is why this is a
    # model comparison and not scenario().)
    e8_page_model(new, parent, syms_new, syms_old, cfg_of(PAGE=6, SEL=2))
    for page in (0, 3, 9, 10, 12):
        c = cfg_of(PAGE=page, SEL=2)
        scenario("E-REAL0 page %d" % page, new, parent, c, [T.M_SET, 0, T.M_SET, 0, T.M_BACK])

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d checks: with LUTHOOK=0 LUTPROBE=0 navv21 is navv20 byte for byte (frame, "
          "log, patch words, stores, card files); neither LUT branch is touched, and the strength "
          "row stays the ' *' preview navv20 showed." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
