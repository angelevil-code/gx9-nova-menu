#!/usr/bin/env python3
"""test_navv22_equiv.py -- navv22 vs navv19 when NO exit trigger is used: byte for byte.

Delivery requirement: "与其他开关的等价性：不触发上述任何动作时，行为与 navv19 逐字节等价."
The flights here never press the Exit row, never pull the card and never hold BACK+AFAE.  Two
scenarios bracket the claim:
  E-A  no release at all (3 exchanges, FRAMES=6000)
  E-B  the FRAMES budget releases the hold (8 exchanges) -- the OLD release path, which navv22
       reroutes through nova_release_run() but whose log/bytes must not change
And one negative definition:
  E-C  a card that spells EXITWATCH=1 is the ONLY case where the wd= field may appear; everything
       else in its log is still navv19's (the key is new, so cfg= differs by one recognised key).

Compared: E1 framebuffer, E2 log text (masking each image's own gxld= word), E3 every firmware
patch word, E4 the CPU store audit, E5 the card file set and bytes, E6 the absence of the new
fields, E7 the suppression counters, E8 the exit notice never painted.

usage: python port/gx9/navv22/test_navv22_equiv.py --bin ... --parent out/GX9LDR_NAVV19.BIN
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
sys.path.insert(0, str(HERE.parent / "novanav"))
sys.path.insert(0, str(HERE.parent / "navv19"))     # the REAL navv19 harness, not a copy

import navv22_harness as N            # noqa: E402
import navv19_harness as NV           # noqa: E402
import test_novanav_keys as T         # noqa: E402

PASSES, FAILS = [], []


def ck(ok, what, detail=""):
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    base = dict(FRAMES=6000, HOLD=0, SETTLE=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=0, SEL=0)
    base.update(kw)
    return T.keyed_cfg(**base)


def mask_log(text: str):
    return [re.sub(r"gxld=0x[0-9a-fA-F]+", "gxld=#", ln) for ln in text.replace("\r", "").splitlines()]


def mask_file(data: bytes) -> bytes:
    return re.sub(rb"gxld=0x[0-9a-fA-F]+", b"gxld=#", bytes(data))


def fly(harness, payload, cfg, wrappers=0, audit=False):
    m = harness.boot(payload, cfg, audit=audit)
    for _ in range(wrappers):
        m.wrapper()
    return m


def compare(tag, a, b):
    fa, fb = a.fb_snapshot(), b.fb_snapshot()
    ck(fa == fb, "%s E1: the frozen framebuffer is byte-identical" % tag,
       "" if fa == fb else "first diff at 0x%X" % next((k for k in range(len(fa)) if fa[k] != fb[k]), -1))
    ck(len(fa) == 0x384000, "%s E1: the frame really exists (345,600 B)" % tag, "%d" % len(fa))
    wa = {s: a.u32(s) for s in (N.FUNNEL, 0x0407F9AA, 0x041B4EE4, 0x041B5C2C, 0x03F6D5B4,
                                0x0403F31E, N.STUB_SLOT)}
    wb = {s: b.u32(s) for s in wa}
    ck(wa == wb, "%s E3: every firmware patch word is identical" % tag,
       str({hex(k): (hex(wa[k]), hex(wb[k])) for k in wa if wa[k] != wb[k]})[:180])
    ck(sorted(a.files) == sorted(b.files), "%s E5: the card file set is identical" % tag,
       str(sorted(set(a.files) ^ set(b.files)))[:160])
    ck(all(mask_file(a.files[p]) == mask_file(b.files[p]) for p in a.files if p in b.files
           and p != b"a:\\NOVAHOLD.CFG"),
       "%s E5: every OUTPUT card file is byte-identical after masking gxld=" % tag)
    la, lb = mask_log(a.logtext()), mask_log(b.logtext())
    ck(la == lb, "%s E2: the log is byte-identical after masking gxld=" % tag,
       "" if la == lb else "first diff: %r vs %r"
       % (next((x for x, y in zip(la, lb) if x != y), None),
          next((y for x, y in zip(la, lb) if x != y), None)))
    nv = a.logtext()
    ck(" wd=" not in nv and "exit=" not in nv and "cardgone=" not in nv and "\nsite=" not in nv,
       "%s E6: navv22 prints none of its new fields on a no-trigger flight" % tag)
    ck(N.logtok(a.logtext(), "suppressed") == NV.logtok(b.logtext(), "suppressed"),
       "%s E7: the suppression counters match" % tag)
    ck(a.logtext().count("NOVA removed") == 0 and b.logtext().count("NOVA removed") == 0,
       "%s E8: no exit notice was painted/logged" % tag)
    return la, lb


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv22.sealed.bin"))
    ap.add_argument("--parent", default=str(ROOT / "out" / "GX9LDR_NAVV19.BIN"))
    a = ap.parse_args()
    v22 = Path(a.bin).read_bytes()
    v19 = Path(a.parent).read_bytes()
    ck(v22[:4] == b"GXLD" and v19[:4] == b"GXLD", "both images are GXLD payloads")

    # E-A: no release at all, three exchanges
    print("\nE-A no release (3 exchanges)")
    c = cfg_of()
    m22 = fly(N, v22, c, wrappers=3, audit=True)
    m19 = fly(NV, v19, c, wrappers=3, audit=True)
    compare("E-A", m22, m19)
    ck(len(m22.acre) == 1, "E-A: navv22 created its watchdog task (one acre_tsk call)")
    ck(m19.acre == [] if hasattr(m19, "acre") else True, "E-A: navv19 calls no kernel task API")
    ck(m22.u32(N.FUNNEL) == m19.u32(N.FUNNEL) != N.FUNNEL_ORIG, "E-A: both holds are still patched")

    # E-B: the FRAMES budget releases the hold -- the OLD path through the ONE new function
    print("\nE-B budget release (FRAMES=8)")
    c = cfg_of(FRAMES=8)
    m22 = fly(N, v22, c, wrappers=12, audit=True)
    m19 = fly(NV, v19, c, wrappers=12, audit=True)
    la, lb = compare("E-B", m22, m19)
    ck("when=final" in m22.logtext(), "E-B: the budget release wrote a final section")
    ck(N.FUNNEL_ORIG == m22.u32(N.FUNNEL) == m19.u32(N.FUNNEL), "E-B: both funnels are restored")
    ck(N.logtok(m22.logtext(), "rel") == NV.logtok(m19.logtext(), "rel"),
       "E-B: the release verdict (rel=) is equal")
    # E4 store audit (same ranges on both machines)
    oa, ob = m22.outside_payload(), m19.outside_payload()
    oa2 = sorted((x[0], x[1]) for x in oa)
    ob2 = sorted((x[0], x[1]) for x in ob)
    ck(oa2 == ob2,
       "E-B E4: the CPU store audit names the same addresses/sizes (PC differs by code layout)",
       "%d vs %d" % (len(oa), len(ob)))

    # E-C: EXITWATCH=1 is the ONLY new field -- and navv19 ignores the unknown key
    print("\nE-C EXITWATCH=1 is inert for navv19")
    c22 = T.keyed_cfg(**{**dict(FRAMES=6000, HOLD=0, SETTLE=0, PROBE=0, DRAW=1, INTACT=1,
                               RERENDER=0, FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0,
                               P23L1=0, PAGE=0, SEL=0), "EXITWATCH": 1})
    c19 = cfg_of()
    m22 = fly(N, v22, c22, wrappers=2)
    m19 = fly(NV, v19, c19, wrappers=2)
    l22, l19 = m22.logtext(), m19.logtext()
    ck(" wd=1" in l22, "E-C: navv22 spells wd=1 when the card asked for EXITWATCH")
    ck(" wd=" not in l19, "E-C: navv19 has no wd= field (the unknown key is ignored)")
    rest22 = re.sub(r" wd=1|cfg=\d+", "", re.sub(r"gxld=0x[0-9a-fA-F]+", "gxld=#", l22))
    rest19 = re.sub(r"cfg=\d+", "", re.sub(r"gxld=0x[0-9a-fA-F]+", "gxld=#", l19))
    ck(rest22 == rest19, "E-C: removing wd= and cfg= makes the logs identical",
       "" if rest22 == rest19 else "differs")
    ck(m22.u32(N.FUNNEL) == m19.u32(N.FUNNEL), "E-C: the hook word is identical")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d checks: without an exit trigger navv22 is navv19 byte for byte "
          "(frame, log, patch words, stores, card files)." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
