#!/usr/bin/env python3
"""test_navv25_equiv.py -- navv25 with PSTYLE_PROBE=0 versus navv23: the same flight, byte for byte.

WHAT THIS PROVES (delivery requirement: PSTYLE_PROBE=0 is navv23)
  E1  the frozen framebuffer (0x384000 B)
  E2  the log text, after masking the one per-image value (`gxld=0x...` is each image's own GXLD
      size word)
  E3  every firmware patch word
  E4  the store audit (every CPU store in the firmware window)
  E5  the card file set and their bytes
  E6  no psprobe= field and no a:\\NAVPS.LOG anywhere
  E7  a REAL=1 commit: the dispatcher recipes, the field bytes and NAVW10.LOG are identical
  E8  a card that spells PSTYLE_PROBE=0: identical apart from cfg= (one more recognised key), and
      that difference is asserted, not masked away silently
  E8b a card that spells all three PSTYLE_* keys (=0/defaults): +3 recognised keys, nothing else
  E9  PSTYLE_PROBE=1 vs navv23: the SAME frozen frame and the SAME user-visible commit path; the
      ONLY differences are the probe's own line, its a:\\NAVPS.LOG, and the extra recognised keys

usage: python port/gx9/navv25/test_navv25_equiv.py --bin port/gx9/navv25/out/navv25.sealed.bin \\
                                                    --parent out/GX9LDR_NAVV23.BIN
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
sys.path.insert(0, str(HERE.parent / "navv23"))

import navv23_harness as N                       # noqa: E402
import navv19_harness as N19                     # noqa: E402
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


def mask_log(text: str, mask_cfg: bool = False, drop_ps: bool = False):
    out = []
    for ln in text.replace("\r", "").splitlines():
        ln = re.sub(r"gxld=0x[0-9a-fA-F]+", "gxld=#", ln)
        if mask_cfg:
            ln = re.sub(r"cfg=\d+", "cfg=#", ln)
        if drop_ps and ln.startswith("psprobe="):
            continue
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
    m = N.boot(payload, cfg)
    for w in keys:
        T.write_key(m, w)
        m.wrapper()
        T.write_key(m, 0)
        m.wrapper()
    return m


def ev(m, path):
    v = m.files.get(path)
    return v.decode("latin-1", "replace") if v is not None else ""


def scenario(tag, nave, parent, ca, cb, keys=(), mask_cfg=False):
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
    ck("psprobe=" not in a.logtext(), "%s: E6 the navv25 log has no psprobe= field" % tag)
    ck(b"a:\\NAVPS.LOG" not in a.files, "%s: E6 no a:\\NAVPS.LOG is written" % tag)
    return a, b, la, lb


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(HERE / "out" / "navv25.sealed.bin"))
    ap.add_argument("--parent", default=str(ROOT / "out" / "GX9LDR_NAVV23.BIN"))
    a = ap.parse_args()
    nave = Path(a.bin).read_bytes()
    parent = Path(a.parent).read_bytes()
    ck(nave[:4] == b"GXLD" and parent[:4] == b"GXLD", "both images are GXLD payloads")
    ck(len(parent) > 250000, "the parent image is the sealed navv23 (%d B)" % len(parent))
    ck(len(nave) > len(parent), "navv25 is the larger image (the probe code is new)",
       "%d vs %d" % (len(nave), len(parent)))

    cfg = cfg_of()
    scenario("E-REAL0 boot", nave, parent, cfg, cfg)
    scenario("E-REAL0 keys", nave, parent, cfg, cfg,
             [T.M_DOWN, 0, T.M_DOWN, 0, T.M_UP, 0, T.M_SET, 0, T.M_SET, 0, T.M_BACK])
    for page in (0, 3, 9, 10, 12):
        c = cfg_of(PAGE=page, SEL=2)
        scenario("E-REAL0 page %d" % page, nave, parent, c, c, [T.M_SET, 0, T.M_SET, 0, T.M_BACK])

    print("\nE7 REAL=1 commit: same dispatcher recipe, same field, same NAVW10.LOG")
    c = cfg_of(REAL=1, P9REAL=1, PAGE=9, SEL=6)
    a1, b1, la, lb = scenario("E7 REAL=1 commit 0x0016", nave, parent, c, c,
                              [T.M_SET, 0, T.M_DOWN, 0, T.M_SET, 0, T.M_BACK])
    ea, eb = ev(a1, b"a:\\NAVW10.LOG"), ev(b1, b"a:\\NAVW10.LOG")
    ck(ea == eb, "E7: a:\\\\NAVW10.LOG is byte-identical", ea[-160:])
    ck(a1.disp == b1.disp and len(a1.disp) >= 1,
       "E7: the dispatcher recipes are identical (%d calls)" % len(a1.disp), str(a1.disp))
    ck(a1.field(6) == b1.field(6), "E7: the field ends in the same state",
       "0x%04X/0x%04X" % (a1.field(6), b1.field(6)))

    print("\nE8 a card that spells PSTYLE_PROBE=0 -- only cfg= may differ (+1 recognised key)")
    ca, cb = cfg_of(REAL=1, P9REAL=1, PAGE=9, SEL=6, PSTYLE_PROBE=0), \
        cfg_of(REAL=1, P9REAL=1, PAGE=9, SEL=6)
    a2, b2, la, lb = scenario("E8 PSTYLE_PROBE=0", nave, parent, ca, cb,
                              [T.M_SET, 0, T.M_DOWN, 0, T.M_SET, 0, T.M_BACK], mask_cfg=True)
    try:
        n_a = int(re.search(r"cfg=(\d+)", a2.logtext()).group(1))
        n_b = int(re.search(r"cfg=(\d+)", b2.logtext()).group(1))
    except AttributeError:
        n_a = n_b = -1
    ck(n_a == n_b + 1, "E8: navv25 recognises exactly one more CFG key than navv23",
       "%d vs %d" % (n_a, n_b))
    ck("psprobe=" not in a2.logtext(), "E8: PSTYLE_PROBE=0 prints no psprobe= field")
    ck(ev(a2, b"a:\\NAVW10.LOG") == ev(b2, b"a:\\NAVW10.LOG"),
       "E8: a:\\\\NAVW10.LOG is byte-identical")
    ck(not [l for l in mask_log(a2.logtext(), True) if l.startswith("psprobe=")],
       "E8: masking cfg= makes the logs identical, and no psprobe line slipped in")

    print("\nE8b all three PSTYLE_* keys spelled, at their OFF defaults (+3 recognised keys)")
    ca = cfg_of(REAL=1, P9REAL=1, PAGE=9, SEL=6,
                PSTYLE_PROBE=0, PSTYLE_ITEM=0x001F, PSTYLE_VALUE=0)
    cb = cfg_of(REAL=1, P9REAL=1, PAGE=9, SEL=6)
    a2b, b2b, la, lb = scenario("E8b PSTYLE_* spelled", nave, parent, ca, cb,
                                [T.M_SET, 0, T.M_DOWN, 0, T.M_SET, 0, T.M_BACK], mask_cfg=True)
    try:
        n_a2 = int(re.search(r"cfg=(\d+)", a2b.logtext()).group(1))
        n_b2 = int(re.search(r"cfg=(\d+)", b2b.logtext()).group(1))
    except AttributeError:
        n_a2 = n_b2 = -1
    ck(n_a2 == n_b2 + 3, "E8b: navv25 recognises exactly three more CFG keys",
       "%d vs %d" % (n_a2, n_b2))
    ck(ev(a2b, b"a:\\NAVW10.LOG") == ev(b2b, b"a:\\NAVW10.LOG"),
       "E8b: a:\\\\NAVW10.LOG is byte-identical")
    ck("psprobe=" not in a2b.logtext(), "E8b: still no psprobe= field with PSTYLE_PROBE=0")
    ck(b"a:\\NAVPS.LOG" not in a2b.files, "E8b: still no a:\\NAVPS.LOG")

    print("\nE9 PSTYLE_PROBE=1: only the probe's own evidence differs")
    ca = cfg_of(REAL=1, P9REAL=1, PAGE=9, SEL=6, SUBMIT_GUARD=1, HOOK=1, FRAMES=8,
                PSTYLE_PROBE=1)
    cb = cfg_of(REAL=1, P9REAL=1, PAGE=9, SEL=6, SUBMIT_GUARD=1, HOOK=1, FRAMES=8)
    a3 = N.boot(nave, ca, real_dispatch=True, plant_guard_ram=True)
    b3 = N.boot(parent, cb, real_dispatch=True, plant_guard_ram=True)
    a3.wrapper()
    b3.wrapper()
    ck(a3.fb_snapshot() == b3.fb_snapshot(),
       "E9: the frozen frame is byte-identical BEFORE the probe runs (1st exchange)")
    a3.wrapper()
    b3.wrapper()
    a3.wrapper()
    b3.wrapper()
    fa, fb = a3.fb_snapshot(), b3.fb_snapshot()
    diff = [k for k in range(len(fa)) if fa[k] != fb[k]]
    # the ONLY intended screen difference is the probe's own toast on the hint row (ui.c:597,
    # HINTS_BASE=467 in a 720-row frame; the toast band is rows 444..480)
    ck(bool(diff) and min(diff) // 5120 >= 444 and max(diff) // 5120 < 480,
       "E9: the post-probe frame differs ONLY in the hint-row toast band (rows 444..480)",
       "%d bytes, rows %s..%s" % (len(diff), min(diff) // 5120 if diff else "-",
                                  max(diff) // 5120 if diff else "-"))
    ck(words(a3) == words(b3), "E9: every firmware patch word is identical",
       str({k: (hex(words(a3)[k]), hex(words(b3)[k]))
            for k in words(a3) if words(a3)[k] != words(b3)[k]})[:160])
    ck(ev(a3, b"a:\\NAVW10.LOG") == ev(b3, b"a:\\NAVW10.LOG"),
       "E9: a:\\NAVW10.LOG is byte-identical (the probe does not touch the user commit path)")
    la3 = mask_log(a3.logtext(), True, drop_ps=True)
    lb3 = mask_log(b3.logtext(), True, drop_ps=True)
    ck(la3 == lb3, "E9: after dropping psprobe= and masking cfg=, the logs are identical",
       "" if la3 == lb3 else "first diff: %r vs %r"
       % (next((x for x, y in zip(la3, lb3) if x != y), None),
          next((y for x, y in zip(la3, lb3) if x != y), None)))
    ck(any(l.startswith("psprobe=") for l in a3.logtext().splitlines()),
       "E9: navv25's summary carries the psprobe= line",
       [l for l in a3.logtext().splitlines() if l.startswith("psprobe=")][:1])
    ck(not any(l.startswith("psprobe=") for l in b3.logtext().splitlines()),
       "E9: navv23's summary has no psprobe= line")
    ps = a3.files.get(b"a:\\NAVPS.LOG")
    ck(ps is not None, "E9: navv25 wrote a:\\NAVPS.LOG")
    ck(ps is not None and b"pstyle=ok" in ps, "E9: the probe measured the 127 B and says ok")
    ck(b"a:\\NAVPS.LOG" not in b3.files, "E9: navv23 never writes a:\\NAVPS.LOG")
    ck(set(a3.files) - set(b3.files) == {b"a:\\NAVPS.LOG"}
       and set(b3.files) <= set(a3.files),
       "E9: the file set difference is exactly a:\\NAVPS.LOG",
       str(sorted(set(a3.files) - set(b3.files))))
    ck("psprobe=1 pst=1" in ev(a3, b"a:\\NOVAHOLD.LOG"),
       "E9: the probe line says pst=1 (armed), not hidden")
    ck(a3.disp == b3.disp, "E9: the dispatcher's user-visible recipe list is identical",
       "%d vs %d" % (len(a3.disp), len(b3.disp)))

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d checks: PSTYLE_PROBE=0 is navv23 byte for byte (frame, log, patch words, "
          "stores, card files); PSTYLE_PROBE=1 adds only its own evidence." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
