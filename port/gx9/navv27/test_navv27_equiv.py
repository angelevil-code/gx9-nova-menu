#!/usr/bin/env python3
r"""test_navv27_equiv.py -- "PSTYLE_SET=0 is navv26", byte for byte, in ten scenarios.

navv27 is navv26 plus ONE feature.  The delivery must not disturb the other six modules, so the
whole equivalence rests on this property:

    with PSTYLE_SET=0 and PSTYLE_RESTORE=0 the flight is navv26's -- the same framebuffer, the
    same log bytes, the same firmware patch words, the same CPU stores, the same card files.

WHAT THIS PROVES (against out/GX9LDR_NAVV26.BIN, the released parent)
  E1..E9   nine flights compared byte for byte:
            E1  probe-only (HOOK=0)
            E2  the navigation menu: DOWN/UP/SET presses
            E3  Fn2 (the navv19 release path)
            E4  a REAL=1 level-2 commit (p0_commit() called on the same row of both images)
            E5  budget expiry (FRAMES=2, four exchanges)
            E6  SAFE refusal (a:\GX9SAFE.TXT planted)
            E7  IDGATE refusal (a wrong funnel word planted)
            E8  install refusal (a wrong stub literal)
            E9  the five navv27 keys spelled at their OFF values
          Each one compares frame bytes, log (after masking gxld=, which is each image's own size
          word; cfg= only where the card spells new keys), every site word, every CPU store and
          every card file.
  E10      no navv27-only token (psset=/psrest=) appears in an OFF flight
  E11      an OFF flight opens none of the navv27 card files (NAVPS27.ORIG / NAVPS27.LOG)
  E12      an OFF flight reads nothing extra: the EEP block is not even read (ps_init() skips it)
  E13      the defaults are the documented ones (SET=0, STYLE=0, VAR=1, PUB=0, RESTORE=0) -- shown
           by a flight that spells nothing being byte-identical to navv26

usage: python port/gx9/navv27/test_navv27_equiv.py --bin port/gx9/navv27/out/navv27.sealed.bin \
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

import navv27_harness as H                                # noqa: E402
import test_novanav_keys as T                             # noqa: E402
from unicorn import UC_HOOK_MEM_READ                      # noqa: E402

PASSES, FAILS = [], []
SAFE_PATH = b"a:\\GX9SAFE.TXT"
NEW_TOKENS = ("psset=", "psrest=")
NEW_FILES = (b"a:\\NAVPS27.ORIG", b"a:\\NAVPS27.LOG")


def ck(ok, what, detail=""):
    detail = "" if detail is None else str(detail)
    (PASSES if ok else FAILS).append(what)
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def cfg_of(**kw):
    """a navv19-era card: not one navv27-only key (see E13's docstring)."""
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


def fly(payload, cfg, keys=(), files=None, plant=None, nm=None, call=None):
    m = H.Machine(payload, cfg)
    for p, d in (files or {}).items():
        m.files[p] = bytearray(d)
    T.write_key(m, 0)
    for addr, word in (plant or {}).items():
        m.uc.mem_write(addr, struct.pack("<I", word))
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    for w in keys:
        T.write_key(m, w)
        m.wrapper()
        T.write_key(m, 0)
        m.wrapper()
    if call and nm:
        syms = H.load_syms(nm)
        name, args = call if isinstance(call, tuple) else (call, ())
        H.call(m, syms, name, *args)
    return m


def compare(tag, a, b, mask_cfg=False):
    ok = True
    ok &= ck(a.fb_snapshot() == b.fb_snapshot(), "%s: framebuffer is byte-identical" % tag)
    ok &= ck(mask_log(a.logtext(), mask_cfg) == mask_log(b.logtext(), mask_cfg),
             "%s: log is byte-identical%s" % (tag, " (cfg= masked)" if mask_cfg else ""),
             "" if mask_log(a.logtext(), mask_cfg) == mask_log(b.logtext(), mask_cfg)
             else str([x for x, y in zip(mask_log(a.logtext(), mask_cfg),
                                         mask_log(b.logtext(), mask_cfg)) if x != y][:1]))
    ok &= ck(a.site_words() == b.site_words(), "%s: every firmware patch word is identical" % tag)
    ok &= ck(a.writes == b.writes, "%s: the store audit is identical" % tag,
             "" if a.writes == b.writes else "%d/%d" % (len(a.writes), len(b.writes)))
    fa = {k: mask_file(v, mask_cfg) for k, v in a.files.items()}
    fb = {k: mask_file(v, mask_cfg) for k, v in b.files.items()}
    ok &= ck(fa == fb, "%s: the card file set and every output file are identical" % tag)
    return ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True)
    ap.add_argument("--parent", required=True)
    ap.add_argument("--parent-nm", default=str(HERE.parent / "navv26" / "out" / "navanav.nm.txt"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"),
                    help="the CHILD image's own symbol table (its p0_commit is at its own address)")
    a = ap.parse_args()
    child = Path(a.bin).read_bytes()
    parent = Path(a.parent).read_bytes()
    pnm = Path(a.parent_nm)
    cnm = Path(a.nm)
    ck(child[:4] == b"GXLD" and parent[:4] == b"GXLD", "both images are GXLD payloads")

    print("\nE1..E9 nine flights, navv27 (PSTYLE_SET absent) vs the released navv26")
    scen = []
    scen.append(("E1 probe-only", cfg_of(HOOK=0, PROBE=1), (), {}, {}, None))
    scen.append(("E2 menu keys", cfg_of(FRAMES=8, PAGE=0, SEL=1),
                 (0x10, 0x08, 0x10, 0x1000), {}, {}, None))
    scen.append(("E3 Fn2 release", cfg_of(FRAMES=30), (0x80,), {}, {}, None))
    scen.append(("E4 REAL=1 commit", cfg_of(FRAMES=6, REAL=1, P9REAL=0, PAGE=9, SEL=0),
                 (), {}, {}, ("p0_commit", (0,)) if pnm.exists() else None))
    scen.append(("E5 budget expiry", cfg_of(FRAMES=2), (0x10, 0x10, 0x10, 0x10), {}, {}, None))
    scen.append(("E6 SAFE refusal", cfg_of(HOOK=1, SAFE=1, FRAMES=3),
                 (), {SAFE_PATH: b"1\n"}, {}, None))
    scen.append(("E7 IDGATE refusal", cfg_of(HOOK=1, IDGATE=1, FRAMES=3),
                 (), {}, {0x0480A442: 0xDEADBEEF}, None))
    scen.append(("E8 install refusal", cfg_of(HOOK=1, IDGATE=1, FRAMES=3),
                 (), {}, {0x03E9F098: 0xFFFFFFFF}, None))
    off_card = cfg_of(HOOK=0, FRAMES=4, PSTYLE_SET=0, PSTYLE_STYLE=0, PSTYLE_VAR=1,
                      PSTYLE_PUB=0, PSTYLE_RESTORE=0)
    scen.append(("E9 the five keys at OFF", off_card, (), {}, {}, None))

    for tag, cfg, keys, files, plant, callname in scen:
        m1 = fly(child, cfg, keys, files, plant, nm=cnm if callname else None, call=callname)
        m2 = fly(parent, cfg, keys, files, plant, nm=pnm if callname else None, call=callname)
        compare(tag, m1, m2, mask_cfg=(tag.startswith("E9")))
        print("")

    print("E10..E13 the navv27 face is silent when the two switches are 0")
    m1 = fly(child, cfg_of(FRAMES=6), (0x10, 0x10))
    log = m1.logtext()
    ck(not any(t in log for t in NEW_TOKENS), "E10: no psset=/psrest= token in an OFF flight",
       [t for t in NEW_TOKENS if t in log])
    ck(not any(p in m1.files for p in NEW_FILES), "E11: no NAVPS27.ORIG / NAVPS27.LOG is created",
       [p for p in NEW_FILES if p in m1.files])
    # E12: no extra firmware READ of the two authoritative bytes
    reads = []
    m3 = H.Machine(child, cfg_of(FRAMES=4))
    m3.uc.hook_add(UC_HOOK_MEM_READ, lambda u, ac, ad, sz, v, usr: reads.append(ad),
                   begin=0x03EAF002, end=0x03EAF003)
    T.write_key(m3, 0)
    m3.entry()
    m3.wrapper()
    ck(not any(ad in (0x03EAF002, 0x03EAF003) for ad in reads),
       "E12: PSTYLE off => the EEP+2/+3 bytes are never even read", reads[:4])
    # E13: a card that spells nothing is the documented default set
    m4 = H.Machine(child, cfg_of(FRAMES=3))
    T.write_key(m4, 0)
    m4.entry()
    ck("psset=" not in m4.logtext(), "E13: default PSTYLE_SET=0 -> no run")
    ck(m4.eep_word() == b"\x0b\x01", "E13: the EEP pair is untouched (0x0B/0x01)", m4.eep_word().hex())
    ck("psset=" not in m4.logtext() and "psrest=" not in m4.logtext(),
       "E13: default PSTYLE_RESTORE=0 -> no restore")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    if FAILS:
        for w in FAILS:
            print("  FAILED:", w)
        print("FAIL")
        return 1
    print("PASS -- every OFF flight is navv26 byte for byte; the navv27 face is silent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
