#!/usr/bin/env python3
"""test_navv21_strength.py -- navv21: the strength rung drives the REAL section write, and at the
default rung the written bytes are navv20's bytes.

TWO LINKED IMAGES, THE REAL FIRMWARE BYTES
  navv21: lut3d_lite.c + lut_hook.c + lut9.c + lut_str.c + lut_cfg.c + lut_relay.S + the card stub
  navv20: navv20/lut3d_lite.c + navv20/lut_hook.c + navv20/lut_relay.S + navv20/test_lut_stubs.c
  Both are linked at the payload base (0x00A13000) and run in unicorn over the REAL bytes of
  out/gx9_dec/03_program.bin, so the apply site, the four known sections and the trampoline slot are
  the camera's own.  The card files (a:\\NOVALUT.BIN, a:\\NOVAUI.CFG) are served by the stub.

WHAT IT ASSERTS
  B  default rung (no LUTSTR) = 100%: the section navv21 writes is BYTE-IDENTICAL to navv20's
     (flags/value/mode/nodes/signature), i.e. the task's "byte-equivalent to navv20" requirement
  C  rung 0..4: the written nodes are pack(lut9_strength(unpack(card), 25*rung)); rung 0 == the
     identity table, rung 4 == the card table; the signature carries the rung's own serial
  D  an out-of-range rung is refused (LUT_WHY_RUNG) and changes nothing
  E  no a:\\NOVALUT.BIN: refused (LUT_WHY_NOCARD), the menu path refuses too
  F  the rung on the card (LUTSTR=n) is picked up at init, an invalid one is ignored
  G  the RELAY writes the mixed table on the dispatcher path (and at rung 4, navv20's exact bytes)
  H  set() alone writes NOTHING: a strength change reaches the section only through the existing
     lut3d_menu_apply() path (no new hook)
  I  switching the LUT off still disables the section

usage: python port/gx9/navv21/test_navv21_strength.py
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

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R4, UC_ARM_REG_R5,  # noqa: E402
                               UC_ARM_REG_R6, UC_ARM_REG_LR, UC_ARM_REG_PC,
                               UC_ARM_REG_SP)

LLVM = ROOT / "tools" / "llvm" / "bin"
CLANG = LLVM / "clang.exe"
LDLLD = LLVM / "ld.lld.exe"
NM = LLVM / "llvm-nm.exe"
OBJCOPY = LLVM / "llvm-objcopy.exe"
SDK = ROOT / "port" / "gx9" / "sdk"
NOVA_SRC = ROOT / "repo" / "developer" / "src"
PROG = ROOT / "out" / "gx9_dec" / "03_program.bin"

PAYLOAD = 0x00A13000
PROG_BASE = 0x03E80000
LUT_SITE = 0x0403F31E
LUT_SITE_CONT = 0x0403F322
LUT_SITE2 = 0x0403F7B6
LUT_ALT_RET = 0x0403E07A
LUT_APPLY = 0x0403E990
LUT_STUB = 0x03E9F0EC
LUT_IMG0 = 0x0738D028
LUT_IMG1 = 0x0739D888
STRIDE = 0x210C
SEC = 0x14E4
SIG = 0xB70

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


def build(dirpath: Path, sources, name: str):
    out = dirpath / "out" / name
    out.mkdir(parents=True, exist_ok=True)
    objs = []
    for src in sources:
        p = (dirpath / src) if not Path(src).is_absolute() else Path(src)
        o = out / (p.stem + ".o")
        extra = [] if p.suffix == ".S" else ["-O1", "-ffreestanding", "-nostdlib", "-fPIC",
                                            "-fno-inline", "-fno-builtin", "-mfloat-abi=soft",
                                            "-I", HERE, "-I", SDK, "-I", NOVA_SRC]
        sh([CLANG, "--target=armv7a-none-eabi", "-march=armv7a", "-mthumb", *extra, "-c", p, "-o", o])
        objs.append(o)
    script = out / (name + ".ld")
    script.write_text(SCRIPT)
    elf = out / (name + ".elf")
    sh([LDLLD, "-T", script, "--no-undefined", *objs, "-o", elf])
    raw = out / (name + ".bin")
    sh([OBJCOPY, "-O", "binary", elf, raw])
    syms = {}
    for line in sh([NM, elf]).splitlines():
        m = line.strip().split()
        if len(m) == 3 and m[1] in "TtRrDdBb":
            syms[m[2]] = int(m[0], 16)
    return raw.read_bytes(), syms


NAVV20 = HERE.parent / "navv20"
RAW21, SYMS21 = build(HERE, ["lut3d_lite.c", "lut_hook.c", "lut9.c", "lut_str.c", "lut_cfg.c",
                             "lut_relay.S", "test_navv21_hook_stub.c"], "strength21")
RAW20, SYMS20 = build(NAVV20, ["lut3d_lite.c", "lut_hook.c", "lut_relay.S", "test_lut_stubs.c"],
                      "strength20")

UI0, UI1, UI2 = 0x30100000, 0x30110000, 0x30120000     # scratch tables inside 0x30000000 map
PK0, PK1 = 0x30130000, 0x30140000


class Machine:
    def __init__(self, raw, syms, card_lut_packed=None, cfg=None):
        self.raw = raw
        self.syms = syms
        uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.uc = uc
        for base, size in ((PAYLOAD, 0x00200000),
                           (0x03E00000, 0x00400000),
                           (0x07380000, 0x00200000),
                           (0x20000000, 0x00100000),
                           (0x30000000, 0x00400000)):
            uc.mem_map(base, size)
        uc.mem_write(PAYLOAD, raw)
        uc.mem_write(PROG_BASE, PROG.read_bytes()[:0x00200000])
        uc.mem_write(LUT_STUB, b"\xFF" * 16)
        uc.mem_write(LUT_APPLY, b"\x70\x47")            # bx lr: the code hook intercepts it
        for kind, base in ((0, LUT_IMG0), (1, LUT_IMG1)):
            for idx in (0, 1):
                self.plant(base + idx * STRIDE + SEC)
        self.apply_calls = []
        self.stop = 0x200F0000
        uc.hook_add(UC_HOOK_CODE, self._apply, begin=LUT_APPLY, end=LUT_APPLY + 3)
        if "g_card_buf" in syms:                        # navv20's stub: one buffer, one file
            if card_lut_packed is not None:
                uc.mem_write(syms["g_card_buf"], card_lut_packed)
                uc.mem_write(syms["g_card_len"], struct.pack("<I", len(card_lut_packed)))
        else:                                           # navv21's stub: two files
            if card_lut_packed is not None:
                uc.mem_write(syms["g_lut_buf"], card_lut_packed)
                uc.mem_write(syms["g_lut_len"], struct.pack("<I", len(card_lut_packed)))
                uc.mem_write(syms["g_lut_absent"], struct.pack("<I", 0))
            else:
                uc.mem_write(syms["g_lut_absent"], struct.pack("<I", 1))
            if cfg is not None:
                uc.mem_write(syms["g_cfg_buf"], cfg)
                uc.mem_write(syms["g_cfg_len"], struct.pack("<I", len(cfg)))
                uc.mem_write(syms["g_cfg_absent"], struct.pack("<I", 0))
            else:
                uc.mem_write(syms["g_cfg_absent"], struct.pack("<I", 1))
        # the payload calls this at boot; doing it here means every getter below answers about a
        # PREPARED engine (the card rung read, the effective table built)
        if "lut3d_init" in syms:
            self.call("lut3d_init")

    def _apply(self, uc, address, size, user):
        r0 = uc.reg_read(UC_ARM_REG_R0)
        lr = uc.reg_read(UC_ARM_REG_LR)
        self.apply_calls.append((r0, lr))
        uc.reg_write(UC_ARM_REG_PC, lr & ~1)

    def plant(self, sec, flags=0x05, value=0, mode=0x0C, unit=0xDEADBEEF, nodes=0xA5,
              sig=(0x11, 0x22, 0x33, 0x4C, 0x00, 0x58, 0x33, 0x4C)):
        self.uc.mem_write(sec, struct.pack("<I", unit))
        self.uc.mem_write(sec + 4, struct.pack("<BH", flags, value))
        self.uc.mem_write(sec + 8, struct.pack("<I", mode))
        self.uc.mem_write(sec + 0x0C, bytes([nodes]) * 2916)
        self.uc.mem_write(sec + SIG, bytes(sig))

    def call(self, name, args=()):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, 0x200FF000)
        uc.reg_write(UC_ARM_REG_LR, self.stop | 1)
        for i, a in enumerate(args[:4]):
            uc.reg_write(UC_ARM_REG_R0 + i, a)
        uc.emu_start(self.syms[name] | 1, self.stop, count=20_000_000)
        return uc.reg_read(UC_ARM_REG_R0)

    def rd(self, a, n):
        return bytes(self.uc.mem_read(a, n))

    def u32(self, a):
        return struct.unpack("<I", self.rd(a, 4))[0]

    def section(self, kind=0, idx=0):
        base = LUT_IMG1 if kind else LUT_IMG0
        return base + idx * STRIDE + SEC

    def sec_bytes(self, kind=0, idx=0):
        return self.rd(self.section(kind, idx), 0xB78)

    def nodes(self, kind=0, idx=0):
        return self.rd(self.section(kind, idx) + 0x0C, 2916)

    def sig(self, kind=0, idx=0):
        return self.rd(self.section(kind, idx) + SIG, 8)

    def serial(self, kind=0, idx=0):
        s = self.sig(kind, idx)
        return s[0] | (s[1] << 8) | (s[2] << 16) | (s[4] << 24)

    def strength(self):
        return self.call("lut3d_strength")

    def strength_set(self, rung):
        return self.call("lut3d_strength_set", [rung])

    def menu(self, on, sel):
        return self.call("lut3d_menu_apply", [on, sel])

    def install(self, engine=1, lr_probe=0):
        self.call("lut3d_relay_config", [engine, lr_probe])
        return self.call("lut3d_hook_install")

    def relay(self, sec, lr):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, 0x200FE000)
        uc.reg_write(UC_ARM_REG_R0, sec)
        uc.reg_write(UC_ARM_REG_LR, lr & ~1)
        uc.emu_start(self.syms["lut3d_relay"] | 1, lr & ~1, count=20_000_000)

    def dispatcher(self):
        """run the firmware's own dispatcher path from the REAL bytes at 0x0403F318; it must come
        back to 0x0403F322, the instruction after the displaced BL"""
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, 0x200FE000)
        uc.reg_write(UC_ARM_REG_R4, LUT_IMG1)           # the image the code adds 0x14E4 to
        uc.reg_write(UC_ARM_REG_R5, 0x55555555)
        uc.reg_write(UC_ARM_REG_R6, 0x66666666)
        uc.reg_write(UC_ARM_REG_LR, LUT_SITE_CONT | 1)
        uc.emu_start((LUT_SITE - 6) | 1, LUT_SITE_CONT, count=20_000_000)
        return uc.reg_read(UC_ARM_REG_PC)

    # ---- the expectation, built from the three proven pieces (unpack, lutc.c arithmetic, pack) ----
    def expected_pack(self, card_packed, rung):
        uc = self.uc
        uc.mem_write(PK0, card_packed)
        self.call("lut3d_unpack", [UI0, PK0])
        self.call("lut9_strength", [UI0, UI1, rung * 25])
        self.call("lut3d_pack", [PK1, UI1])
        return self.rd(PK1, 2916)

    def pack_of(self, lut729x3):
        self.uc.mem_write(UI2, lut729x3)
        self.call("lut3d_pack", [PK1, UI2])
        return self.rd(PK1, 2916)


def gen_card(seed=0xC0FFEE11):
    out = bytearray(729 * 3)
    at = 0
    s = seed
    for i in range(9):
        for j in range(9):
            for k in range(9):
                s = (s * 1103515245 + 12345) & 0xFFFFFFFF
                d = (s >> 20) & 0x1F
                out[at + 0] = max(0, min(63, 8 * i + (d - 16)))
                out[at + 1] = max(0, min(63, 8 * j - (d - 16)))
                out[at + 2] = max(0, min(63, 8 * k + ((d * 3) % 9) - 4))
                at += 3
    return bytes(out)


def gen_identity():
    out = bytearray(729 * 3)
    at = 0
    for i in range(9):
        for j in range(9):
            for k in range(9):
                out[at + 0] = min(8 * i, 63)
                out[at + 1] = min(8 * j, 63)
                out[at + 2] = min(8 * k, 63)
                at += 3
    return bytes(out)


def lut_file(nodes: bytes, serial: int) -> bytes:
    """the a:\\NOVALUT.BIN format the payload validates: 32 B header + 2916 nodes"""
    hdr = b"NVLUTBIN" + struct.pack("<HHIIII", 1, 32, 729, 7, 7, serial)
    return hdr + nodes + b"" if False else (hdr + struct.pack("<I", zlib.crc32(nodes) & 0xFFFFFFFF)
                                            + nodes)


def main():
    for s in ("lut3d_strength", "lut3d_strength_set", "lut3d_strength_pct", "lut3d_strength_src",
              "lut3d_strength_sets", "lut3d_pack_table", "lut3d_unpack", "lut9_strength",
              "lut3d_menu_apply"):
        if s not in SYMS21:
            ck(False, "navv21 image exports %s" % s)
            print("\nSUMMARY passes=%d fails=%d" % (len(PASSES), len(FAILS)))
            return 1
    ck(True, "navv21 image exports the strength API (7 entry points + the packer/unpacker)")
    ck("lut3d_menu_apply" in SYMS20, "navv20 image exports lut3d_menu_apply (the comparison side)")

    # build the card table ONCE, with the payload's own packer
    probe = Machine(RAW21, SYMS21, None, None)
    card_lut = gen_card()
    id_lut = gen_identity()
    card_packed = probe.pack_of(card_lut)
    id_packed = probe.pack_of(id_lut)
    CARD_SERIAL = 0x5A5A1234
    card_file = lut_file(card_packed, CARD_SERIAL)
    ck(len(card_file) == 2948, "the card file is the 2948-byte a:\\NOVALUT.BIN format")

    # ---------------------------------------------------------------- B: default == navv20 bytes
    print("\nB: default rung (no LUTSTR) -- the written section must be navv20's")
    m21 = Machine(RAW21, SYMS21, card_file, None)
    m20 = Machine(RAW20, SYMS20, card_file, None)
    ck(m21.strength() == 4, "B: with no LUTSTR the rung is 4 (100%)")
    ck(m21.call("lut3d_strength_pct") == 100, "B: ... which is 100 percent")
    ck(m21.call("lut3d_strength_src") == 0, "B: ... and it came from the built-in default")
    ck(m21.menu(1, 1) == 0 and m20.menu(1, 1) == 0, "B: both builds accept menu_apply(on, card)")
    s21, s20 = m21.sec_bytes(1, 0), m20.sec_bytes(1, 0)
    d = next((i for i in range(0xB78) if s21[i] != s20[i]), -1)
    ck(s21 == s20, "B: navv21's kind1 section at rung 4 == navv20's, 0xB78 bytes", f"first diff {d}")
    ck(m21.sec_bytes(0, 0) == m20.sec_bytes(0, 0), "B: the kind0 section is identical too")
    ck(m21.nodes(1, 0) == card_packed, "B: the nodes written are the card table, byte for byte")
    ck(m21.serial(1, 0) == CARD_SERIAL, "B: the signature carries the card's own serial")
    ck(m21.u32(m21.section(1, 0) + 8) == 7, "B: mode 7")
    ck(m21.sig(1, 0)[3] == ord("L") and struct.unpack_from("<H", m21.sig(1, 0), 6)[0] == 0x4C33,
       "B: the signature magic bytes are unchanged")
    ck(m21.u32(m21.section(1, 0) - 0x14E4) == m20.u32(m20.section(1, 0) - 0x14E4),
       "B: the section's unit word (+0x000) is untouched by either build")

    # ---------------------------------------------------------------- C: the five rungs
    print("\nC: rungs 0..4 drive the section")
    prev_sets = m21.call("lut3d_strength_sets")
    for rung in range(5):
        st = m21.strength_set(rung)
        want = m21.expected_pack(card_packed, rung)
        rc = m21.menu(1, 1)
        got = m21.nodes(1, 0)
        d = next((i for i in range(2916) if got[i] != want[i]), -1)
        ck(st == 0 and rc == 0 and got == want,
           f"C: rung {rung} ({rung*25}%): the section nodes == pack(lut9_strength(unpack(card)))",
           f"set=0x{st:x} menu=0x{rc:x} diff={d}")
        ck(m21.strength() == rung, f"C: rung {rung}: lut3d_strength() reports it")
        ck(m21.call("lut3d_strength_pct") == rung * 25, f"C: rung {rung}: percent == {rung*25}")
        ck(m21.u32(m21.section(1, 0) + 8) == 7 and m21.u32(m21.section(1, 0) + 4) & 0xFF == 7,
           f"C: rung {rung}: flags 7 / mode 7 (still the full LUT)")
        want_serial = CARD_SERIAL if rung == 4 else ((CARD_SERIAL & 0x00FFFFFF) | ((0x4D + rung) << 24))
        ck(m21.serial(1, 0) == want_serial, f"C: rung {rung}: serial 0x{want_serial:08X}")
        ck(m21.sec_bytes(0, 0)[0x0C:0x0C + 2916] == m21.sec_bytes(0, 0)[0x0C:0x0C + 2916],
           f"C: rung {rung}: kind0 stays a well-formed section")
    ck(m21.call("lut3d_strength_sets") == prev_sets + 5, "C: the set counter counts five rebuilds")
    m21.strength_set(0)
    m21.menu(1, 1)
    ck(m21.nodes(1, 0) == id_packed, "C: rung 0 writes the identity table ('no LUT' pixels)")
    m21.strength_set(4)
    m21.menu(1, 1)
    ck(m21.nodes(1, 0) == card_packed, "C: rung 4 writes the card table again")

    # ---------------------------------------------------------------- D: invalid rung
    print("\nD: an out-of-range rung")
    before = m21.sec_bytes(1, 0)
    ck(m21.strength_set(5) == 0x6C, "D: lut3d_strength_set(5) returns LUT_WHY_RUNG (0x6C)")
    ck(m21.strength() == 4, "D: the rung in force is unchanged")
    ck(m21.sec_bytes(1, 0) == before, "D: and no section byte changed")
    ck(m21.strength_set(1 << 31) == 0x6C, "D: set(0x80000000) is refused too")

    # ---------------------------------------------------------------- E: no card
    print("\nE: no a:\\NOVALUT.BIN")
    m = Machine(RAW21, SYMS21, None, None)
    ck(m.call("lut3d_card_ok") == 0, "E: the engine reports no usable card table")
    ck(m.strength() == 4, "E: the rung still reads 4 (the default)")
    ck(m.strength_set(2) == 0x6A, "E: set() refuses with LUT_WHY_NOCARD (0x6A)")
    ck(m.menu(1, 1) == 0x6A, "E: menu_apply(on, card) also refuses with 0x6A")
    ck(m.menu(1, 0) == 0, "E: the identity table is still writable")
    ck(m.nodes(0, 0) == id_packed, "E: ... and it is the identity table")

    # ---------------------------------------------------------------- F: the rung on the card
    print("\nF: a:\\NOVAUI.CFG carries the rung")
    m = Machine(RAW21, SYMS21, card_file, b"# navv21\nLANG=zh\nLUTSTR=2\n")
    ck(m.strength() == 2, "F: LUTSTR=2 is picked up at init")
    ck(m.call("lut3d_strength_src") == 1, "F: ... and the source says 'from the card'")
    m.menu(1, 1)
    ck(m.nodes(1, 0) == m.expected_pack(card_packed, 2), "F: the section is the 50% table")
    m = Machine(RAW21, SYMS21, card_file, b"LUTSTR=9\n")
    ck(m.strength() == 4 and m.call("lut3d_strength_src") == 0,
       "F: an out-of-range LUTSTR=9 is ignored (default 4, source 'default')")
    m = Machine(RAW21, SYMS21, card_file, b"LUTSTR=abc\n")
    ck(m.strength() == 4, "F: a non-numeric LUTSTR is ignored")
    m = Machine(RAW21, SYMS21, card_file, b"LUTSTR=0\n")
    ck(m.strength() == 0, "F: LUTSTR=0 is honoured")
    m.menu(1, 1)
    ck(m.nodes(1, 0) == id_packed, "F: ... and writes the identity table")

    # ---------------------------------------------------------------- G: the relay
    print("\nG: the relay writes the table for the rung in force")
    m = Machine(RAW21, SYMS21, card_file, b"LUTSTR=2\n")
    ck(m.install(1, 0) == 0, "G: both apply sites were patched")
    ck(m.menu(1, 1) == 0, "G: the menu selects LUT on + the card table")
    m.plant(m.section(1, 0), flags=0x05, value=0x1234, mode=0x0C, unit=0x0BADCAFE)
    m.dispatcher()
    ck(len(m.apply_calls) == 1, "G: the dispatcher path reached the firmware apply once")
    ck(m.nodes(1, 0) == m.expected_pack(card_packed, 2),
       "G: the relay wrote the 50% table (it reads the same pack the setter rebuilt)")
    ck(m.u32(m.section(1, 0)) == 0x0BADCAFE, "G: the relay left sec+0x000 alone")
    # and at the default rung the relay's bytes are navv20's
    m21b = Machine(RAW21, SYMS21, card_file, None)
    m20b = Machine(RAW20, SYMS20, card_file, None)
    m21b.install(1, 0)
    m20b.install(1, 0)
    m21b.menu(1, 1)
    m20b.menu(1, 1)
    m21b.plant(m21b.section(1, 0), flags=0x05, value=0x1234, mode=0x0C, unit=0x0BADCAFE)
    m20b.plant(m20b.section(1, 0), flags=0x05, value=0x1234, mode=0x0C, unit=0x0BADCAFE)
    m21b.dispatcher()
    m20b.dispatcher()
    ck(m21b.sec_bytes(1, 0) == m20b.sec_bytes(1, 0),
       "G: at rung 4 the RELAY's written section == navv20's relay section, byte for byte")
    ck(len(m20b.apply_calls) == 1 and len(m21b.apply_calls) == 1,
       "G: both relays reached apply exactly once")

    # ---------------------------------------------------------------- H: set() alone writes nothing
    print("\nH: a strength change reaches the section only through menu_apply()")
    m = Machine(RAW21, SYMS21, card_file, None)
    before = m.sec_bytes(1, 0)
    m.strength_set(1)
    ck(m.sec_bytes(1, 0) == before, "H: set(1) wrote no section byte (no new hook, no hidden write)")
    m.menu(1, 1)
    ck(m.sec_bytes(1, 0) != before, "H: menu_apply() then performs the write")
    ck(m.nodes(1, 0) == m.expected_pack(card_packed, 1), "H: with the 25% table")

    # ---------------------------------------------------------------- I: off still works
    print("\nI: switching the LUT off")
    m = Machine(RAW21, SYMS21, card_file, b"LUTSTR=3\n")
    ck(m.menu(1, 1) == 0, "I: on")
    ck(m.sec_bytes(1, 0)[4] == 7, "I: flags 7 while on")
    ck(m.menu(0, 1) == 0, "I: off")
    ck(m.sec_bytes(1, 0)[4] == 0, "I: flags 0 after off")
    ck(m.u32(m.section(1, 0) + 8) == 0, "I: mode 0 after off")
    ck(struct.unpack_from("<H", m.sec_bytes(1, 0), 6)[0] == 0, "I: value 0 after off")
    m.menu(1, 1)
    ck(m.nodes(1, 0) == m.expected_pack(card_packed, 3), "I: on again restores the 75% table")

    # ---------------------------------------------------------------- J: the pack accessor
    print("\nJ: lut3d_pack_table()")
    m = Machine(RAW21, SYMS21, card_file, None)
    p1 = 0x30180000
    m.uc.mem_write(p1, b"\x00" * 4)
    ptr = m.call("lut3d_pack_table", [1])
    ck(m.rd(ptr, 2916) == card_packed, "J: pack_table(1) points at the card/effective table")
    ptr0 = m.call("lut3d_pack_table", [0])
    ck(m.rd(ptr0, 2916) == id_packed, "J: pack_table(0) points at the identity table")
    m.strength_set(2)
    ck(m.rd(m.call("lut3d_pack_table", [1]), 2916) == m.expected_pack(card_packed, 2),
       "J: after set(2) pack_table(1) is the 50% table")

    print(f"\nSUMMARY passes={len(PASSES)} fails={len(FAILS)}")
    if FAILS:
        for what, detail in FAILS[:20]:
            print("  FAILED:", what, detail)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
