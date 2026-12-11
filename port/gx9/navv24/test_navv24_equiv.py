#!/usr/bin/env python3
"""test_navv24_equiv.py -- navv24 with RAMFUSE=0 vs navv19: the same flight, byte for byte.

DELIVERY REQUIREMENT 1: "RAMFUSE=0 与 navv19 逐字节等价".  A payload BIN cannot be byte-identical
to its parent (navv24 adds the ramfuse module), so this suite pins the property that matters: the
FLIGHT is identical -- every frame, every firmware patch word, every card file the flight writes,
the whole log, and the loader_status block (navv24 must not read or write user[] at all with the
key absent or 0).

  E1 the frozen framebuffer (0x384000 B)
  E2 the log text after masking the one per-image value (`gxld=` is each image's own GXLD size)
  E3 every firmware patch word
  E4 the payload's own mirror-window store audit
  E5 the card file set and every OUTPUT file's bytes (NOVAHOLD.CFG is the test input)
  E6 loader_status.user[] is untouched by RAMFUSE=0 (both machines start with zeros and end with
     zeros), and no `ramfuse`/`fail=`/`kept=`/`bootok=` field appears in the log
  E7 the same equivalence for a card that explicitly spells RAMFUSE=0, and for a REAL=1 flight

usage: python port/gx9/navv24/test_navv24_equiv.py --bin port/gx9/navv24/out/navv24.sealed.bin \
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

import navv24_harness as R            # noqa: E402
import navv19_harness as N            # noqa: E402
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
    return {"funnel": m.u32(N.FUNNEL), "mute2": m.u32(N.MUTE2_SITE),
            "ui": m.u32(N.UI_SITE), "osdoff": m.u32(N.OSDOFF_SITE),
            "lut": m.u32(N.LUT_SITE), "slot": m.u32(N.STUB_SLOT)}


def fly(payload, cfg, keys=()):
    m = R.boot(payload, cfg)
    for w in keys:
        T.write_key(m, w)
        m.wrapper()
        T.write_key(m, 0)
        m.wrapper()
    return m


def scenario(tag, new, parent, cfg_new, cfg_old, keys=(), mask_cfg=False):
    print("\n%s" % tag)
    a = fly(new, cfg_new, keys)
    b = fly(parent, cfg_old, keys)
    fa, fb = a.fb_snapshot(), b.fb_snapshot()
    ck(fa == fb, "%s: E1 the framebuffer is byte-identical" % tag,
       "" if fa == fb else "first diff at 0x%X"
       % next((k for k in range(len(fa)) if fa[k] != fb[k]), -1))
    ck(len(fa) == 0x384000, "%s: E1 the frame really was captured" % tag, "%d B" % len(fa))
    ck(a.writes == b.writes, "%s: E4 the mirror-window store audit is identical (%d stores)"
       % (tag, len(a.writes)))
    wa, wb = words(a), words(b)
    ck(wa == wb, "%s: E3 every firmware patch word is identical" % tag,
       str({k: (hex(wa[k]), hex(wb[k])) for k in wa if wa[k] != wb[k]})[:160])
    ck(sorted(a.files) == sorted(b.files), "%s: E5 the card file set is identical" % tag,
       str(sorted(set(a.files) ^ set(b.files)))[:160])
    ck(all(mask_file(a.files[p], mask_cfg) == mask_file(b.files[p], mask_cfg)
           for p in a.files if p in b.files and p != H.CFG_PATH),
       "%s: E5 every OUTPUT card file is byte-identical after masking gxld=" % tag)
    la = mask_log(a.logtext(), mask_cfg)
    lb = mask_log(b.logtext(), mask_cfg)
    ck(la == lb, "%s: E2 the log is identical after masking gxld=" % tag,
       "" if la == lb else "first differing line: %r vs %r"
       % (next((x for x, y in zip(la, lb) if x != y), None),
          next((y for x, y in zip(la, lb) if x != y), None)))
    # E6: the RAM the fuse would use is untouched, and no RAMFUSE field leaked into the log
    ck(a.ls()[0x10:] == b"\x00" * 16, "%s: E6 loader_status.user[] is still zeros after the flight"
       % tag, a.ls()[0x10:].hex())
    ck(b.ls()[0x10:] == b"\x00" * 16, "%s: E6 the navv19 parent leaves it zeros too" % tag)
    ck(not any(x in "".join(la) for x in ("ramfuse", "bootok=", "kept=")),
       "%s: E6 the log carries no RAMFUSE field" % tag)
    ck(" fail=" not in "".join(la), "%s: E6 the log carries no fail= field" % tag)
    return a, b


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True, help="navv24 sealed BIN")
    ap.add_argument("--parent", required=True, help="navv19 sealed BIN")
    a = ap.parse_args()
    new = Path(a.bin).read_bytes()
    old = Path(a.parent).read_bytes()
    print("navv24 %d B vs navv19 %d B" % (len(new), len(old)))

    # ---- E7a: the default card (RAMFUSE spelled nowhere) ---------------------------------------
    scenario("E7a RAMFUSE absent", new, old, cfg_of(), cfg_of())

    # ---- E7b: a card that explicitly says RAMFUSE=0 --------------------------------------------
    # navv19 does not know the key, so it ignores the line (cfg= differs by exactly one key).
    scenario("E7b RAMFUSE=0 spelled", new, old,
             cfg_of(RAMFUSE=0), cfg_of(RAMFUSE=0), mask_cfg=True)

    # ---- E7c: a REAL=1 flight (the model the camera page is part of) ---------------------------
    scenario("E7c REAL=1", new, old,
             cfg_of(REAL=1, P0L1=1, PAGE=0), cfg_of(REAL=1, P0L1=1, PAGE=0))

    # ---- E7d: a draw-less flight (install, do not paint) ---------------------------------------
    scenario("E7d DRAW=0", new, old, cfg_of(DRAW=0), cfg_of(DRAW=0))

    # ---- E7e: key-driven exchanges -------------------------------------------------------------
    scenario("E7e three key presses", new, old, cfg_of(),
             cfg_of(), keys=(T.M_DOWN, T.M_DOWN, T.M_UP))

    # ---- the loader_status of the two machines: the first four words are the stub's, and the
    #      only difference is the image length (bytes_read) --------------------------------------
    ma = R.boot(new, cfg_of())
    mb = N.boot(old, cfg_of())
    sa, sb = ma.ls(), mb.rd(0x03E9F100, 32)
    ck(sa[0x00:0x04] == sb[0x00:0x04], "E6 open_rc is identical", sa[0:4].hex())
    ck(sa[0x08:0x0C] == sb[0x08:0x0C], "E6 ret is identical", sa[8:12].hex())
    ck(sa[0x0C:0x10] == sb[0x0C:0x10], "E6 tries is identical", sa[12:16].hex())
    ck(int.from_bytes(sa[4:8], "little") == len(new), "E6 bytes_read is navv24's own image length",
       str(int.from_bytes(sa[4:8], "little")))
    ck(int.from_bytes(sb[4:8], "little") == len(old), "E6 bytes_read is navv19's own image length")
    ck(sa[0x10:] == b"\x00" * 16 and sb[0x10:] == b"\x00" * 16,
       "E6 neither image writes user[] with the fuse off")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- RAMFUSE=0 / absent: frames, patch words, output files, log and the "
          "loader_status block are navv19's, byte for byte (after masking each image's own gxld=).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
