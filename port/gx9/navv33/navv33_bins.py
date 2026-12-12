#!/usr/bin/env python3
r"""navv33_bins.py -- the two-BIN comparison machinery the navv33 equivalence suites share.

navv33 is a MERGE of two branches of navv28, so "is the merge lossless" has two directional
answers and neither one is a re-implementation:

    AWAY=0                     == the released navv32 BIN, byte for byte   (test_navv33_equiv.py)
    AWAY=1 with no LUTSLOT     == the released navv31 BIN, byte for byte   (test_navv33_vs31.py)

Both use the ONE unicorn machine (navv33_harness), boot the two real BINs on the same card, run
the same keys/exchanges and compare: the framebuffer window, the whole-space store audit, every
firmware patch word, the two LUT section images, the card file set, every OUTPUT card file (the
per-image gxld= value masked) and the file-I/O counters, plus the log line for line.

The only values that legitimately differ between the merged image and ONE of its parents:

  gxld=0x....    the image's own seal address -- per-BIN by construction, masked everywhere.
  NAVV31/NAVV33  the beacon's first token (navv33 renames it).  This is the one string the merge
                 deliberately changes, and it is masked so the rest of the beacon line still has to
                 match, field for field.

usage: imported by test_navv33_equiv.py / test_navv33_vs31.py
"""
from __future__ import annotations

import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))

import navv33_harness as H                                  # noqa: E402
import test_novanav_keys as T                               # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC,   # noqa: E402
                               UC_ARM_REG_R0, UC_ARM_REG_SP)

LUT_PATH = b"a:\\NOVALUT.BIN"
SAFE_PATH = b"a:\\GX9SAFE.TXT"
LUT_STUB = 0x03E9F0EC
LUT_IMG0 = 0x0738D028
LUT_IMG1 = 0x0739D888
SEC_OFF = 0x14E4
# navv32's log vocabulary: only a card that spelled a slot may print it on both sides.
SLOT_TOKENS = ("lutslot=", "lutfile=", "lutfallback=")
# navv33's AWAY vocabulary: must never appear on an AWAY=0 card (the equivalence is stricter).
AWAY_TOKENS = ("awaytap=", "awayseen=", "awayfn2=", "awaypix=", "awaydb=", "awayboth=",
               "awaylog=", "away=1")


def cfg_of(**kw):
    """a navv19-era card: not one navv26/navv28-only key (keeps cfg= comparable across parents)."""
    base = dict(FRAMES=20, HOLD=0, PROBE=0, DRAW=1, INTACT=1, RERENDER=0,
                FUSE=0, SAFE=0, IDGATE=0, REAL=0, P9REAL=0, P23L1=0, PAGE=9, SEL=0)
    base.update(kw)
    return T.keyed_cfg(**base)


def mask_text(text: str, mask_cfg: bool = False) -> list:
    out = []
    for ln in text.replace("\r", "").splitlines():
        ln = re.sub(r"gxld=0x[0-9a-fA-F]+", "gxld=#", ln)
        ln = re.sub(r"NAVV3[13]", "NAVV3X", ln)          # the beacon's first token only
        if mask_cfg:
            ln = re.sub(r"cfg=\d+", "cfg=#", ln)
        out.append(ln)
    return out


def mask_file(data: bytes, mask_cfg: bool = False) -> bytes:
    out = re.sub(rb"gxld=0x[0-9a-fA-F]+", b"gxld=#", bytes(data))
    out = re.sub(rb"NAVV3[13]", b"NAVV3X", out)
    if mask_cfg:
        out = re.sub(rb"cfg=\d+", b"cfg=#", out)
    return out


def fly(payload, cfg, keys=(), files=None, plant=None, post=None):
    m = H.Machine(payload, cfg)
    for p, d in (files or {}).items():
        m.files[p] = bytearray(d)
    T.write_key(m, 0)
    for addr, word in (plant or {}).items():
        m.uc.mem_write(addr, struct.pack("<I", word))
    m.start_audit()
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    for w in keys:
        T.write_key(m, w)
        m.wrapper()
        T.write_key(m, 0)
        m.wrapper()
    if post is not None:
        post(m)
    return m


def section_bytes(m, img):
    return bytes(m.uc.mem_read(img + SEC_OFF, 0xB78))


def fire_apply(m, sec_addr, lr_ret):
    uc = m.uc
    uc.reg_write(UC_ARM_REG_SP, H.H.STACK_TOP)
    uc.reg_write(UC_ARM_REG_R0, sec_addr)
    uc.reg_write(UC_ARM_REG_LR, lr_ret)
    uc.emu_start(LUT_STUB | 1, lr_ret & ~1, count=2_000_000)
    return uc.reg_read(UC_ARM_REG_PC)


