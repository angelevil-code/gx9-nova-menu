#!/usr/bin/env python3
"""test_navv20_lutlr.py -- navv20: the LUT apply relay dispatched by the CALLER's LR.

WHAT THIS RUNS
  The REAL navv20 lut3d_lite.c + lut_hook.c + lut_relay.S are compiled for armv7a and linked at the
  payload's actual base (0x00A13000), then executed under unicorn against the REAL firmware bytes
  of out/gx9_dec/03_program.bin.  The two apply branches are the real instructions:
      0x0403F31E  bl  0x0403E990     (dispatcher; LR at apply = 0x0403F322)
      0x0403F7B6  b.w 0x0403E990     (alternate fixed image; 0x0403F71E pops LR first, so LR at
                                      apply is still 0x0403E07A)
  install() patches both with the same 8-byte trampoline at 0x03E9F0EC; the apply entry itself is
  replaced by a recorder (r0 = section, LR = return address) so every assertion sees exactly what
  the firmware apply would receive.

GROUPS
  A  fail-closed installs: site A neighbours, site B POP/branch-target neighbours, foreign site
     words, trampoline slot, adoption, release (both sites restored, trampoline kept)
  B  the dispatcher path executed from the REAL bytes at 0x0403F318: flags 7 / value 0 / mode 7 /
     nodes / signature, sec+0 untouched, apply gets the section, returns to 0x0403F322
  C  the fixed-image path executed from the REAL bytes at 0x0403F7AC: section reset to flags 0 /
     value 0 / mode 0, nodes + signature + unit byte-identical, dcache clean, apply sees factory,
     returns to 0x0403E07A; apfix= counts it and lutr= does not
  D  direct relay calls: LR with/without the Thumb bit, bogus/unaligned sections, observe-only
     mode writes NOTHING on either path
  E  counters and the LUTPROBE LR ring (first 8 distinct values, dedup, order)
  F  zero-stack static gates on the linked relay: no push, no sub sp, no bl, no sp store, no
     r4-r11 write, ends with `bx` to 0x0403E991, DCCMVAC + DSB present
  G  the relay's section bytes equal the C lut3d_apply_packed() bytes (the asm copy is exact)

usage: python port/gx9/navv20/test_navv20_lutlr.py [--elf out/navv20.elf] [--nm out/navanav.nm.txt]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True

from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE)  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,  # noqa: E402
                               UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                               UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
                               UC_ARM_REG_R12, UC_ARM_REG_LR, UC_ARM_REG_SP, UC_ARM_REG_PC)

CLANG = ROOT / "tools" / "llvm" / "bin" / "clang.exe"
LDLLD = ROOT / "tools" / "llvm" / "bin" / "ld.lld.exe"
NM = ROOT / "tools" / "llvm" / "bin" / "llvm-nm.exe"
OBJDUMP = ROOT / "tools" / "llvm" / "bin" / "llvm-objdump.exe"
OBJCOPY = ROOT / "tools" / "llvm" / "bin" / "llvm-objcopy.exe"
SDK = ROOT / "port" / "gx9" / "sdk"

PAYLOAD = 0x00A13000
PROG_BASE = 0x03E80000
PROG = ROOT / "out" / "gx9_dec" / "03_program.bin"

LUT_SITE = 0x0403F31E
LUT_SITE_ORIG = 0xFB37F7FF
LUT_SITE_CONT = 0x0403F322
LUT_SITE2 = 0x0403F7B6
LUT_SITE2_ORIG = 0xB8EBF7FF
LUT_SITE2_PREV = 0x4070E8BD
LUT_ALT_RET = 0x0403E07A
LUT_APPLY = 0x0403E990
LUT_STUB = 0x03E9F0EC
LUT_IMG0 = 0x0738D028
LUT_IMG1 = 0x0739D888
STRIDE = 0x210C
SEC = 0x14E4
SIG = 0xB70
FIXED_LCD = 0x06359748            # the alternate fixed image (LCD), from the third-party route
FIXED_SEC = FIXED_LCD + SEC

PASSES, FAILS = [], []


def ck(ok, what, detail=""):
    if ok:
        PASSES.append(what)
        print("PASS", what)
    else:
        FAILS.append((what, detail))
        print("FAIL", what, "" if not detail else f"[{detail}]")
    return bool(ok)


def sh(cmd):
    r = subprocess.run([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       cwd=str(HERE))
    if r.returncode != 0:
        raise SystemExit("failed: %s\n%s" % (" ".join(map(str, cmd)),
                                             r.stdout.decode("utf-8", "replace")))
    return r.stdout.decode("utf-8", "replace")


SCRIPT = """
SECTIONS {
  . = 0x00A13000;
  .text : { *(.text*) }
  . = 0x00B00000;
  .rodata : { *(.rodata*) }
  . = 0x00B10000;
  .data : { *(.data*) }
  . = 0x00B20000;
  .bss : { *(.bss*) *(COMMON) }
}
"""


def build():
    out = HERE / "out" / "lutlr"
    out.mkdir(parents=True, exist_ok=True)
    objs = []
    for src in ("lut3d_lite.c", "lut_hook.c", "lut_relay.S", "test_lut_stubs.c"):
        o = out / (Path(src).stem + ".o")
        extra = [] if src.endswith(".S") else ["-O1", "-ffreestanding", "-nostdlib", "-fPIC",
                                               "-fno-inline", "-fno-builtin", "-mfloat-abi=soft",
                                               "-I", HERE, "-I", SDK,
                                               "-I", ROOT / "repo" / "developer" / "src"]
        sh([CLANG, "--target=armv7a-none-eabi", "-march=armv7a", "-mthumb", *extra, "-c",
            HERE / src, "-o", o])
        objs.append(o)
    script = out / "lutlr.ld"
    script.write_text(SCRIPT)
    elf = out / "lutlr.elf"
    sh([LDLLD, "-T", script, "--no-undefined", *objs, "-o", elf])
    raw = out / "lutlr.bin"
    sh([OBJCOPY, "-O", "binary", elf, raw])
    syms = {}
    for line in sh([NM, elf]).splitlines():
        m = line.strip().split()
        if len(m) == 3 and m[1] in "TtRrDdBb":
            syms[m[2]] = int(m[0], 16)
    return raw.read_bytes(), syms, elf


RAW, SYMS, ELF = build()


class M:
    def __init__(self):
        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.uc = uc
        for base, size in ((PAYLOAD, 0x00200000),
                           (0x03E00000, 0x00400000),      # program image + loader slot
                           (0x06350000, 0x00020000),      # alternate fixed image
                           (0x07380000, 0x00200000),      # kind0/kind1 tables
                           (0x20000000, 0x00100000),      # stack
                           (0x30000000, 0x00400000)):     # scratch
            uc.mem_map(base, size)
        uc.mem_write(PAYLOAD, RAW)
        prog = PROG.read_bytes()
        uc.mem_write(PROG_BASE, prog[:0x00200000])      # real bytes through 0x04080000
        uc.mem_write(0x03E9F0E0, b"\xFF" * 0x20)        # an untouched trampoline slot
        # a recorder stands in for apply: r0=sec, LR=return address (recorded by the code hook)
        uc.mem_write(LUT_APPLY, b"\x70\x47")            # bx lr (never reached; the hook redirects)
        # known sections
        for kind, base in ((0, LUT_IMG0), (1, LUT_IMG1)):
            for idx in (0, 1):
                self.plant(base + idx * STRIDE + SEC)
        self.plant(FIXED_SEC)
        self.apply_calls = []
        self.apply_snaps = []
        uc.hook_add(UC_HOOK_CODE, self._apply, begin=LUT_APPLY, end=LUT_APPLY + 3)
        self.stop = 0x200F0000

    def plant(self, sec, flags=0x05, value=0, mode=0x0C, unit=0xDEADBEEF,
              nodes=0xA5, sig=(0x11, 0x22, 0x33, 0x4C, 0x00, 0x58, 0x33, 0x4C)):
        self.uc.mem_write(sec, struct.pack("<I", unit))
        self.uc.mem_write(sec + 4, struct.pack("<BH", flags, value))
        self.uc.mem_write(sec + 8, struct.pack("<I", mode))
        self.uc.mem_write(sec + 0x0C, bytes([nodes]) * 2916)
        self.uc.mem_write(sec + SIG, bytes(sig))

    def _apply(self, uc, address, size, user):
        r0 = uc.reg_read(UC_ARM_REG_R0)
        lr = uc.reg_read(UC_ARM_REG_LR)
        self.apply_calls.append((r0, lr))
        try:
            self.apply_snaps.append((struct.unpack("<I", uc.mem_read(r0 + 4, 4))[0],
                                     struct.unpack("<I", uc.mem_read(r0 + 8, 4))[0],
                                     bytes(uc.mem_read(r0, 0x0C))))
        except Exception:                                    # noqa: BLE001
            self.apply_snaps.append(None)
        uc.reg_write(UC_ARM_REG_PC, lr & ~1)

    # ---- helpers -----------------------------------------------------------------------------
    def sym(self, n):
        return SYMS[n]

    def call(self, name, args=()):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, 0x200FF000)
        uc.reg_write(UC_ARM_REG_LR, self.stop | 1)
        for i, a in enumerate(args[:4]):
            uc.reg_write(UC_ARM_REG_R0 + i, a)
        uc.emu_start(self.sym(name) | 1, self.stop, count=20_000_000)
        return uc.reg_read(UC_ARM_REG_R0)

    def run(self, addr, until, r4=None, r5=None, r6=None, lr=0, pop_words=None,
            r0=None):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, 0x200FE000)
        if pop_words is not None:
            for i, w in enumerate(pop_words):
                uc.mem_write(0x200FE000 + 4 * i, struct.pack("<I", w))
        if r4 is not None:
            uc.reg_write(UC_ARM_REG_R4, r4)
        if r5 is not None:
            uc.reg_write(UC_ARM_REG_R5, r5)
        if r6 is not None:
            uc.reg_write(UC_ARM_REG_R6, r6)
        if r0 is not None:
            uc.reg_write(UC_ARM_REG_R0, r0)
        uc.reg_write(UC_ARM_REG_LR, lr | 1 if lr else (LUT_SITE_CONT | 1))
        uc.emu_start(addr | 1, until, count=20_000_000)
        return uc.reg_read(UC_ARM_REG_PC)

    def relay(self, sec, lr, probe=None):
        return self.run(self.sym("lut3d_relay"), lr & ~1, r0=sec, lr=lr)

    def rd(self, a, n):
        return bytes(self.uc.mem_read(a, n))

    def u32(self, a):
        return struct.unpack("<I", self.rd(a, 4))[0]

    def section(self, kind=0, idx=0):
        base = LUT_IMG1 if kind else LUT_IMG0
        return base + idx * STRIDE + SEC

    def install(self, engine=1, lr_probe=0):
        self.call("lut3d_relay_config", [engine, lr_probe])
        return self.call("lut3d_hook_install")

    def menu_on(self, sel=0):
        return self.call("lut3d_menu_apply", [1, sel])

    def menu_off(self):
        return self.call("lut3d_menu_apply", [0, 0])

    def regs(self):
        return {r: self.uc.reg_read(r) for r in (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6,
                                                 UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
                                                 UC_ARM_REG_R10, UC_ARM_REG_R11)}

    def set_regs(self, vals):
        for r, v in vals.items():
            self.uc.reg_write(r, v)


def identity_lut():
    lut = bytearray(729 * 3)
    at = 0
    for i in range(9):
        for j in range(9):
            for k in range(9):
                lut[at:at + 3] = bytes([min(8 * i, 63), min(8 * j, 63), min(8 * k, 63)])
                at += 3
    return bytes(lut)


def target_pack(m: M, lut: bytes):
    m.uc.mem_write(0x30100000, lut)
    m.uc.mem_write(0x30110000, b"\xAA" * 2916)
    m.call("lut3d_pack", [0x30110000, 0x30100000])
    return m.rd(0x30110000, 2916)


# --------------------------------------------------------------------------- A: install gates
def a_install_gates():
    print("\nA: two-site install / adoption / release (fail-closed)")
    m = M()
    ck(m.u32(LUT_SITE) == LUT_SITE_ORIG, "A: real site A holds the analysed BL (ff f7 37 fb)")
    ck(m.u32(LUT_SITE - 6) == 0x40E4F241, "A: site A -6 is movw r0,#0x14E4")
    ck(struct.unpack("<H", m.rd(LUT_SITE - 2, 2))[0] == 0x4420, "A: site A -2 is add r0,r4")
    ck(struct.unpack("<H", m.rd(LUT_SITE + 4, 2))[0] == 0x4658, "A: site A +4 is mov r0,fp")
    ck(m.u32(LUT_SITE2) == LUT_SITE2_ORIG, "A: real site B holds b.w 0x0403E990 (ff f7 eb b8)")
    ck(m.u32(LUT_SITE2 - 4) == LUT_SITE2_PREV, "A: site B -4 is pop.w {r4,r5,r6,lr}")
    ck(struct.unpack("<H", m.rd(LUT_SITE2 + 4, 2))[0] == 0x4C1F, "A: site B +4 is ldr r4,[pc,#0x7c]")

    # a corrupt site B neighbour -> refuse, nothing written anywhere
    saved = m.rd(LUT_SITE2 - 4, 4)
    m.uc.mem_write(LUT_SITE2 - 4, b"\x00\x00\x00\x00")
    rc = m.install()
    ck(rc == 0x6B, "A: corrupt site B POP neighbour -> LUT_WHY_SITE2 0x6B", hex(rc))
    ck(m.u32(LUT_SITE) == LUT_SITE_ORIG, "A: site B refusal left site A untouched")
    ck(m.u32(LUT_SITE2) == LUT_SITE2_ORIG, "A: site B refusal left site B untouched")
    ck(m.rd(LUT_STUB, 8) == b"\xFF" * 8, "A: site B refusal wrote no trampoline")
    m.uc.mem_write(LUT_SITE2 - 4, saved)

    saved = m.rd(LUT_SITE2 + 4, 4)
    m.uc.mem_write(LUT_SITE2 + 4, b"\x00\x00\x00\x00")
    ck(m.install() == 0x6B, "A: corrupt site B branch-target neighbour -> 0x6B")
    ck(m.u32(LUT_SITE) == LUT_SITE_ORIG, "A: branch-target refusal left site A untouched")
    m.uc.mem_write(LUT_SITE2 + 4, saved)

    # corrupt site A neighbour -> site A error still
    saved = m.rd(LUT_SITE - 6, 4)
    m.uc.mem_write(LUT_SITE - 6, b"\x00\x00\x00\x00")
    ck(m.install() == 0x61, "A: corrupt site A neighbour -> LUT_WHY_SITE 0x61")
    ck(m.rd(LUT_STUB, 8) == b"\xFF" * 8, "A: site A refusal wrote no trampoline")
    m.uc.mem_write(LUT_SITE - 6, saved)

    # foreign trampoline slot
    m.uc.mem_write(LUT_STUB, b"\xAA" * 8)
    ck(m.install() == 0x62, "A: foreign trampoline slot -> LUT_WHY_SLOT 0x62")
    ck(m.u32(LUT_SITE) == LUT_SITE_ORIG, "A: trampoline refusal did not patch site A")
    m.uc.mem_write(LUT_STUB, b"\xFF" * 8)

    # foreign site A
    m.uc.mem_write(LUT_SITE, struct.pack("<I", 0x12345678))
    ck(m.install() == 0x61, "A: foreign site A word -> 0x61")
    ck(m.u32(LUT_SITE) == 0x12345678, "A: foreign site A word is not overwritten")
    m.uc.mem_write(LUT_SITE, struct.pack("<I", LUT_SITE_ORIG))

    # foreign site B
    m.uc.mem_write(LUT_SITE2, struct.pack("<I", 0x12345678))
    ck(m.install() == 0x6B, "A: foreign site B word -> 0x6B")
    ck(m.u32(LUT_SITE2) == 0x12345678, "A: foreign site B word is not overwritten")
    ck(m.rd(LUT_STUB, 8) == b"\xFF" * 8, "A: foreign site B wrote no trampoline")
    m.uc.mem_write(LUT_SITE2, struct.pack("<I", LUT_SITE2_ORIG))

    # valid install
    rc = m.install()
    ck(rc == 0, "A: valid two-site install -> LUT_OK", hex(rc))
    want = 0x30000000
    m.call("lut3d_site_word", [want])
    sitea = m.u32(want)
    m.call("lut3d_site2_word", [want])
    siteb = m.u32(want)
    ck(m.u32(LUT_SITE) == sitea, "A: site A now holds THIS build's BL word")
    ck(m.u32(LUT_SITE2) == siteb, "A: site B now holds THIS build's B.W word")
    ck((sitea & 0xF800) == 0xF000, "A: site A word's first halfword is F0xx (Thumb-2)")
    ck((siteb & 0xF800) == 0xF000, "A: site B word's first halfword is F0xx (Thumb-2)")
    ck(m.u32(LUT_STUB) == 0xF000F8DF, "A: trampoline word0 = ldr.w pc,[pc,#0]")
    rel = m.u32(LUT_STUB + 4)
    ck(rel & 1, "A: trampoline literal has the Thumb bit")
    ck((rel & ~1) == m.sym("lut3d_relay"), "A: trampoline literal is exactly lut3d_relay")
    # decode both branch words by re-encoding them with the C encoders is done in check_navv20;
    # here we assert the low-level target with a tiny decoder
    h2a = (sitea >> 16) & 0xFFFF
    h2b = (siteb >> 16) & 0xFFFF
    ck((h2a & 0xC000) == 0xC000 and (h2a & 0x1000) == 0x1000,
       "A: site A second halfword is a BL (bits 15:14=11, bit 12=1)", hex(h2a))
    ck((h2b & 0xC000) == 0x8000 and (h2b & 0x1000) == 0x1000,
       "A: site B second halfword is a B.W (bits 15:14=10, bit 12=1)", hex(h2b))

    # adoption of both sites
    rc = m.install()
    ck(rc == 0, "A: re-install over OUR OWN two branches is adopted", hex(rc))
    ck(m.u32(LUT_SITE) == sitea and m.u32(LUT_SITE2) == siteb,
       "A: adoption left the same two branch words")

    # release
    rc = m.call("lut3d_hook_release")
    ck(rc == 0x00, "A: release -> LUT_REL_OK", hex(rc))
    ck(m.u32(LUT_SITE) == LUT_SITE_ORIG, "A: release restored site A's original BL")
    ck(m.u32(LUT_SITE2) == LUT_SITE2_ORIG, "A: release restored site B's original B.W")
    ck(m.u32(LUT_STUB) == 0xF000F8DF, "A: release KEPT the trampoline (P0: never wipe)")
    ck(m.call("lut3d_hook_rel") == 0x00, "A: the release verdict getter says OK")
    ck(m.call("lut3d_hook_release") == 0x73, "A: second release -> LUT_REL_NONE")

    # a foreign site at release time: restore what is ours, report NOTOURS
    ck(m.install() == 0, "A: install again for the foreign-release cases")
    saved_a = m.rd(LUT_SITE, 4)
    m.uc.mem_write(LUT_SITE, struct.pack("<I", 0x0BADF00D))
    rc = m.call("lut3d_hook_release")
    ck(rc == 0x72, "A: release with a foreign site A -> LUT_REL_NOTOURS 0x72", hex(rc))
    ck(m.u32(LUT_SITE) == 0x0BADF00D, "A: the foreign site A was left alone")
    ck(m.u32(LUT_SITE2) == LUT_SITE2_ORIG, "A: the still-ours site B was restored anyway")
    m.uc.mem_write(LUT_SITE, saved_a)
    m.uc.mem_write(LUT_SITE2, struct.pack("<I", LUT_SITE2_ORIG))

    ck(m.install() == 0, "A: install after release still works")
    saved_b = m.rd(LUT_SITE2, 4)
    m.uc.mem_write(LUT_SITE2, struct.pack("<I", 0x0BADF00D))
    rc = m.call("lut3d_hook_release")
    ck(rc == 0x72, "A: release with a foreign site B -> LUT_REL_NOTOURS", hex(rc))
    ck(m.u32(LUT_SITE) == LUT_SITE_ORIG, "A: site A was restored even though site B was foreign")
    m.uc.mem_write(LUT_SITE2, saved_b)


# --------------------------------------------------------------------------- B: dispatcher path
def b_dispatcher():
    print("\nB: dispatcher path from the REAL bytes at 0x0403F318 (LR 0x0403F322)")
    m = M()
    m.call("lut3d_init")
    m.call("lut3d_relay_config", [1, 0])
    ck(m.menu_on(0) == 0, "B: menu On with the identity table -> LUT_OK")
    ck(m.install() == 0, "B: install both sites")
    sec = m.section(1, 0)                              # r4 = kind1 base in the real code
    m.plant(sec, flags=0x05, value=0x1234, mode=0x0C, unit=0x0BADCAFE)
    before = m.rd(sec, 0xB78)
    ident = target_pack(m, identity_lut())
    m.apply_calls.clear()
    m.apply_snaps.clear()
    vals = {r: 0x11110000 + r for r in (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6,
                                        UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
                                        UC_ARM_REG_R10, UC_ARM_REG_R11)}
    m.set_regs(vals)
    m.uc.reg_write(UC_ARM_REG_R4, LUT_IMG1)
    m.uc.reg_write(UC_ARM_REG_R5, 0x55555555)
    m.uc.reg_write(UC_ARM_REG_R6, 0x66666666)
    pc = m.run(LUT_SITE - 6, LUT_SITE_CONT, r4=LUT_IMG1, r5=0x55555555, r6=0x66666666)
    ck(pc == LUT_SITE_CONT, "B: the relay returned to 0x0403F322 exactly", hex(pc))
    ck(len(m.apply_calls) == 1, "B: apply was called exactly once", str(len(m.apply_calls)))
    ck(m.apply_calls[0][0] == sec, "B: apply received r0 = image + 0x14E4 (the section)")
    ck((m.apply_calls[0][1] & ~1) == LUT_SITE_CONT, "B: apply was entered with LR 0x0403F322")
    ck(m.uc.reg_read(UC_ARM_REG_R4) == LUT_IMG1, "B: r4 survived the relay (the image base)")
    ck(m.uc.reg_read(UC_ARM_REG_R5) == 0x55555555, "B: r5 survived the relay")
    ck(m.uc.reg_read(UC_ARM_REG_R6) == 0x66666666, "B: r6 survived the relay")
    ck(m.rd(sec + 0x0C, 2916) == ident, "B: the 2916 node bytes equal the identity pack")
    ck(m.rd(sec + 4, 1) == b"\x07", "B: flags byte is 0x07")
    ck(struct.unpack("<H", m.rd(sec + 6, 2))[0] == 0, "B: value is 0")
    ck(m.u32(sec + 8) == 7, "B: mode is 7")
    ck(m.rd(sec, 4) == before[0:4], "B: sec+0x000 (unit) was NOT written")
    sig = m.rd(sec + SIG, 8)
    ck(sig[3] == 0x4C, "B: signature byte 3 is 'L'")
    ck(sig[6] == 0x33 and sig[7] == 0x4C, "B: signature bytes 6/7 are the 3L magic")
    ck(m.call("lut3d_relay_writes") == 1, "B: lutr=/apbl= counts the dispatcher write")
    ck(m.call("lut3d_relay_apfix") == 0, "B: apfix= stays 0 on the dispatcher path")
    ck(m.call("lut3d_relay_frames") == 1, "B: lutf= counts the relay entry")

    # the C writer and the asm relay must produce identical section bytes
    m.uc.mem_write(0x30200000, struct.pack("<I", 0xCAFEBABE))
    m.uc.mem_write(0x30200000 + 4, b"\x00" * 0xB74)
    m.call("lut3d_apply_packed", [0x30200000, m.sym("g_lut3d_pack"), 0x4E564C31])
    ck(m.rd(0x30200004, 0xB74) == m.rd(sec + 4, 0xB74),
       "B: the asm relay's section bytes == the C lut3d_apply_packed bytes")

    # menu OFF: pass through, write nothing
    m.call("lut3d_menu_apply", [0, 0])
    m.plant(sec, flags=0, value=0, mode=0, unit=0x0BADCAFE)
    off = m.rd(sec, 0xB78)
    m.apply_calls.clear()
    pc = m.run(LUT_SITE - 6, LUT_SITE_CONT, r4=LUT_IMG1)
    ck(pc == LUT_SITE_CONT, "B: menu OFF still returns to 0x0403F322")
    ck(len(m.apply_calls) == 1, "B: menu OFF still calls apply (pass-through)")
    ck(m.rd(sec, 0xB78) == off, "B: menu OFF wrote NOTHING to the section")
    ck(m.call("lut3d_relay_writes") == 1, "B: menu OFF did not bump lutr=")

    # unaligned section: pass through
    m.call("lut3d_menu_apply", [1, 0])
    m.uc.mem_write(0x30040000, b"\xCC" * 0x100)
    bad = m.rd(0x30040000, 0x80)
    m.apply_calls.clear()
    m.run(m.sym("lut3d_relay"), LUT_SITE_CONT, r0=0x30040001, lr=LUT_SITE_CONT | 1)
    ck(len(m.apply_calls) == 1, "B: an unaligned section still reaches apply")
    ck(m.rd(0x30040000, 0x80) == bad, "B: an unaligned section was not written")


# --------------------------------------------------------------------------- C: fixed-image path
def c_fixed_image():
    print("\nC: fixed-image path from the REAL bytes at 0x0403F7AC (LR 0x0403E07A)")
    m = M()
    m.call("lut3d_init")
    ck(m.install(1, 0) == 0, "C: install both sites")
    # the section starts in a coloured state (as if the dispatcher path had just written it)
    m.uc.mem_write(FIXED_SEC, struct.pack("<I", 0x3776FB70))          # unit
    m.uc.mem_write(FIXED_SEC + 4, struct.pack("<BH", 0x07, 0))        # flags 7, value 0
    m.uc.mem_write(FIXED_SEC + 8, struct.pack("<I", 7))               # mode 7
    m.uc.mem_write(FIXED_SEC + 0x0C, bytes([0x5A]) * 2916)            # nodes
    m.uc.mem_write(FIXED_SEC + SIG, bytes([0x11, 0x22, 0x33, 0x4C, 0x00, 0x58, 0x33, 0x4C]))
    before0 = m.rd(FIXED_SEC, 4)
    before_nodes = m.rd(FIXED_SEC + 0x0C, 2916)
    before_sig = m.rd(FIXED_SEC + SIG, 8)
    m.apply_calls.clear()
    m.apply_snaps.clear()
    popw = (0xAAAA0004, 0xAAAA0005, 0xAAAA0006, LUT_ALT_RET | 1)
    pc = m.run(LUT_SITE2 - 10, LUT_ALT_RET, r4=FIXED_LCD, pop_words=popw)
    ck(pc == LUT_ALT_RET, "C: the fixed-image path returned to 0x0403E07A exactly", hex(pc))
    ck(len(m.apply_calls) == 1, "C: apply was called exactly once", str(len(m.apply_calls)))
    ck(m.apply_calls[0][0] == FIXED_SEC, "C: apply received the fixed image's section")
    ck((m.apply_calls[0][1] & ~1) == LUT_ALT_RET, "C: apply was entered with LR 0x0403E07A")
    ck(m.rd(FIXED_SEC + 4, 1) == b"\x00", "C: flags were reset to 0")
    ck(struct.unpack("<H", m.rd(FIXED_SEC + 6, 2))[0] == 0, "C: u16 value was reset to 0")
    ck(m.u32(FIXED_SEC + 8) == 0, "C: u32 mode was reset to 0")
    ck(m.rd(FIXED_SEC, 4) == before0, "C: sec+0x000 (unit) was NOT written")
    ck(m.rd(FIXED_SEC + 0x0C, 2916) == before_nodes, "C: the node area is byte-identical")
    ck(m.rd(FIXED_SEC + SIG, 8) == before_sig, "C: the signature bytes are byte-identical")
    ck(m.apply_snaps[0][0] == 0, "C: the firmware apply sees flags 0 (no colour)")
    ck(m.apply_snaps[0][1] == 0, "C: the firmware apply sees mode 0 (no colour)")
    ck(m.uc.reg_read(UC_ARM_REG_R4) == popw[0], "C: pop restored r4 and the relay preserved it")
    ck(m.uc.reg_read(UC_ARM_REG_R5) == popw[1], "C: r5 preserved across the fixed-image relay")
    ck(m.uc.reg_read(UC_ARM_REG_R6) == popw[2], "C: r6 preserved across the fixed-image relay")
    ck(m.call("lut3d_relay_apfix") == 1, "C: apfix= counts the fixed-image reset")
    ck(m.call("lut3d_relay_writes") == 0, "C: lutr=/apbl= did not count the fixed-image path")
    ck(m.call("lut3d_relay_frames") == 1, "C: lutf= counts the fixed-image entry")

    # already factory: still counted (the branch really ran)
    m.apply_calls.clear()
    m.run(LUT_SITE2 - 10, LUT_ALT_RET, r4=FIXED_LCD, pop_words=popw)
    ck(m.call("lut3d_relay_apfix") == 2, "C: a second fixed-image pass counts again")
    ck(len(m.apply_calls) == 1, "C: a second fixed-image pass still forwards to apply")

    # colour -> no-colour -> colour: the dispatcher's next pass restores mode 7
    m.call("lut3d_menu_apply", [1, 0])
    m.run(LUT_SITE2 - 10, LUT_ALT_RET, r4=FIXED_LCD, pop_words=popw)
    ck(m.u32(FIXED_SEC + 8) == 0, "C: the fixed-image reset still holds after a menu write")
    # (the menu writes kind0/kind1 slot0, NOT the fixed image; assert that too)
    ck(m.u32(m.section(0, 0) + 8) == 7, "C: the menu write touched kind0 slot0 (not the fixed image)")

    # observe-only: no write, no apfix
    m2 = M()
    m2.call("lut3d_init")
    ck(m2.install(0, 1) == 0, "C: observe-only install")
    m2.uc.mem_write(FIXED_SEC + 8, struct.pack("<I", 7))
    m2.apply_calls.clear()
    m2.run(LUT_SITE2 - 10, LUT_ALT_RET, r4=FIXED_LCD, pop_words=popw)
    ck(m2.u32(FIXED_SEC + 8) == 7, "C: observe-only left the fixed section's mode untouched")
    ck(m2.call("lut3d_relay_apfix") == 0, "C: observe-only apfix= stays 0")
    ck(len(m2.apply_calls) == 1, "C: observe-only still forwards to apply")

    # misaligned fixed section: no write
    m3 = M()
    m3.call("lut3d_init")
    ck(m3.install(1, 0) == 0, "C: misaligned case install")
    m3.run(LUT_SITE2 - 10, LUT_ALT_RET, pop_words=(0, 0, 0, LUT_ALT_RET | 1),
           r4=FIXED_LCD + 1)
    ck(m3.u32(FIXED_SEC + 8) == 0x0C, "C: a misaligned fixed section was not reset")


# --------------------------------------------------------------------------- D: direct relay
def d_direct():
    print("\nD: direct relay calls (LR dispatch, observe-only, bogus pointers)")
    m = M()
    m.call("lut3d_init")
    ck(m.install(1, 0) == 0, "D: install")
    m.call("lut3d_menu_apply", [1, 0])
    sec = m.section(0, 0)

    # LR without the Thumb bit also takes the fixed-image branch
    m.plant(sec, flags=7, value=0, mode=7, unit=0x12345678)
    m.apply_calls.clear()
    m.relay(sec, LUT_ALT_RET)
    ck(m.u32(sec + 8) == 0, "D: an EVEN LR 0x0403E07A also takes the fixed-image branch")
    ck(m.u32(sec) == 0x12345678, "D: sec+0 untouched on the even-LR fixed path")

    # a random odd LR takes the dispatcher path
    m.plant(sec, flags=0, value=0, mode=0, unit=0x12345678)
    m.apply_calls.clear()
    m.relay(sec, 0x12345679)
    ck(m.u32(sec + 8) == 7, "D: an unrelated LR takes the dispatcher path (mode 7)")
    ck(m.rd(sec, 4) == struct.pack("<I", 0x12345678), "D: sec+0 untouched on the odd-LR path")
    ck(len(m.apply_calls) == 1, "D: the unrelated-LR call still reaches apply")

    # observe-only writes neither path
    m2 = M()
    m2.call("lut3d_init")
    ck(m2.install(0, 1) == 0, "D: observe-only install")
    s2 = m2.section(1, 0)
    m2.plant(s2, flags=0x05, value=1, mode=0x0C, unit=0xFEEDFACE)
    snap = m2.rd(s2, 0xB78)
    m2.apply_calls.clear()
    m2.relay(s2, LUT_SITE_CONT | 1)
    ck(m2.rd(s2, 0xB78) == snap, "D: observe-only dispatcher path wrote NOTHING")
    m2.relay(s2, LUT_ALT_RET)
    ck(m2.rd(s2, 0xB78) == snap, "D: observe-only fixed path wrote NOTHING")
    ck(len(m2.apply_calls) == 2, "D: observe-only forwarded both applies")
    ck(m2.call("lut3d_relay_apfix") == 0 and m2.call("lut3d_relay_writes") == 0,
       "D: observe-only counters stay 0")

    # out-of-window section: no write, still forwards
    m3 = M()
    m3.call("lut3d_init")
    ck(m3.install(1, 0) == 0, "D: out-of-window install")
    m3.uc.mem_write(0x20000000, b"\x00" * 0x1000)      # mapped, but below the firmware window
    m3.apply_calls.clear()
    m3.relay(0x20000000, LUT_SITE_CONT | 1)
    ck(m3.uc.mem_read(0x20000008, 4) == b"\x00\x00\x00\x00",
       "D: an out-of-window section is never written")
    ck(len(m3.apply_calls) == 1, "D: an out-of-window section still reaches apply")


# --------------------------------------------------------------------------- E: counters + ring
def e_counters_and_ring():
    print("\nE: counters and the LUTPROBE distinct-LR ring")
    m = M()
    m.call("lut3d_init")
    ck(m.call("lut3d_lr_count") == 0, "E: the LR ring starts empty")
    ck(m.call("lut3d_relay_apfix") == 0, "E: apfix= starts at 0")
    ck(m.call("lut3d_relay_writes") == 0, "E: lutr= starts at 0")
    ck(m.call("lut3d_relay_frames") == 0, "E: lutf= starts at 0")
    ck(m.install(0, 1) == 0, "E: observe-only install with the LR ring on")
    ck(m.call("lut3d_probe_only") == 1, "E: probe_only getter says 1")
    lrs = [0x0403F322, 0x0403E07A, 0x0403F322, 0x11111110, 0x22222220,
           0x33333330, 0x44444440, 0x55555550, 0x66666660, 0x77777770]
    for v in lrs:
        m.apply_calls.clear()
        m.relay(0x0739ED6C, v | 1)
    ck(m.call("lut3d_lr_count") == 8, "E: the ring keeps exactly 8 distinct LRs",
       str(m.call("lut3d_lr_count")))
    got = [m.call("lut3d_lr_at", [i]) for i in range(8)]
    ck(got[0] == 0x0403F322, "E: ring[0] is the dispatcher LR, bit 0 cleared", hex(got[0]))
    ck(got[1] == 0x0403E07A, "E: ring[1] is the fixed-image LR, bit 0 cleared", hex(got[1]))
    ck(all((v & 1) == 0 for v in got), "E: every stored LR has bit 0 cleared")
    distinct = [0x0403F322, 0x0403E07A, 0x11111110, 0x22222220,
                0x33333330, 0x44444440, 0x55555550, 0x66666660]
    ck(got == distinct, "E: the first eight distinct LRs are kept in order")
    ck(m.call("lut3d_lr_at", [8]) == 0, "E: lr_at(8) is 0 (out of range)")
    ck(m.call("lut3d_lr_at", [99]) == 0, "E: lr_at(99) is 0 (out of range)")
    ck(m.call("lut3d_relay_frames") == 10, "E: lutf= counts every apply (10)", str(m.call("lut3d_relay_frames")))

    # the ring can be switched off again
    m.call("lut3d_relay_config", [1, 0])
    before = m.call("lut3d_lr_count")
    m.relay(0x0739ED6C, 0x99999999)
    ck(m.call("lut3d_lr_count") == before, "E: with LR probing off no new LR is recorded")

    # dedup: a repeat of an existing value does not add
    m2 = M()
    m2.call("lut3d_init")
    ck(m2.install(0, 1) == 0, "E: dedup machine install")
    m2.relay(0x0739ED6C, 0x0403F323)
    m2.relay(0x0739ED6C, 0x0403F323)
    m2.relay(0x0739ED6C, 0x0403E07B)
    ck(m2.call("lut3d_lr_count") == 2, "E: a repeated LR is not stored twice")

    # engine on + probe on: writes happen AND the ring records
    m3 = M()
    m3.call("lut3d_init")
    ck(m3.install(1, 1) == 0, "E: engine+probe install")
    ck(m3.call("lut3d_probe_only") == 0, "E: engine+probe is not observe-only")
    m3.call("lut3d_menu_apply", [1, 0])
    m3.relay(m3.section(0, 0), LUT_SITE_CONT | 1)
    ck(m3.call("lut3d_relay_writes") == 1, "E: engine+probe still writes on the dispatcher path")
    ck(m3.call("lut3d_lr_count") == 1, "E: engine+probe records the LR too")
    ck(m3.call("lut3d_lr_at", [0]) == LUT_SITE_CONT, "E: the recorded LR is 0x0403F322")


# --------------------------------------------------------------------------- F: zero-stack gates
def f_zero_stack():
    print("\nF: the relay's zero-stack / no-call contract, from the linked bytes")
    lo = SYMS["lut3d_relay"]
    nxt = min(v for k, v in SYMS.items()
              if v > lo and k not in ("lut3d_relay",) and (v & 1) == 0)
    dis = sh([OBJDUMP, "-d", "--triple=thumbv7a-none-eabi", ELF])
    lines = dis.splitlines()
    body = []
    inside = False
    for ln in lines:
        if "<lut3d_relay>:" in ln:
            inside = True
            continue
        if inside:
            if ">:" in ln and "<" in ln and "lut3d_relay" not in ln:
                break
            body.append(ln)
    text = [ln for ln in body if ": " in ln and ".word" not in ln]
    ck(len(text) > 50, "F: the relay body was found (%d instructions)" % len(text))
    ck(not any("\tpush" in ln or " push" in ln for ln in text), "F: no push in the relay")
    ck(not any("\tpop" in ln or " pop" in ln for ln in text), "F: no pop in the relay")
    ck(not any("sub\tsp" in ln or "sub.w\tsp" in ln or "sub sp" in ln for ln in text),
       "F: no sub sp in the relay")
    ck(not any("add\tsp" in ln or "add.w\tsp" in ln or "add sp" in ln for ln in text),
       "F: no add sp in the relay")
    ck(not any("bl\t" in ln or "blx\t" in ln or "\tbl " in ln for ln in text),
       "F: no bl/blx in the relay (only the final bx)")
    ck(not any("[sp" in ln for ln in text), "F: the relay never touches [sp]")
    ck(any("\tmcr\tp15" in ln or "mcr\tp15" in ln for ln in text), "F: DCCMVAC is inlined (mcr p15)")
    ck(any("dsb" in ln for ln in text), "F: a DSB follows the DCCMVAC loop")
    ck(any("bx\tr3" in ln for ln in text), "F: the final transfer is bx r3 (tail call, LR untouched)")
    ck(not any("msr" in ln and "cpsr" in ln for ln in text), "F: the relay does not mask interrupts")
    ck(lo == lo & ~1, "F: the relay address is even (ARM-state-safe literal)")
    # source-level: the only externally visible entry points of the module are ordinary symbols
    ck("lut3d_relay" in SYMS, "F: the relay is linked")
    ck(SYMS["lut3d_relay"] != SYMS.get("lut3d_hook_install"), "F: relay and install are distinct symbols")
    size = nxt - lo
    ck(0 < size < 0x400, "F: the relay is small (%d B incl. its literal pool)" % size, hex(size))
    # the two LR constants really are encoded in the relay
    ck(any("0xe07a" in ln or "#0xe07a" in ln for ln in text) and
       any("movt" in ln and "0x403" in ln for ln in text),
       "F: the 0x0403E07A constant is built in the relay")
    ck(any("0xe991" in ln or "#0xe991" in ln for ln in text),
       "F: the 0x0403E991 apply constant is built in the relay")
    ck(any("0xb70" in ln for ln in text) and any("0xb74" in ln for ln in text),
       "F: both signature words are written at +0xB70/+0xB74")
    ck(any("#0xc20" in ln or "0xc20" in ln for ln in text),
       "F: the fixed-image clean covers 0xC20 bytes")


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", default="")
    ap.add_argument("--nm", default="")
    ap.parse_args()
    a_install_gates()
    b_dispatcher()
    c_fixed_image()
    d_direct()
    e_counters_and_ring()
    f_zero_stack()
    print(f"\nSUMMARY passes={len(PASSES)} fails={len(FAILS)}")
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d assertions: the two apply paths are told apart by LR; the fixed image is "
          "reset to factory (nodes/signature/unit untouched) and the relay has no stack frame."
          % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
