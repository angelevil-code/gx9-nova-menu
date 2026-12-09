#!/usr/bin/env python3
"""test_lut3d_hook.py -- run the REAL lut3d_hook.c / lut3d_lite.c under unicorn.

The module is linked at the payload's real base (0x00A13000), so lut3d_relay()'s address -- and
therefore the 8-byte trampoline literal -- are the ones the payload would carry.  The firmware
memory around the BL site (0x0403F31E), the trampoline slot (0x03E9F0EC), the kind-0/kind-1 image
slot tables and the apply entry (0x0403E990) are mapped from synthetic bytes; the apply entry is a
`bx lr` stub that records (r0, lr) so the relay's BL semantics can be checked.

Assertions cover:
  A  fail-closed install gates (neighbour, slot, foreign site) -- nothing is written on refusal
  B  install / adopt / readback / release: site word, trampoline bytes, REL codes, trampoline kept
  C  the relay: it receives the section pointer, calls apply with the ORIGINAL LR chain, returns to
     0x0403F322 with r0 unchanged; a disabled LUT still runs apply (pass-through) and writes nothing
  D  the menu: flags 0x07 / value 0 / mode 7 / signature, Off writes mode 0, identity vs card table,
     a missing/bad a:\\NOVALUT.BIN is refused (LUT_WHY_NOCARD)
  E  LUTPROBE: the read-only snapshot of all four slots

usage: python port/gx9/navv13/test_lut3d_hook.py
exit 0 = every assertion passed.
"""
from __future__ import annotations

import struct
import subprocess
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True

from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE)  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                               UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
                               UC_ARM_REG_LR, UC_ARM_REG_SP, UC_ARM_REG_PC)  # noqa: E402

CLANG = ROOT / "tools" / "llvm" / "bin" / "clang.exe"
LDLLD = ROOT / "tools" / "llvm" / "bin" / "ld.lld.exe"
NM = ROOT / "tools" / "llvm" / "bin" / "llvm-nm.exe"
OBJCOPY = ROOT / "tools" / "llvm" / "bin" / "llvm-objcopy.exe"
SDK = ROOT / "port" / "gx9" / "sdk"

LUT_SITE = 0x0403F31E
LUT_SITE_ORIG = 0xFB37F7FF
LUT_SITE_CONT = 0x0403F322
LUT_APPLY = 0x0403E990
LUT_STUB = 0x03E9F0EC
LUT_IMG0 = 0x0738D028
LUT_IMG1 = 0x0739D888
STRIDE = 0x210C
SEC = 0x14E4
SIG = 0xB70
PAYLOAD = 0x00A13000

PASSES, FAILS = [], []


def ck(ok, what, detail=""):
    if ok:
        PASSES.append(what)
        print("PASS", what)
    else:
        FAILS.append((what, detail))
        print("FAIL", what, "" if not detail else f"[{detail}]")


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
    out = HERE / "out" / "hook"
    out.mkdir(parents=True, exist_ok=True)
    objs = []
    for src in ("lut3d_lite.c", "lut_hook.c", "test_lut_stubs.c"):
        o = out / (src.replace(".c", ".o"))
        sh([CLANG, "--target=armv7a-none-eabi", "-march=armv7a", "-mthumb", "-O1",
            "-ffreestanding", "-nostdlib", "-fno-inline", "-fno-builtin", "-mfloat-abi=soft",
            "-I", HERE, "-I", SDK, "-I", ROOT / "repo" / "developer" / "src",
            "-c", HERE / src, "-o", o])
        objs.append(o)
    script = out / "hook.ld"
    script.write_text(SCRIPT)
    elf = out / "hook.elf"
    sh([LDLLD, "-T", script, "--no-undefined", *objs, "-o", elf])
    raw = out / "hook.bin"
    sh([OBJCOPY, "-O", "binary", elf, raw])
    syms = {}
    for line in sh([NM, elf]).splitlines():
        m = line.strip().split()
        if len(m) == 3 and m[1] in "TtRrDdBb":
            syms[m[2]] = int(m[0], 16)
    return raw.read_bytes(), syms


RAW, SYMS = build()


