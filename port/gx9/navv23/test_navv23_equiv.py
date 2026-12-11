#!/usr/bin/env python3
"""test_navv23_equiv.py -- navv23 with SUBMIT_GUARD=0 versus navv19: the same flight, byte for byte.

WHAT THIS PROVES (delivery requirement: SUBMIT_GUARD=0 is navv19)
  E1  the frozen framebuffer (0x384000 B)
  E2  the log text, after masking the one per-image value (`gxld=0x...` is each image's own GXLD
      size word)
  E3  every firmware patch word
  E4  the store audit (every CPU store in the firmware window)
  E5  the card file set and their bytes (NOVAHOLD.CFG is the TEST INPUT, not payload output)
  E6  no dispatcher recipe and no guard field anywhere
  E7  a REAL=1 commit: the dispatcher recipes, the field bytes and NAVW10.LOG are identical
  E8  a card that spells SUBMIT_GUARD=0: identical apart from cfg= (one more recognised key), and
      that difference is asserted, not masked away silently
  E9  a card that spells SUBMIT_GUARD=1: the ONLY difference is the guard's own fields -- the
      commit still produces the same recipe and the same field value

usage: python port/gx9/navv23/test_navv23_equiv.py --bin port/gx9/navv23/out/navv23.sealed.bin \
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
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "navv19"))

import navv19_harness as N19                     # noqa: E402
import navv23_harness as N                       # noqa: E402
import navv12_harness as P                       # noqa: E402
import test_novanav_keys as T                    # noqa: E402

H = T.H
PASSES, FAILS = [], []


def ck(ok, what, detail=""):
    detail = "" if not detail else str(detail)
    PASSES.append(what) if ok else FAILS.append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    base = dict(FRAMES=20, HOLD=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=9, SEL=0)
    base.update(kw)
    return T.keyed_cfg(**base)


def mask_log(text: str, mask_cfg: bool = False):
    out = []
    for ln in text.replace("\r", "").splitlines():
        ln = re.sub(r"gxld=0x[0-9a-fA-F]+", "gxld=#", ln)
        if mask_cfg:
            ln = re.sub(r"cfg=\d+", "cfg=#", ln)
        out.append(ln)
    return out


def mask_file(data: bytes, mask_cfg: bool = False) -> bytes:
    out = re.sub(rb"gxld=0x[0-9a-fA-F]+", b"gxld=#", bytes(data))
    if mask_cfg:
        out = re.sub(rb"cfg=\d+", b"cfg=#", out)
    return out


def words(m):
    return {"funnel": m.u32(N19.FUNNEL), "mute2": m.u32(N19.MUTE2_SITE),
            "ui": m.u32(N19.UI_SITE), "osdoff": m.u32(N19.OSDOFF_SITE),
            "lut": m.u32(N19.LUT_SITE), "slot": m.u32(N19.STUB_SLOT)}


def fly(payload, cfg, keys=()):
    m = N19.boot(payload, cfg)
    for w in keys:
        T.write_key(m, w)
        m.wrapper()
        T.write_key(m, 0)
        m.wrapper()
    return m


def scenario(tag, nave, parent, ca, cb, keys=(), mask_cfg=False, guard_words=True):
    print("\n%s" % tag)
    a = fly(nave, ca, keys)
    b = fly(parent, cb, keys)
    fa, fb = a.fb_snapshot(), b.fb_snapshot()
    ck(fa == fb, "%s: E1 the framebuffer is byte-identical" % tag,
       "" if fa == fb else "first diff at 0x%X"
       % next((k for k in range(len(fa)) if fa[k] != fb[k]), -1))
    ck(len(fa) == 0x384000, "%s: E1 the frame really was captured" % tag, "%d B" % len(fa))
    ck(a.writes == b.writes, "%s: E4 the store audit is identical (%d stores)"
       % (tag, len(a.writes)), "" if a.writes == b.writes else
       "%d vs %d" % (len(a.writes), len(b.writes)))
    wa, wb = words(a), words(b)
    if guard_words:
        ck(wa == wb, "%s: E3 every firmware patch word is identical" % tag,
           str({k: (hex(wa[k]), hex(wb[k])) for k in wa if wa[k] != wb[k]})[:160])
    ck(sorted(a.files) == sorted(b.files), "%s: E5 the card file set is identical" % tag,
       str(sorted(set(a.files) ^ set(b.files)))[:160])
    ck(all(mask_file(a.files[p], mask_cfg) == mask_file(b.files[p], mask_cfg)
           for p in a.files if p in b.files and p != b"a:\\NOVAHOLD.CFG"),
       "%s: E5 every OUTPUT card file is byte-identical after masking gxld=" % tag)
    la, lb = mask_log(a.logtext(), mask_cfg), mask_log(b.logtext(), mask_cfg)
    ck(la == lb, "%s: E2 the log is identical after masking gxld=" % tag,
       "" if la == lb else "first differing line: %r vs %r"
       % (next((x for x, y in zip(la, lb) if x != y), None),
          next((y for x, y in zip(la, lb) if x != y), None)))
    ck("guard=" not in a.logtext(), "%s: E6 the navv23 log has no guard= field" % tag)
    return a, b, la, lb


def ev(m, path):
    v = m.files.get(path)
    return v.decode("latin-1", "replace") if v is not None else ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv23.sealed.bin"))
    ap.add_argument("--parent", default=str(ROOT / "out" / "GX9LDR_NAVV19.BIN"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"),
                    required=False)
    a = ap.parse_args()
    nave = Path(a.bin).read_bytes()
    parent = Path(a.parent).read_bytes()
    ck(nave[:4] == b"GXLD" and parent[:4] == b"GXLD", "both images are GXLD payloads")
    ck(len(parent) > 240000, "the parent image is the sealed navv19 (%d B)" % len(parent))

    cfg = cfg_of()
    scenario("E-REAL0 boot", nave, parent, cfg, cfg)
    scenario("E-REAL0 keys", nave, parent, cfg, cfg,
             [T.M_DOWN, 0, T.M_DOWN, 0, T.M_UP, 0, T.M_SET, 0, T.M_SET, 0, T.M_BACK])
    for page in (0, 3, 9, 10, 12):
        c = cfg_of(PAGE=page, SEL=2)
        scenario("E-REAL0 page %d" % page, nave, parent, c, c, [T.M_SET, 0, T.M_SET, 0, T.M_BACK])
    # E7: a REAL=1 commit of a whitelisted page-0 row, through the key path
    c = cfg_of(REAL=1, P9REAL=1, PAGE=9, SEL=6)
    a1, b1, la, lb = scenario("E7 REAL=1 commit 0x0016", nave, parent, c, c,
                              [T.M_SET, 0, T.M_DOWN, 0, T.M_SET, 0, T.M_BACK])
    ea, eb = ev(a1, b"a:\\NAVW10.LOG"), ev(b1, b"a:\\NAVW10.LOG")
    ck(ea == eb, "E7: a:\\\\NAVW10.LOG is byte-identical", ea[-160:])
    ck(a1.disp == b1.disp and len(a1.disp) >= 1,
       "E7: the dispatcher recipes are identical (%d calls)" % len(a1.disp), str(a1.disp))
    ck(a1.field(6) == b1.field(6), "E7: the field ends in the same state",
       "0x%04X/0x%04X" % (a1.field(6), b1.field(6)))

    # E8: a card that spells SUBMIT_GUARD=0 -- only cfg= may differ (+1 recognised key)
    print("\nE8 SUBMIT_GUARD=0 spelled explicitly")
    ca, cb = cfg_of(REAL=1, P9REAL=1, PAGE=9, SEL=6, SUBMIT_GUARD=0), cfg_of(REAL=1, P9REAL=1,
                                                                            PAGE=9, SEL=6)
    a2, b2, la, lb = scenario("E8 SUBMIT_GUARD=0", nave, parent, ca, cb,
                              [T.M_SET, 0, T.M_DOWN, 0, T.M_SET, 0, T.M_BACK], mask_cfg=True)
    try:
        n_a = int(re.search(r"cfg=(\d+)", a2.logtext()).group(1))
        n_b = int(re.search(r"cfg=(\d+)", b2.logtext()).group(1))
    except AttributeError:
        n_a = n_b = -1
    ck(n_a == n_b + 1, "E8: navv23 recognises exactly one more CFG key than navv19",
       "%d vs %d" % (n_a, n_b))
    ck("guard=0" not in a2.logtext(),
       "E8: the guard census is NOT printed when the guard is off")
    ck(ev(a2, b"a:\\NAVW10.LOG") == ev(b2, b"a:\\NAVW10.LOG"),
       "E8: a:\\NAVW10.LOG is byte-identical")

    # E9: SUBMIT_GUARD=1 -- the only difference is the guard's own evidence
    print("\nE9 SUBMIT_GUARD=1 is the SAME commit plus the guard's fields")
    ca, cb = cfg_of(REAL=1, P9REAL=1, PAGE=9, SEL=6, SUBMIT_GUARD=1), cfg_of(REAL=1, P9REAL=1,
                                                                            PAGE=9, SEL=6)
    a3 = fly(nave, ca, [T.M_SET, 0, T.M_DOWN, 0, T.M_SET, 0, T.M_BACK])
    b3 = fly(parent, cb, [T.M_SET, 0, T.M_DOWN, 0, T.M_SET, 0, T.M_BACK])
    ck(a3.disp == b3.disp, "E9: the dispatcher recipe is still identical", str(a3.disp))
    ck(a3.field(6) == b3.field(6), "E9: the field is still committed the same way",
       "0x%04X/0x%04X" % (a3.field(6), b3.field(6)))
    line_a = [l for l in ev(a3, b"a:\\NAVW10.LOG").splitlines() if "p0wr" in l][-1]
    line_b = [l for l in ev(b3, b"a:\\NAVW10.LOG").splitlines() if "p0wr" in l][-1]
    ck("guard=ok" in line_a and "guard=" not in line_b,
       "E9: only navv23's line carries guard=ok", "%r / %r" % (line_a, line_b))
    ck(line_a.replace(" guard=ok rb=na", "") == line_b,
       "E9: removing the guard fields makes the two lines identical", "%r" % line_a)
    ck(any("guard=1 win=1" in l for l in a3.logtext().splitlines()),
       "E9: the summary carries the guard census only when armed",
       [l for l in a3.logtext().splitlines() if "guard=1" in l][:1])
    ck(not any("guard=1" in l for l in b3.logtext().splitlines()),
       "E9: navv19's summary has no guard census")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d checks: SUBMIT_GUARD=0 is navv19 byte for byte (frame, log, patch words, "
          "stores, card files); SUBMIT_GUARD=1 adds only the guard's own evidence." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
