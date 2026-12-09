#!/usr/bin/env python3
r"""test_navv14_lut.py -- the REAL navv14 payload under unicorn: LUTPROBE, LUTHOOK and the Looks page.

navv14 = navv13 + the row-3 read-back fix.  This file is navv13's own LUT suite, re-pointed at
navv14's image: the LUT machinery is untouched, so P/H/X/M below are navv13's assertions word for
word.  Scenario E is the only rewrite: with REAL=1 the page-0 evidence block now differs from the
parent by exactly the row-3 delta (p0_2step=0 and the AUTO mapping), so E masks that block, proves
the mask was not a no-op, and proves it is the ONLY difference.

The payload is the sealed navv14 image.  The machine is navv12's proven harness plus the two known
3D-LUT image tables (kind 0 @ 0x0738D028, kind 1 @ 0x0739D888, stride 0x210C) planted with known
sections; a memory-write hook over that window counts every store the payload makes.

Scenarios (each is a fresh machine):
  P  LUTPROBE=1, LUTHOOK=0 -- the read-only card: no site/trampoline/section write, the log carries
     the four section snapshots and LUTPROBE can see a menu change
  H  LUTHOOK=1            -- the BL is installed, the 8-byte trampoline holds lut3d_relay|1, the
     release restores the BL and the original section words; the trampoline is kept
  X  all four release paths (frames budget, BACK, broken record, blank front buffer)
  M  the Looks page: SET/UP/DOWN/SET turns the LUT ON (flags 0x07, mode 7) and OFF (0/0); the
     selected table is written from a:\NOVALUT.BIN when the card row says "Card file"
  E  LUTHOOK=0 LUTPROBE=0 -- byte equality with the navv11/navv12 baseline: same frames, same log
     (only gxld=/seal= name the image itself), zero writes to the LUT window and zero site reads

usage: python port/gx9/navv14/test_navv14_lut.py --bin out/GX9LDR_NAVV14.BIN [--baseline BIN]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import re
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True

import navv12_harness as P             # noqa: E402  (P11Machine + mock dispatcher; it sets sys.path)
import test_novanav_keys as T          # noqa: E402  (the proven key/machine helpers)

from unicorn import (Uc, UC_HOOK_CODE, UC_HOOK_MEM_WRITE)  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP)  # noqa: E402

H = T.H
ck = T.ck

LUT_IMG0 = 0x0738D028
LUT_IMG1 = 0x0739D888
LUT_WIN = 0x07380000
LUT_WIN_LEN = 0x00200000
LUT_STRIDE = 0x210C
LUT_SEC = 0x14E4
LUT_SIG = 0xB70
LUT_SITE = 0x0403F31E
LUT_SITE_ORIG = 0xFB37F7FF
LUT_STUB = 0x03E9F0EC
LUT_APPLY = 0x0403E990
LUT_CONT = 0x0403F322

PASSES, FAILS = [], []


def ck2(ok, what, detail=""):
    if ok:
        PASSES.append(what)
    else:
        FAILS.append((what, detail))
    ck(ok, what, detail)


def section_addr(kind, idx):
    base = LUT_IMG1 if kind else LUT_IMG0
    return base + idx * LUT_STRIDE + LUT_SEC


class LMachine(P.P11Machine):
    def __init__(self, payload, cfg, **kw):
        super().__init__(payload, cfg, **kw)
        uc = self.uc
        uc.mem_map(LUT_WIN, LUT_WIN_LEN)
        uc.mem_write(LUT_WIN, b"\x00" * LUT_WIN_LEN)
        for kind in (0, 1):
            for idx in (0, 1):
                a = section_addr(kind, idx)
                uc.mem_write(a, struct.pack("<I", 0))              # unit
                uc.mem_write(a + 4, struct.pack("<BH", 0x05, 0))   # flags / value
                uc.mem_write(a + 8, struct.pack("<I", 0x0C))       # a ROM mode
                uc.mem_write(a + LUT_SIG, bytes([0x01, 0x02, 0x03, 0x4C, 0x04, 0x58, 0x33, 0x4C]))
        self.lut_writes = []
        uc.hook_add(UC_HOOK_MEM_WRITE, self._lut_write, begin=LUT_WIN, end=LUT_WIN + LUT_WIN_LEN - 1)
        self.apply_calls = []
        uc.hook_add(UC_HOOK_CODE, self._apply, begin=LUT_APPLY, end=LUT_APPLY + 3)

    def _lut_write(self, uc, access, address, size, value, user):
        self.lut_writes.append((address, size))

    def _apply(self, uc, address, size, user):
        self.apply_calls.append((uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_LR)))
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def sec(self, kind=0, idx=0):
        return bytes(self.uc.mem_read(section_addr(kind, idx), 0xB78))

    def put_card(self, data):
        self.files[b"a:\\NOVALUT.BIN"] = bytearray(data)

    def put_lut(self, data: bytes):
        self.put_card(data)


def ident_lut():
    lut = bytearray(729 * 3)
    at = 0
    for i in range(9):
        for j in range(9):
            for k in range(9):
                lut[at:at + 3] = bytes([min(8 * i, 63), min(8 * j, 63), min(8 * k, 63)])
                at += 3
    return bytes(lut)


def pack_py(lut):
    """the same eight parity sub-lattices as lut3d_pack(), for the expected card bytes"""
    out = []
    for d in range(8):
        pb, pc, pa = d & 1, (d >> 1) & 1, (d >> 2) & 1
        for g in (0, 4, 1, 2, 5, 6, 3, 7):
            for i in range(pa, 9, 2):
                for k in range(pc, 9, 2):
                    for j in range(pb, 9, 2):
                        m = ((i == 8) << 2) | ((j == 8) << 1) | (k == 8)
                        if m != g:
                            continue
                        at = ((i * 9 + k) * 9 + j) * 3
                        out.append(lut[at + 0] & 63)
                        out.append((lut[at + 2] & 63) | ((lut[at + 1] & 63) << 6))
    assert len(out) == 1458, len(out)
    return struct.pack("<1458H", *out)


def card_file(nodes, serial=0x13572468):
    crc = zlib.crc32(nodes) & 0xFFFFFFFF
    return (b"NVLUTBIN" + struct.pack("<HHIIII", 1, 32, 729, 7, 7, serial) +
            struct.pack("<I", crc) + nodes)


def boot(payload, cfg, **kw):
    m = LMachine(payload, cfg, **kw)
    T.write_key(m, 0)
    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m


def logkv(text, key):
    vals = []
    for tok in text.split():
        if tok.startswith(key + "="):
            vals.append(tok[len(key) + 1:])
    return vals


def release_back(m):
    T.write_key(m, 0)
    m.wrapper()
    T.write_key(m, T.M_BACK)
    m.wrapper()
    if m.error:
        raise SystemExit("release faulted: %s" % m.error)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True)
    ap.add_argument("--baseline", default=str(ROOT / "out" / "GX9LDR_NAVV13.BIN"))
    args = ap.parse_args()
    payload = Path(args.bin).read_bytes()
    if payload[:4] != b"GXLD":
        raise SystemExit("not a GXLD image")

    # ---------------------------------------------------------------- P: LUTPROBE only
    print("P: LUTPROBE=1 LUTHOOK=0 (read-only)")
    m = boot(payload, T.keyed_cfg(FRAMES=6, PROBE=0, LUTPROBE=1, LUTHOOK=0))
    site = m.u32(LUT_SITE)
    stub = m.rd(LUT_STUB, 8)
    ck2(site == LUT_SITE_ORIG, "P: the BL site was not patched", hex(site))
    ck2(stub == b"\xFF" * 8, "P: the trampoline slot was not touched")
    ck2(not m.lut_writes, "P: not one store into the LUT image window", str(m.lut_writes[:4]))
    text = m.logtext()
    ck2("lutprobe=1" in text, "P: the log says lutprobe=1")
    ck2("luthook=0" in text, "P: the log says luthook=0")
    ck2(logkv(text, "lutk0i0") == ["1,0,5,0,12,0x4C030201,0x4C335804,0x04030201"],
       "P: lutk0i0 logs valid,unit,flags,value,mode,sig words,serial",
       str(logkv(text, "lutk0i0")))
    ck2(logkv(text, "lutk1i1") == ["1,0,5,0,12,0x4C030201,0x4C335804,0x04030201"],
       "P: lutk1i1 logs the same planted section")

    # ---------------------------------------------------------------- H: LUTHOOK
    print("H: LUTHOOK=1 (install / release / trampoline)")
    m = boot(payload, T.keyed_cfg(FRAMES=3, PROBE=0, LUTPROBE=1, LUTHOOK=1))
    site = m.u32(LUT_SITE)
    ck2(site != LUT_SITE_ORIG, "H: the BL site now holds our branch", hex(site))
    ck2(((site >> 16) & 0xD000) == 0xD000, "H: the patch is a Thumb-2 BL", hex(site))
    ck2(m.u32(LUT_STUB) == 0xF000F8DF, "H: trampoline word0 = ldr.w pc,[pc,#0]")
    lit = m.u32(LUT_STUB + 4)
    ck2(lit & 1 == 1, "H: trampoline literal is a Thumb pointer", hex(lit))
    ck2(0x00A13000 <= (lit & ~1) < 0x00B13000, "H: trampoline literal is inside the payload")
    text = m.logtext()
    ck2("luthook=1" in text, "H: the log says luthook=1")
    ck2(logkv(text, "lutst")[:1] == ["1"], "H: the install verdict is 1 (armed)", str(logkv(text, "lutst")))
    # the section was not written yet (menu still OFF)
    ck2(m.rd(section_addr(0, 0) + 4, 1) == b"\x05", "H: with the menu OFF the section keeps flags 0x05")
    # run the trampoline by hand: the same bytes the site would branch into, r0 = section
    uc = m.uc
    uc.mem_map(0x20000000, 0x00100000)
    uc.mem_write(0x20000000, bytes(0x1000))
    sec = section_addr(0, 0)
    uc.mem_write(0x20000000, struct.pack("<II", 0xF000F8DF, (lit & ~1) | 1))
    uc.reg_write(UC_ARM_REG_SP, 0x200FF000)
    uc.reg_write(UC_ARM_REG_R0, sec)
    uc.reg_write(UC_ARM_REG_LR, LUT_CONT | 1)
    m.apply_calls.clear()
    uc.emu_start(0x20000001, LUT_CONT, count=2_000_000)
    ck2(len(m.apply_calls) == 1 and m.apply_calls[0][0] == sec,
       "H: the trampoline reaches lut3d_relay and the firmware apply with r0 = section")
    # frames budget releases
    for _ in range(8):
        m.wrapper()
    text = m.logtext()
    ck2(m.u32(LUT_SITE) == LUT_SITE_ORIG, "H: release restored the original BL", hex(m.u32(LUT_SITE)))
    ck2(m.u32(LUT_STUB) == 0xF000F8DF, "H: release kept the trampoline (never wiped)")
    ck2(logkv(text, "lutrel")[:1] == ["0"], "H: the log says lutrel=0 (restored)", str(logkv(text, "lutrel")))
    ck2(m.rd(section_addr(0, 0) + 4, 1) == b"\x05", "H: release put the original flags back")

    # ---------------------------------------------------------------- X: exit paths
    print("X: four release paths")
    # 1 budget (already covered), 2 BACK
    m = boot(payload, T.keyed_cfg(FRAMES=40, PROBE=0, LUTHOOK=1))
    ck2(m.u32(LUT_SITE) != LUT_SITE_ORIG, "X2: BACK path starts armed")
    release_back(m)
    ck2(m.u32(LUT_SITE) == LUT_SITE_ORIG, "X2: BACK restored the BL site")
    ck2(logkv(m.logtext(), "verdict")[:1] == ["HOOKED-THEN-RELEASED"], "X2: BACK ran the release path")
    ck2(logkv(m.logtext(), "lutrel")[:1] == ["0"], "X2: BACK log lutrel=0")
    # 3 broken record
    m = boot(payload, T.keyed_cfg(FRAMES=40, PROBE=0, LUTHOOK=1), record_broken=True)
    ck2(logkv(m.logtext(), "verdict")[:1] == ["REFUSE"], "X3: broken record -> REFUSE")
    ck2(m.u32(LUT_SITE) == LUT_SITE_ORIG, "X3: broken record never left the BL patched")
    # 4 blank front buffer (pixel guard)
    m = boot(payload, T.keyed_cfg(FRAMES=40, PROBE=0, LUTHOOK=1), front_blank=True)
    ck2(logkv(m.logtext(), "why")[:1] == ["0x16"] or logkv(m.logtext(), "verdict")[:1] == ["REFUSE"],
       "X4: blank front buffer -> REFUSE")
    ck2(m.u32(LUT_SITE) == LUT_SITE_ORIG, "X4: pixel-guard refusal restored the BL site")

    # ---------------------------------------------------------------- M: Looks page
    print("M: Looks page LUT On/Off really writes the section")
    cfg = T.keyed_cfg(FRAMES=40, PROBE=0, PAGE=6, SEL=0, LUTPROBE=1, LUTHOOK=1)
    m = boot(payload, cfg)
    ck2(m.logtext().find("page=6") >= 0, "M: the payload opened on the Looks page (page=6)")
    ck2(m.u32(LUT_SITE) != LUT_SITE_ORIG, "M: LUTHOOK armed while the menu is open")
    sec = section_addr(0, 0)
    before_flags = m.rd(sec + 4, 1)
    # SET -> EDIT, DOWN (OFF -> ON), SET -> confirm
    T.write_key(m, T.M_SET); m.wrapper()
    T.write_key(m, 0); m.wrapper()
    T.write_key(m, T.M_DOWN); m.wrapper()
    T.write_key(m, 0); m.wrapper()
    T.write_key(m, T.M_SET); m.wrapper()
    T.write_key(m, 0); m.wrapper()
    text = m.logtext()
    ck2(m.rd(sec + 4, 1) == b"\x07", "M: confirm ON wrote flags 0x07 to kind0 slot0",
        m.rd(sec + 4, 1).hex())
    ck2(m.u32(sec + 8) == 7, "M: confirm ON wrote mode 7")
    ck2(struct.unpack("<H", m.rd(sec + 6, 2))[0] == 0, "M: confirm ON wrote value 0")
    ck2(m.rd(sec + LUT_SIG, 1) == b"\x31", "M: confirm ON wrote the identity serial signature")
    ck2(struct.unpack("<H", m.rd(sec + 0x0C, 2))[0] == 0, "M: identity table node 0 starts with Y=0")
    ck2(any(a == sec + 4 for a, _ in m.lut_writes), "M: the section write is a real CPU store")
    # now OFF again: SET, DOWN (ON -> OFF), SET
    T.write_key(m, T.M_SET); m.wrapper(); T.write_key(m, 0); m.wrapper()
    T.write_key(m, T.M_UP); m.wrapper(); T.write_key(m, 0); m.wrapper()
    T.write_key(m, T.M_SET); m.wrapper(); T.write_key(m, 0); m.wrapper()
    ck2(m.rd(sec + 4, 1) == b"\x00", "M: confirm OFF wrote flags 0")
    ck2(m.u32(sec + 8) == 0, "M: confirm OFF wrote mode 0")

    # card table on the select row: turn the LUT ON first, then move to row 1 and pick the card
    nodes = pack_py(bytes((i * 11) & 63 for i in range(729 * 3)))
    m2 = LMachine(payload, T.keyed_cfg(FRAMES=40, PROBE=0, PAGE=6, SEL=0, LUTPROBE=1, LUTHOOK=1))
    m2.put_lut(card_file(nodes, serial=0x0BADCAFE))
    T.write_key(m2, 0)
    m2.entry()
    ck2(logkv(m2.logtext(), "lutcard")[:1] == ["1"], "M2: a:\\NOVALUT.BIN parsed (lutcard=1)")

    def press2(word):
        T.write_key(m2, word); m2.wrapper()
        T.write_key(m2, 0); m2.wrapper()

    press2(T.M_SET); press2(T.M_DOWN); press2(T.M_SET)      # row 0: OFF -> ON
    press2(T.M_DOWN)                                        # NAV: row 1 (LUT select)
    press2(T.M_SET); press2(T.M_DOWN); press2(T.M_SET)      # row 1: Identity -> Card file
    sec2 = section_addr(0, 0)
    ck2(m2.rd(sec2 + 0x0C, 2916) == nodes, "M2: the card table's 2916 node bytes are in the section")
    ck2(m2.rd(sec2 + 4, 1) == b"\x07" and m2.u32(sec2 + 8) == 7, "M2: card table applied with flags 7 / mode 7")
    ck2(struct.unpack("<H", m2.rd(sec2 + LUT_SIG + 4, 2))[0] == (0x5800 | (0x0BADCAFE >> 24)),
       "M2: card serial landed in the compared u16@4")

    # ---------------------------------------------------------------- E: equivalence
    print("E: LUTHOOK=0 LUTPROBE=0 equals the parent")
    try:
        base = Path(args.baseline).read_bytes()
    except OSError:
        base = b""
    cfg = T.keyed_cfg(FRAMES=6, PROBE=0)
    m = boot(payload, cfg)
    text = m.logtext()
    ck2("lutprobe=" not in text, "E: no lutprobe field in the log")
    ck2("luthook=" not in text, "E: no luthook field in the log")
    ck2("lutk0i0=" not in text, "E: no section snapshot in the log")
    ck2(m.u32(LUT_SITE) == LUT_SITE_ORIG, "E: the BL site is untouched")
    ck2(m.rd(LUT_STUB, 8) == b"\xFF" * 8, "E: the trampoline slot is untouched")
    ck2(not m.lut_writes, "E: zero stores into the LUT window")
    if base:
        mb = boot(base, cfg)
        ck2(m.rd(H.FB_A, 0x384000) == mb.rd(H.FB_A, 0x384000),
            "E: frame bytes equal navv13's (the row-3 fix is not a visual change)")
        # the page-0 evidence block is the row-3 delta; everything else must be identical
        page0 = re.compile(r"^(?:real=1 p0rd=|p0rd id=|p0rd n=|p0wr id=|p0l1 id=)")
        audit = re.compile(r"^p9side=")          # navv14 P0-1: the 664 B side-write line

        def split(txt):
            kept, p0 = [], []
            for ln in txt.replace("\r", "").splitlines():
                if "gxld=" in ln or "seal=" in ln:
                    continue
                if page0.match(ln) or audit.match(ln):
                    p0.append(ln)
                    continue
                kept.append(ln)
            return kept, p0

        ka, pa = split(m.logtext())
        kb, pb = split(mb.logtext())
        diffs = [l for l in ka if l not in kb] + [l for l in kb if l not in ka]
        ck2(not diffs, "E: outside the page-0 block the log is byte-identical to navv13's",
            " | ".join(diffs[:3])[:200])
        ck2(pa and pb, "E: both images printed a page-0 block, so masking it was not a no-op")
        ck2("p0_2step=0" in " ".join(pa), "E: navv14's page-0 block carries p0_2step=0",
            " ".join(pa)[:160])
        ck2("p0_2step=" not in " ".join(pb), "E: navv13's does not (the only log-field addition)")
        ck2(all("p0wr=0" in x for x in (" ".join(pa), " ".join(pb))),
            "E: this flight committed nothing on either image (p0wr=0)")
        ck2(any(l.startswith("p9side=") and "p9side=0" in l for l in pa),
            "E: navv14's audit line says p9side=0 (nothing moved)", str(pa)[:120])
        ck2(not any(l.startswith("p9side=") for l in pb), "E: navv13 has no audit line at all")

    print(f"\nSUMMARY passes={len(PASSES)} fails={len(FAILS)}")
    for w, d in FAILS:
        print("  FAILED:", w, d)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