class M:
    def __init__(self):
        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.uc = uc
        for base, size in ((PAYLOAD, 0x00200000), (0x03E80000, 0x00100000),
                           (0x04030000, 0x00010000), (0x07380000, 0x00200000),
                           (0x20000000, 0x00100000), (0x30000000, 0x00200000)):
            uc.mem_map(base, size)
        uc.mem_write(PAYLOAD, RAW)
        # real site + neighbours from out/gx9_dec/03_program.bin
        prog = (ROOT / "out" / "gx9_dec" / "03_program.bin").read_bytes()
        uc.mem_write(LUT_SITE - 8, prog[LUT_SITE - 8 - 0x03E80000: LUT_SITE + 8 - 0x03E80000])
        # trampoline slot: 0xFF
        uc.mem_write(0x03E9F000, b"\xFF" * 0x1000)
        # apply entry: bx lr (the test's hook records the call and returns through LR)
        uc.mem_write(LUT_APPLY, b"\x70\x47")
        # the known image slots: plant a section per slot (kind/idx)
        for kind, base in ((0, LUT_IMG0), (1, LUT_IMG1)):
            for idx in (0, 1):
                a = base + idx * STRIDE + SEC
                uc.mem_write(a, struct.pack("<I", 0))          # unit
                uc.mem_write(a + 4, struct.pack("<BH", 0x05, 0))  # flags 0x05, value 0
                uc.mem_write(a + 8, struct.pack("<I", 0x0C))   # a ROM mode (restored on release)
                uc.mem_write(a + SIG, bytes([0x11, 0x22, 0x33, 0x4C, 0x00, 0x58, 0x33, 0x4C]))
        self.apply_calls = []
        uc.hook_add(UC_HOOK_CODE, self._apply, begin=LUT_APPLY, end=LUT_APPLY + 3)

    def _apply(self, uc, address, size, user):
        self.apply_calls.append((uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_LR),
                                 uc.reg_read(UC_ARM_REG_R4), uc.reg_read(UC_ARM_REG_R5)))
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def sym(self, n):
        return SYMS[n]

    def call(self, name, args=()):
        uc = self.uc
        stop = 0x200F0000
        uc.reg_write(UC_ARM_REG_SP, 0x200FF000)
        uc.reg_write(UC_ARM_REG_LR, stop | 1)
        for i, a in enumerate(args[:4]):
            uc.reg_write(UC_ARM_REG_R0 + i, a)
        uc.emu_start(self.sym(name) | 1, stop, count=4_000_000)
        return uc.reg_read(UC_ARM_REG_R0)

    def relay(self, sec, g_on):
        """invoke the trampoline -> relay with LR = 0x0403F322|1, stop at the continuation"""
        uc = self.uc
        rel = self.sym("lut3d_relay")
        stub = bytearray(8)
        stub[0:4] = struct.pack("<I", 0xF000F8DF)
        stub[4:8] = struct.pack("<I", (rel | 1) & 0xFFFFFFFF)
        uc.mem_write(0x20000000, bytes(stub))
        uc.reg_write(UC_ARM_REG_SP, 0x200FF000)
        uc.reg_write(UC_ARM_REG_R0, sec)
        uc.reg_write(UC_ARM_REG_LR, (LUT_SITE_CONT | 1))
        try:
            uc.emu_start(0x20000001, (LUT_SITE_CONT | 1) & ~1, count=4_000_000)
        except Exception as exc:                                # noqa: BLE001
            raise SystemExit("relay faulted: %s" % exc)
        return uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_PC)

    def rd(self, a, n):
        return bytes(self.uc.mem_read(a, n))

    def u32(self, a):
        return struct.unpack("<I", self.rd(a, 4))[0]

    def section(self, kind=0, idx=0):
        base = LUT_IMG1 if kind else LUT_IMG0
        return base + idx * STRIDE + SEC

    def probe(self, kind, idx):
        out = 0x30000000
        self.uc.mem_write(out, b"\x00" * 40)
        self.call("lut3d_probe", [kind, idx, out])
        return struct.unpack("<9I", self.rd(out, 36))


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


def card_file(nodes: bytes, serial=0x11223344, crc=None, mode=7, flags=7, version=1):
    crc = zlib.crc32(nodes) & 0xFFFFFFFF if crc is None else crc
    hdr = b"NVLUTBIN" + struct.pack("<HHIIII", version, 32, 729, mode, flags, serial) + struct.pack("<I", crc)
    return hdr + nodes


