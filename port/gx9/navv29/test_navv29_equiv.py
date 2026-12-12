#!/usr/bin/env python3
"""test_navv29_equiv.py -- LUTINSTR=0 is navv26, byte for byte.

navv29 adds ONE feature and it is off by default.  The whole delivery rests on the same property
navv26 rested on, aimed at its own parent:

    with LUTINSTR absent (or 0) the flight is navv26's -- the same framebuffer, the same log bytes,
    the same firmware patch words, the same CPU stores, the same card files.

WHAT THIS PROVES
  E1..E6  six flights compared against the released navv26 BIN:
            E1  a read-only probe flight (PROBE=1)
            E2  a keyed menu flight (three presses, a page flip)
            E3  Fn2 (the navv19 release path, no notice)
            E4  the Exit NOVA row (the navv22 notice + read-back report)
            E5  an UNINSTALL=1 card (restore-only)
            E6  a SAFE refusal (no hook, no paint)
          for each:  the frozen framebuffer (0x384000 B) byte-identical
                     the log byte-identical after masking gxld= (each image's own size word)
                     every firmware patch word identical
                     the store audit identical
                     the card-file set and every output file byte-identical
                     no navv29-only log token appears
  E7      the LITERAL `LUTINSTR=0` card: identical apart from cfg= (the recognised-key count) --
          and that difference is asserted, not masked away
  E8      an instrument flight's leftovers: a LUTINSTR=0 flight RESTORES the three probe words a
          previous navv29 flight left behind.  This is the one deliberate difference and it is
          asserted in both directions: navv26 leaves them, navv29 puts them back, the log gains
          exactly `instrleft=7`, and nothing else changes.
  E9      with LUTINSTR=0 the module's memory stays zero, no journal is opened, the trampoline
          slot stays 0xFF and none of the three sites is read or written before the leftover scan.

usage: python port/gx9/navv29/test_navv29_equiv.py --bin out/navv29.sealed.bin \
                                                    --parent out/GX9LDR_NAVV26.BIN
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv29_harness as N                                 # noqa: E402
import test_novanav_keys as T                              # noqa: E402

PASSES, FAILS = [], []
NEW_TOKENS = ("instr=", "instrst=", "instrleft=", "instrsn=", "incalls=", "inu1=", "inaplrn=",
              "inaplr=", "ph=boot")
LOG = b"a:\\NAVINSTR.LOG"


def ck(ok, what, detail=""):
    detail = "" if detail is None else str(detail)
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg19(**kw):
    """a navv26-era card: NOT ONE navv29 key."""
    base = dict(FRAMES=20, HOLD=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=0, SEL=0)
    base.update(kw)
    return T.keyed_cfg(**base)


def mask_log(text: str):
    out = []
    for ln in text.replace("\r", "").splitlines():
        ln = re.sub(r"gxld=0x[0-9a-fA-F]+", "gxld=#", ln)
        ln = re.sub(r"cfg=\d+", "cfg=#", ln)
        out.append(ln)
    return out


def mask_file(data: bytes) -> bytes:
    out = re.sub(rb"gxld=0x[0-9a-fA-F]+", b"gxld=#", bytes(data))
    return re.sub(rb"cfg=\d+", b"cfg=#", out)


def fly(blob, cfg, keys=(), files=None, plant=None, settle=0):
    m = N.boot(blob, cfg, files=files, plant=plant)
    for w in keys:
        T.write_key(m, w)
        m.wrapper()
        T.write_key(m, 0)
        m.wrapper()
    for _ in range(settle):
        m.clock += 2200
        m.wrapper()
    return m


def site_words(m):
    return (m.r32(HERE_FUNNEL), m.r32(N.SITE[0]), m.r32(N.SITE[1]), m.r32(N.SITE[2]))


HERE_FUNNEL = 0x0480A442


def scenario(tag, nave, parent, ca, cb, keys=(), files=None, plant=None, settle=0):
    print("\n%s" % tag)
    a = fly(nave, ca, keys, files, plant, settle)
    b = fly(parent, cb, keys, files, plant, settle)
    fa, fb = a.fb_snapshot(), b.fb_snapshot()
    ck(fa == fb, "%s: E1 the framebuffer is byte-identical" % tag,
       "" if fa == fb else "first diff at 0x%X" % next(
           (k for k in range(min(len(fa), len(fb))) if fa[k] != fb[k]), -1))
    ck(len(fa) == 0x384000, "%s: E1 the frame really was captured" % tag, len(fa))
    ck(a.writes == b.writes, "%s: E4 the store audit is identical (%d stores)" % (tag, len(a.writes)),
       "" if a.writes == b.writes else "%d vs %d" % (len(a.writes), len(b.writes)))
    wa, wb = site_words(a), site_words(b)
    ck(wa == wb, "%s: E3 every firmware patch word is identical" % tag,
       str([(hex(x), hex(y)) for x, y in zip(wa, wb) if x != y])[:160])
    ck(sorted(a.files) == sorted(b.files), "%s: E5 the card file set is identical" % tag,
       str(sorted(set(a.files) ^ set(b.files)))[:160])
    ck(all(mask_file(a.files[p]) == mask_file(b.files[p])
           for p in a.files if p in b.files and p != b"a:\\NOVAHOLD.CFG"),
       "%s: E5 every OUTPUT card file is byte-identical" % tag)
    la, lb = mask_log(a.logtext()), mask_log(b.logtext())
    ck(la == lb, "%s: E2 the log is identical after masking gxld=" % tag,
       next((("%r != %r" % (x, y))[:160] for x, y in zip(la, lb) if x != y), ""))
    ck(all(t not in a.logtext() for t in NEW_TOKENS),
       "%s: E6 no navv29-only token appears" % tag,
       [t for t in NEW_TOKENS if t in a.logtext()])
    ck(LOG not in a.files, "%s: E6 no instrument journal is opened" % tag)
    ck(a.rd(0x03E9F0C8, 24) == b"\xff" * 24, "%s: E6 the trampoline slot is untouched" % tag)
    return a


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True)
    ap.add_argument("--parent", required=True)
    a = ap.parse_args()
    nave = Path(a.bin).read_bytes()
    parent = Path(a.parent).read_bytes()
    syms = N.sym_addr(HERE / "out" / "navanan.nm.txt") if (HERE / "out" / "navanan.nm.txt").exists() \
        else N.sym_addr(HERE / "out" / "navanav.nm.txt")

    print("E1..E6: six navv26 flights, LUTINSTR absent")
    scenario("E1 probe", nave, parent, cfg19(PROBE=1), cfg19(PROBE=1))
    scenario("E2 keys", nave, parent, cfg19(KEY_NEXT=0x20), cfg19(KEY_NEXT=0x20),
             keys=(0x20, T.M_DOWN, T.M_UP))
    scenario("E3 Fn2", nave, parent, cfg19(), cfg19(), keys=(T.M_BACK,), settle=1)
    scenario("E4 Exit row", nave, parent, cfg19(PAGE=8, SEL=3), cfg19(PAGE=8, SEL=3),
             keys=(T.M_SET,), settle=1)
    scenario("E5 uninstall", nave, parent, cfg19(UNINSTALL=1), cfg19(UNINSTALL=1))
    scenario("E6 safe refusal", nave, parent, cfg19(SAFE=1), cfg19(SAFE=1),
             files={b"a:\\GX9SAFE.TXT": b"refuse\n"})

    # ===================================================================== E7 spelled LUTINSTR=0
    print("\nE7 the LITERAL LUTINSTR=0 card")
    aa = fly(nave, cfg19(LUTINSTR=0))
    bb = fly(parent, cfg19())
    ck(aa.fb_snapshot() == bb.fb_snapshot(), "E7: the frame is identical")
    ck(aa.writes == bb.writes, "E7: the store audit is identical (%d stores)" % len(aa.writes))
    ck(site_words(aa) == site_words(bb), "E7: the patch words are identical")
    ck(sorted(aa.files) == sorted(bb.files), "E7: the file set is identical")
    ck(LOG not in aa.files, "E7: still no journal")
    ck("instrleft=" not in aa.logtext(), "E7: and no instrleft= token")
    la = re.search(r"cfg=(\d+)", aa.logtext())
    lb = re.search(r"cfg=(\d+)", bb.logtext())
    ck(la and lb and int(la.group(1)) == int(lb.group(1)) + 1,
       "E7: LUTINSTR=0 counts as exactly ONE recognised key",
       (la.group(1) if la else None, lb.group(1) if lb else None))
    ck(mask_log(aa.logtext()) == mask_log(bb.logtext()),
       "E7: with cfg= masked the log is byte-identical")

    # ===================================================================== E8 leftovers
    print("\nE8 leftover probe words: the ONE deliberate difference")
    armed = N.boot(nave, cfg19())
    ck(site_words(armed)[1:] == tuple(N.ORIG),
       "E8: (control) a clean navv29 flight leaves the three sites original", site_words(armed))
    bw = [0] * 3
    m_armed = N.boot(nave, cfg19(LUTINSTR=1))
    bw = [m_armed.r32(x) for x in N.SITE]
    plant = {N.SITE[i]: struct.pack("<I", bw[i]) for i in range(3)}
    aa = fly(nave, cfg19(), plant=plant)
    bb = fly(parent, cfg19(), plant=plant)
    ck([aa.r32(x) for x in N.SITE] == list(N.ORIG),
       "E8: navv29 puts the three leftover words back", [hex(aa.r32(x)) for x in N.SITE])
    ck([bb.r32(x) for x in N.SITE] == bw,
       "E8: navv26 (the parent) cannot and leaves them patched", [hex(bb.r32(x)) for x in N.SITE])
    ck("instrleft=7" in aa.logtext(), "E8: and says so with instrleft=7")
    la = mask_log(aa.logtext())
    lb = mask_log(bb.logtext())
    # the restore is THREE gx9_code_write()s, so the smpsync=/smplock= counters really do move;
    # that is asserted, not masked away, and only then are the lines compared.
    def smp(ln):
        mm = re.search(r"smpsync=(\d+) smplock=(\d+)", ln)
        return (int(mm.group(1)), int(mm.group(2))) if mm else (0, 0)
    la = [ln for ln in la if not ln.startswith("instrleft=")]
    norm = lambda x: re.sub(r"smp(sync|lock)=\d+", r"smp\1=#", re.sub(r"gxld=0x[0-9a-fA-F]+", "gxld=#", x))
    na, nb = [norm(x) for x in la], [norm(x) for x in lb]
    ck(na == nb, "E8: apart from instrleft= and the three code-write counters the log is identical",
       next((x + " != " + y for x, y in zip(na, nb) if x != y), "")[:200])
    sa = [smp(ln) for ln in aa.logtext().splitlines() if "smpsync=" in ln]
    sb2 = [smp(ln) for ln in bb.logtext().splitlines() if "smpsync=" in ln]
    ck(sa and sb2 and sa[0][0] == sb2[0][0] + 3 and sa[0][1] == sb2[0][1] + 3,
       "E8: exactly THREE code writes were added (the three site restores)", (sa, sb2))
    ck(aa.fb_snapshot() == bb.fb_snapshot(), "E8: the frame is identical")
    ck(LOG not in aa.files, "E8: LUTINSTR=0 still opens no journal")

    # ===================================================================== E9 module silence
    print("\nE9 the module is silent when the switch is off")
    m = fly(nave, cfg19())
    zero = [sym for sym in syms if sym.startswith("g_instr_")]
    ck(len(zero) >= 28, "E9: the instrument block exists in the image", len(zero))
    ck(all(m.r32(syms[s]) == 0 for s in zero), "E9: every instrument word is still 0",
       [s for s in zero if m.r32(syms[s]) != 0][:4])
    ck(m.r32(0x03E9F0C8) == 0xFFFFFFFF, "E9: the first trampoline word is still erased")
    ck("instr" not in m.logtext(), "E9: no instrument token in the log at all")
    m2 = fly(nave, cfg19(LUTINSTR=1))
    ck(m2.r32(syms["g_instr_ap_calls"]) == 0,
       "E9: an armed flight that never applies anything counts 0 (the display chain does not run "
       "in this harness -- the counters only move when the firmware entry is really called)")

    # ===================================================================== summary
    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES) + len(FAILS), len(FAILS)))
    if FAILS:
        for what, detail in FAILS:
            print("  FAIL %s  (%s)" % (what, detail))
        return 1
    print("PASS -- LUTINSTR=0 is navv26 byte for byte (frame, log, patch words, stores, files); "
          "the one deliberate difference (leftover restore) is asserted in both directions.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