def compare(tag, nave, parent, ca, cb, ck, keys=(), files=None, plant=None, mask_cfg=False,
            slots=False, away=False, post=None):
    """boot navv33 and one parent on the same card; ck() every comparison the delivery rests on.

    slots=True marks a card that spells LUTSLOT/LUTNAME: such a card MUST print the slot fields
    on both sides (they are navv32 vocabulary, so on an AWAY=0 card the two images still have to
    agree byte for byte -- the token is simply legitimate there).
    away=True marks an AWAY=1 card (the navv31 comparison): the AWAY log vocabulary is expected,
    and X1b (no AWAY token on an AWAY=0 card) does not apply.
    post= is an extra driver step both flights run after the keys (holds, watchdog ticks).
    """
    print("\n%s" % tag)
    a = fly(nave, ca, keys, files, plant, post)
    b = fly(parent, cb, keys, files, plant, post)
    fa, fb = a.fb_after(), b.fb_after()
    dif = next((k for k in range(min(len(fa), len(fb))) if fa[k] != fb[k]), -1) if fa != fb else -1
    ck(fa == fb, "%s: E1 the framebuffer window is byte-identical" % tag,
       "" if fa == fb else "first diff at 0x%X" % dif)
    ck(len(fa) == (0x0A200000 - 0x09A00000), "%s: E1 the frame really was captured" % tag,
       "%d B" % len(fa))
    ck(a.writes == b.writes, "%s: E4 the mirror-window store audit is identical (%d stores)"
       % (tag, len(a.writes)), "" if a.writes == b.writes else "%d vs %d"
       % (len(a.writes), len(b.writes)))
    aa = [(w[0], w[1]) for w in (a.audit or [])]
    ab = [(w[0], w[1]) for w in (b.audit or [])]
    ck(aa == ab, "%s: E4 the whole-space store audit is identical (%d stores)" % (tag, len(aa)),
       "" if aa == ab else "%d vs %d stores; first diff at %s" % (
           len(aa), len(ab), next((i for i, (x, y) in enumerate(zip(aa, ab)) if x != y), "-")))
    wa, wb = a.site_words(), b.site_words()
    ck(wa == wb, "%s: E3 every firmware patch word is identical" % tag,
       str({k: (hex(wa[k]), hex(wb[k])) for k in wa if wa[k] != wb[k]})[:160])
    sa = [section_bytes(a, LUT_IMG0), section_bytes(a, LUT_IMG1)]
    sb = [section_bytes(b, LUT_IMG0), section_bytes(b, LUT_IMG1)]
    ck(sa == sb, "%s: E6 the two LUT section images are byte-identical (0xB78 B each)" % tag,
       "" if sa == sb else "kind%d differs" % next((k for k in (0, 1) if sa[k] != sb[k]), -1))
    ck(a.io == b.io, "%s: E5 the file-I/O counters are identical" % tag,
       str({k: v for k, v in a.io.items() if b.io.get(k) != v})[:160])
    ck(sorted(a.files) == sorted(b.files), "%s: E5 the card file set is identical" % tag,
       str(sorted(set(a.files) ^ set(b.files)))[:160])
    outs = [p for p in a.files if p in b.files and p != b"a:\\NOVAHOLD.CFG"]
    bad = [p for p in outs if mask_file(a.files[p], mask_cfg) != mask_file(b.files[p], mask_cfg)]
    ck(not bad, "%s: E5 every OUTPUT card file is byte-identical (gxld=/NAVV3x masked)" % tag,
       [p.decode() for p in bad])
    la, lb = mask_text(a.logtext(), mask_cfg), mask_text(b.logtext(), mask_cfg)
    ck(la == lb, "%s: E2 the log is identical after masking gxld=" % tag,
       "" if la == lb else "first differing line: %r vs %r"
       % (next((x for x, y in zip(la, lb) if x != y), None),
          next((y for x, y in zip(la, lb) if x != y), None)))
    if not slots:
        badtok = [t for t in SLOT_TOKENS if t in a.logtext()]
        ck(not badtok, "%s: X1 no slot token on a card that spells no LUTSLOT/LUTNAME" % tag,
           str(badtok))
    if not away:
        badtok = [t for t in AWAY_TOKENS if t in a.logtext()]
        ck(not badtok, "%s: X1b no AWAY token on an AWAY=0 card" % tag, str(badtok))
    return a, b


def cfg_count(text):
    mm = re.search(r"cfg=(\d+)", text)
    return int(mm.group(1)) if mm else -1