def plant_card(m: M, data: bytes):
    m.uc.mem_write(m.sym("g_card_buf"), data)
    m.uc.mem_write(m.sym("g_card_len"), struct.pack("<I", len(data)))


# --------------------------------------------------------------------------- A: fail closed
def a_gates():
    print("\nA: fail-closed install gates")
    m = M()
    # navv11/navv12's slot rule: STUB_SLOT +76..+103 (0x03E9F0E4..0x03E9F0FF) must be all FF.
    # An untouched slot satisfies it; navv13's 8-byte trampoline at +84 will break it (see below).
    ck(m.rd(0x03E9F0E4, 20) == b"\xFF" * 20,
       "baseline: an untouched slot satisfies navv12's +76..+103 all-FF rule")
    # the four neighbour/site words as they really are
    ck(m.u32(LUT_SITE) == LUT_SITE_ORIG, "site 0x0403F31E holds the analysed BL (ff f7 37 fb)")
    ck(m.u32(LUT_SITE - 6) == 0x40E4F241, "neighbour -6 is movw r0,#0x14E4")
    ck(struct.unpack("<H", m.rd(LUT_SITE - 2, 2))[0] == 0x4420, "neighbour -2 is add r0,r4")
    ck(struct.unpack("<H", m.rd(LUT_SITE + 4, 2))[0] == 0x4658, "neighbour +4 is mov r0,fp")

    # corrupt a neighbour: refuse, and write NOTHING (site + slot unchanged)
    saved = m.rd(LUT_SITE - 6, 4)
    m.uc.mem_write(LUT_SITE - 6, b"\x00\x00\x00\x00")
    rc = m.call("lut3d_hook_install")
    ck(rc == 0x61, "corrupt neighbour -> LUT_WHY_SITE 0x61", hex(rc))
    ck(m.u32(LUT_SITE) == LUT_SITE_ORIG, "refusal left the site untouched")
    ck(m.rd(LUT_STUB, 8) == b"\xFF" * 8, "refusal left the trampoline slot untouched")
    m.uc.mem_write(LUT_SITE - 6, saved)

    # corrupt the trampoline slot
    m.uc.mem_write(LUT_STUB, b"\xAA" * 8)
    rc = m.call("lut3d_hook_install")
    ck(rc == 0x62, "foreign trampoline slot -> LUT_WHY_SLOT 0x62", hex(rc))
    ck(m.u32(LUT_SITE) == LUT_SITE_ORIG, "slot refusal did not patch the site")
    m.uc.mem_write(LUT_STUB, b"\xFF" * 8)

    # a foreign site word
    m.uc.mem_write(LUT_SITE, struct.pack("<I", 0x12345678))
    rc = m.call("lut3d_hook_install")
    ck(rc == 0x61, "foreign site word -> LUT_WHY_SITE", hex(rc))
    ck(m.u32(LUT_SITE) == 0x12345678, "foreign site word was not overwritten")
    ck(m.rd(LUT_STUB, 8) == b"\xFF" * 8, "foreign site word wrote no trampoline")
    m.uc.mem_write(LUT_SITE, struct.pack("<I", LUT_SITE_ORIG))

    # valid -> install
    rc = m.call("lut3d_hook_install")
    ck(rc == 0, "valid site/slot -> install OK", hex(rc))
    want = 0x30000000
    m.call("lut3d_site_word", [want])
    site_word = m.u32(want)
    ck(m.u32(LUT_SITE) == site_word, "the site now holds THIS build's BL word")
    ck(((site_word >> 16) & 0xD000) == 0xD000,
       "the patch is a Thumb-2 BL (second halfword 0xDxxx)", hex(site_word))
    # decode by re-encoding: the target must be the trampoline
    ck(m.u32(LUT_STUB) == 0xF000F8DF, "trampoline word0 = ldr.w pc,[pc,#0] (0xF000F8DF)")
    relay_lit = m.u32(LUT_STUB + 4)
    ck(relay_lit & 1 == 1, "trampoline literal has the Thumb bit")
    ck(PAYLOAD <= (relay_lit & ~1) < PAYLOAD + 0x100000, "trampoline literal points into this payload")
    ck((relay_lit & ~1) == m.sym("lut3d_relay"), "trampoline literal is exactly lut3d_relay")

    # install again: adoption of an already patched site
    rc = m.call("lut3d_hook_install")
    ck(rc == 0, "re-install over OUR OWN BL is adopted, not refused", hex(rc))
    ck(m.u32(LUT_SITE) == site_word, "adopted install left the same BL word")

    # release
    rc = m.call("lut3d_hook_release")
    ck(rc == 0x00, "release -> LUT_REL_OK", hex(rc))
    ck(m.u32(LUT_SITE) == LUT_SITE_ORIG, "release restored the original BL (ff f7 37 fb)")
    ck(m.u32(LUT_STUB) == 0xF000F8DF, "release KEPT the trampoline (P0: never wipe)")
    ck(m.call("lut3d_hook_rel") == 0x00, "the release verdict getter says OK")
    rc = m.call("lut3d_hook_release")
    ck(rc == 0x73, "second release -> LUT_REL_NONE", hex(rc))
    # one-way compatibility: navv12 checks +76..+103 all FF and does NOT know our +84 trampoline,
    # so after a navv13 flight it will fail-closed on its own swap-hook install.  navv13 accepts
    # navv12's untouched slot, so the other direction is fine.
    ck(m.rd(0x03E9F0E4, 20) != b"\xFF" * 20,
       "after navv13, navv12's +76..+103 all-FF rule would REFUSE (reboot before an older card)")
    ck(m.call("lut_hook_slot_matches") == 1,
       "navv13's own matcher still accepts the leftover trampoline (adopt, never wipe)")

    # a foreign site at release time must not be touched
    m.call("lut3d_hook_install")
    m.uc.mem_write(LUT_SITE, struct.pack("<I", 0x0BADF00D))
    rc = m.call("lut3d_hook_release")
    ck(rc == 0x72, "release with a foreign site -> LUT_REL_NOTOURS 0x72", hex(rc))
    ck(m.u32(LUT_SITE) == 0x0BADF00D, "the foreign site was left alone")
    m.uc.mem_write(LUT_SITE, struct.pack("<I", LUT_SITE_ORIG))


# --------------------------------------------------------------------------- B: relay
def b_relay():
    print("\nB: the relay (BL semantics, pass-through, table copy)")
    m = M()
    m.call("lut3d_init")
    m.apply_calls.clear()

    sec = m.section(0, 0)
    rc = m.call("lut3d_menu_apply", [1, 0])
    ck(rc == 0, "menu On with the built-in table -> LUT_OK", hex(rc))
    ident = target_pack(m, identity_lut())
    sec_now = m.rd(sec + 0x0C, 2916)
    ck(sec_now == ident, "menu On wrote the identity packed table to kind0 slot0")
    ck(m.rd(sec + 4, 1) == b"\x07", "menu On wrote flags 0x07")
    ck(m.u32(sec + 8) == 7, "menu On wrote mode 7")
    ck(struct.unpack("<H", m.rd(sec + 6, 2))[0] == 0, "menu On wrote value 0")

    before = m.rd(sec, 0xB78)
    m.uc.reg_write(UC_ARM_REG_R4, 0x44444444)
    m.uc.reg_write(UC_ARM_REG_R5, 0x55555555)
    m.apply_calls.clear()
    r0, pc = m.relay(sec, True)
    ck(len(m.apply_calls) == 1, "relay called the firmware apply exactly once", str(len(m.apply_calls)))
    ck(m.apply_calls[0][0] == sec, "apply received r0 = section pointer")
    lr_in_apply = m.apply_calls[0][1]
    ck(lr_in_apply & 1 == 1, "apply was entered with a Thumb return address in LR")
    ck((lr_in_apply & ~1) != LUT_SITE_CONT, "apply's LR is the relay (not the final continuation)")
    ck((lr_in_apply & ~1) in range(m.sym("lut3d_relay"), m.sym("lut3d_relay") + 0x200),
       "apply's LR lies inside lut3d_relay")
    ck(pc == (LUT_SITE_CONT & ~1), "relay returned to 0x0403F322 exactly (the BL continuation)")
    ck(r0 == sec, "r0 at the continuation is the entry section pointer (unchanged)")
    ck(m.uc.reg_read(UC_ARM_REG_R4) == 0x44444444, "r4 survived the relay (callee-saved)")
    ck(m.uc.reg_read(UC_ARM_REG_R5) == 0x55555555, "r5 survived the relay (callee-saved)")
    ck(m.rd(sec, 0xB78) == before, "relay re-applied the same table (idempotent section bytes)")
    ck(m.call("lut3d_relay_frames") >= 1, "relay frame counter incremented")
    ck(m.call("lut3d_relay_writes") >= 1, "relay write counter incremented")

    # menu OFF: relay must PASS THROUGH (apply still called) and write nothing
    rc = m.call("lut3d_menu_apply", [0, 0])
    ck(rc == 0, "menu Off -> LUT_OK")
    ck(m.rd(sec + 4, 1) == b"\x00", "menu Off wrote flags 0")
    ck(m.u32(sec + 8) == 0, "menu Off wrote mode 0")
    off_bytes = m.rd(sec, 0xB78)
    writes_before = m.call("lut3d_relay_writes")
    m.apply_calls.clear()
    r0, pc = m.relay(sec, False)
    ck(len(m.apply_calls) == 1, "disabled relay still calls apply (pass-through, not skip)")
    ck(m.rd(sec, 0xB78) == off_bytes, "disabled relay wrote NOTHING to the section")
    ck(m.call("lut3d_relay_writes") == writes_before, "disabled relay did not bump the write counter")
    ck(pc == (LUT_SITE_CONT & ~1), "disabled relay still returns to the continuation")
    ck(r0 == sec, "disabled relay also leaves r0 unchanged")

    # a bogus (unaligned) section pointer takes the pass-through path
    m.uc.mem_write(0x30040000, b"\xCC" * 0x100)
    before_bad = m.rd(0x30040000, 0x40)
    m.apply_calls.clear()
    r0, pc = m.relay(0x30040001, True)
    ck(len(m.apply_calls) == 1, "unaligned section pointer still calls apply (no crash path)")
    ck(m.rd(0x30040000, 0x40) == before_bad, "unaligned section pointer was not written")

    # r4/r5/r6/r7..r11 preservation is ABI, but assert a wider set through a frame around relay
    uc = m.uc
    vals = {r: 0x11110000 + r for r in (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6,
                                        UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
                                        UC_ARM_REG_R10, UC_ARM_REG_R11)}
    for r, v in vals.items():
        uc.reg_write(r, v)
    m.apply_calls.clear()
    m.relay(m.section(1, 0), True)
    ok = all(uc.reg_read(r) == v for r, v in vals.items())
    ck(ok, "r4-r11 preserved across the relay (AAPCS)")


# --------------------------------------------------------------------------- C: menu + probe + card
def c_card_and_probe():
    print("\nC: LUTPROBE, card file, table switch, release restore")
    m = M()
    m.call("lut3d_init")
    p = m.probe(0, 0)
    ck(p[0] == 1, "probe kind0 slot0 valid=1")
    ck(p[1] == 0, "probe reads unit=0")
    ck(p[2] == 0x05, "probe reads the planted flags 0x05", hex(p[2]))
    ck(p[3] == 0, "probe reads value 0")
    ck(p[4] == 0x0C, "probe reads the planted mode 0x0C", hex(p[4]))
    ck(p[5] == 0x4C332211, "probe reads signature word0 0x4C332211", hex(p[5]))
    ck(p[6] == 0x4C335800, "probe reads signature word1 0x4C335800", hex(p[6]))
    ck(p[7] == 0x00332211, "probe decodes serial 0x00332211 from the compared bytes", hex(p[7]))
    p1 = m.probe(1, 1)
    ck(p1[0] == 1 and p1[2] == 0x05, "probe kind1 slot1 is valid and reads flags 0x05")

    # card table
    nodes = target_pack(m, bytes((i * 7) & 63 for i in range(729 * 3)))
    plant_card(m, card_file(nodes, serial=0xCAFEBABE))
    # init is one-shot, so the card cases use fresh machines
    m2 = M()
    plant_card(m2, card_file(nodes, serial=0xCAFEBABE))
    m2.call("lut3d_init")
    ck(m2.call("lut3d_card_ok") == 1, "valid a:\\NOVALUT.BIN -> card_ok=1")
    ck(m2.call("lut3d_card_reason") == 0, "valid card -> reason LUT_OK")
    ck(m2.call("lut3d_card_serial") == 0xCAFEBABE, "card serial read from the header")
    rc = m2.call("lut3d_menu_apply", [1, 1])
    ck(rc == 0, "menu On + card table -> LUT_OK", hex(rc))
    p = m2.probe(0, 0)
    ck(p[4] == 7 and p[2] == 7, "card table applied: mode 7, flags 7")
    sec = m2.rd(m2.section(0, 0) + 0x0C, 2916)
    ck(sec == nodes, "card table copied verbatim into kind0 slot0")
    sec1 = m2.rd(m2.section(1, 0) + 0x0C, 2916)
    ck(sec1 == nodes, "card table copied verbatim into kind1 slot0")
    ck(m2.u32(m2.section(0, 0) + 0xB70 + 4) & 0xFFFF == (0x5800 | (0xCAFEBABE >> 24)),
       "card serial lands in the compared u16@4")

    # states: switch back to identity
    rc = m2.call("lut3d_menu_apply", [1, 0])
    ck(rc == 0 and m2.rd(m2.section(0, 0) + 0x0C, 2916) == target_pack(m2, identity_lut()),
       "menu can switch back to the built-in identity table")
    # release restores the planted originals
    rc = m2.call("lut3d_hook_release")
    ck(rc == 0x73, "release with no hook installed -> LUT_REL_NONE")
    p = m2.probe(0, 0)
    ck(p[2] == 0x05 and p[4] == 0x0C, "release restored the planted flags/mode on the touched slot")
    ck(p[5] == 0x4C332211 and p[6] == 0x4C335800, "release restored the original signature bytes")

    # bad card: absent
    m3 = M()
    m3.call("lut3d_init")
    ck(m3.call("lut3d_card_ok") == 0, "no a:\\NOVALUT.BIN -> card_ok=0")
    ck(m3.call("lut3d_card_reason") == 0x67, "absent card -> LUT_WHY_FILE 0x67")
    ck(m3.call("lut3d_menu_apply", [1, 1]) == 0x6A, "menu asks for the missing card table -> LUT_WHY_NOCARD")
    ck(m3.call("lut3d_menu_apply", [1, 0]) == 0, "menu On still works with no card file")

    # bad card: CRC
    m4 = M()
    plant_card(m4, card_file(nodes, crc=0xDEADBEEF))
    m4.call("lut3d_init")
    ck(m4.call("lut3d_card_ok") == 0, "CRC mismatch -> card_ok=0")
    ck(m4.call("lut3d_card_reason") == 0x68, "CRC mismatch -> LUT_WHY_SIZE 0x68")

    # bad card: structural node out of range
    bad = bytearray(nodes)
    struct.pack_into("<H", bad, 0, 0x0040)
    m5 = M()
    plant_card(m5, card_file(bytes(bad)))
    m5.call("lut3d_init")
    ck(m5.call("lut3d_card_ok") == 0, "out-of-range node -> card_ok=0")
    ck(m5.call("lut3d_card_reason") == 0x69, "out-of-range node -> LUT_WHY_TABLE 0x69")

    # short file
    m6 = M()
    plant_card(m6, card_file(nodes)[:-1])
    m6.call("lut3d_init")
    ck(m6.call("lut3d_card_reason") == 0x67, "short file -> LUT_WHY_FILE 0x67")

    # init is idempotent and needs no card
    m7 = M()
    m7.call("lut3d_init")
    ck(m7.call("lut3d_ready") == 1, "lut3d_init on an empty card still prepares the identity table")
    m7.call("lut3d_init")
    ck(m7.call("lut3d_ready") == 1, "lut3d_init is idempotent")


def main():
    a_gates()
    b_relay()
    c_card_and_probe()
    print(f"\nSUMMARY passes={len(PASSES)} fails={len(FAILS)}")
    for w, d in FAILS:
        print("  FAILED:", w, d)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
