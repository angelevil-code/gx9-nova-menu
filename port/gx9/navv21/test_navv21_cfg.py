#!/usr/bin/env python3
"""test_navv21_cfg.py -- navv21: does the strength rung survive a power cycle, and does it leave the
rest of a:\\NOVAUI.CFG alone?

THE MACHINE
  The REAL port/gx9/navv21/lut_cfg.c and the REAL port/gx9/navlib/nav_store.c are compiled for
  armv7a-none-eabi and run in unicorn against test_navv21_stub.c, a four-word simulated card
  (length, fault injection, write counter, 4096 bytes).  No Python re-implementation of the file
  format is used for the pass/fail decision: the bytes in the card region are the verdict.

WHAT IS ASSERTED
  1  fresh card (no file)                    read -> -1 (default), write creates "LUTSTR=2\\n"
  2  restart                                 a NEW unicorn instance reads 2 from the same bytes
  3  a realistic NOVAUI.CFG                  only the LUTSTR line moves; every other byte survives
  4  the OTHER owner of the file             nav_store's four keys survive our save, and our key
                                             survives nav_store's save (both directions)
  5  case / spacing / CRLF                   "lutstr = 1", "LutStr=3\\r\\n" are understood
  6  fail-closed                             out-of-range, oversized, unreadable, short write and
                                             read-back mismatch all return -1 and change NOTHING
  7  counters                                lut_cfg_stats[0..3] count what happened

usage: python port/gx9/navv21/test_navv21_cfg.py
exit 0 = every assertion passed.
"""
from __future__ import annotations

import re
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_LR  # noqa: E402

LLVM = ROOT / "tools" / "llvm" / "bin"
CLANG = LLVM / "clang.exe"
LDLLD = LLVM / "ld.lld.exe"
NM = LLVM / "llvm-nm.exe"
OBJCOPY = LLVM / "llvm-objcopy.exe"

PASSES = []
FAILS = []

CARD_LEN = 0x30080000
CARD_FAULT = 0x30080004
CARD_WRITES = 0x30080008
CARD_DATA = 0x30080010
CARD_MAX = 4096
NOFILE = 0xFFFFFFFF

SCRIPT = """
SECTIONS {
  . = 0x00010000;
  .text : { *(.text*) }
  . = 0x00020000;
  .rodata : { *(.rodata*) }
  . = 0x00030000;
  .data : { *(.data*) }
  . = 0x00050000;
  .bss : { *(.bss*) *(COMMON) }
}
"""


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
        raise SystemExit("command failed: %s\n%s" % (" ".join(map(str, cmd)),
                                                     r.stdout.decode("utf-8", "replace")))
    return r.stdout.decode("utf-8", "replace")


def build(name, ldscript=SCRIPT):
    out = HERE / "out" / "host"
    out.mkdir(parents=True, exist_ok=True)
    objs = []
    for i, (src, extra) in enumerate([
            (HERE / "lut_cfg.c", ["-DLUT_CFG_HOST"]),
            (HERE.parent / "navlib" / "nav_store.c", ["-I", str(ROOT / "repo" / "developer" / "src")]),
            (HERE / "test_navv21_stub.c", [])]):
        o = out / f"{name}{i}.o"
        sh([CLANG, "--target=armv7a-none-eabi", "-march=armv7a", "-mthumb", "-O1",
            "-ffreestanding", "-nostdlib", "-fno-inline", "-fno-builtin", *extra,
            "-c", src, "-o", o])
        objs.append(o)
    script = out / f"{name}.ld"
    script.write_text(ldscript)
    elf = out / f"{name}.elf"
    sh([LDLLD, "-T", script, "--no-undefined", *objs, "-o", elf])
    raw = out / f"{name}.bin"
    sh([OBJCOPY, "-O", "binary", elf, raw])
    syms = {}
    for line in sh([NM, elf]).splitlines():
        m = re.match(r"^([0-9a-f]{8})\s+[TtRrDdBb]\s+(\S+)$", line.strip())
        if m:
            syms[m.group(2)] = int(m.group(1), 16)
    return raw.read_bytes(), syms


class Card:
    """a fresh unicorn instance = a fresh boot; the card bytes are the only thing carried over"""

    def __init__(self, raw, syms):
        self.syms = syms
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.uc.mem_map(0x00010000, 0x00060000)
        self.uc.mem_map(0x20000000, 0x00100000)
        self.uc.mem_map(0x30000000, 0x00100000)
        self.uc.mem_write(0x00010000, raw)
        self.stop = 0x00060000

    # ---- the card ----
    def set_file(self, data):
        if data is None:
            self.uc.mem_write(CARD_LEN, struct.pack("<I", NOFILE))
        else:
            assert len(data) <= CARD_MAX
            self.uc.mem_write(CARD_DATA, bytes(data))
            self.uc.mem_write(CARD_LEN, struct.pack("<I", len(data)))

    def file(self):
        n = struct.unpack("<I", bytes(self.uc.mem_read(CARD_LEN, 4)))[0]
        if n == NOFILE:
            return None
        return bytes(self.uc.mem_read(CARD_DATA, n))

    def set_fault(self, f):
        self.uc.mem_write(CARD_FAULT, struct.pack("<I", f))

    def writes(self):
        return struct.unpack("<I", bytes(self.uc.mem_read(CARD_WRITES, 4)))[0]

    # ---- calls ----
    def call(self, name, args=()):
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, 0x200F0000)
        uc.reg_write(UC_ARM_REG_LR, self.stop | 1)
        for i, a in enumerate(args[:4]):
            uc.reg_write(UC_ARM_REG_R0 + i, a)
        uc.emu_start(self.syms[name] | 1, self.stop, count=4_000_000)
        return uc.reg_read(UC_ARM_REG_R0)

    def read_rung(self):
        v = self.call("lut_cfg_read_rung")
        return v - (1 << 32) if v & 0x80000000 else v

    def write_rung(self, r):
        v = self.call("lut_cfg_write_rung", [r])
        return v - (1 << 32) if v & 0x80000000 else v

    def stat(self, i):
        return struct.unpack("<I", bytes(self.uc.mem_read(self.syms["lut_cfg_stats"] + 4 * i, 4)))[0]

    def store_stat(self, i):
        return struct.unpack("<I", bytes(self.uc.mem_read(self.syms["nav_store_stats"] + 4 * i, 4)))[0]


BOOT = build("navv21_cfg")


def _mk(data):
    c = Card(*BOOT)
    c.set_file(data)
    c.set_fault(0)
    return c


def main():
    ck("lut_cfg_read_rung" in BOOT[1] and "lut_cfg_write_rung" in BOOT[1],
       "the card test links the REAL lut_cfg.c entry points")
    ck("nav_store_load" in BOOT[1] and "nav_store_save" in BOOT[1],
       "the same image links the REAL navlib/nav_store.c (the file's other owner)")

    # ---------------------------------------------------------------- 1: fresh card
    c = _mk(None)
    ck(c.read_rung() == -1, "fresh card: read_rung() == -1 (caller keeps the 100% default)")
    ck(c.file() is None, "fresh card: reading did not create a file")
    ck(c.write_rung(2) == 0, "fresh card: write_rung(2) succeeds")
    ck(c.file() == b"LUTSTR=2\n", "fresh card: the created file is exactly 'LUTSTR=2\\n'")
    ck(c.read_rung() == 2, "fresh card: read_rung() reads back 2")
    ck(c.stat(2) == 1, "fresh card: lut_cfg_stats saves == 1")

    # ---------------------------------------------------------------- 2: restart
    c2 = _mk(c.file())
    ck(c2.read_rung() == 2, "RESTART: a new boot reads 2 from the bytes the previous boot wrote")
    ck(c2.write_rung(4) == 0 and c2.read_rung() == 4, "RESTART: the new boot can change it to 4")
    c3 = _mk(c2.file())
    ck(c3.read_rung() == 4, "RESTART: and 4 survives the next boot too")

    # ---------------------------------------------------------------- 3: a real-shaped file
    base = (b"# NOVA UI settings\r\n"
            b"LANG=zh\r\n"                 # another module's key (i18n_pack.c) -- must survive
            b"LANG_IDX=1\r\n"
            b"MENU_STYLE=0\r\n"
            b"S9_GUIDE=1\r\n"
            b"ACCENT=2\r\n"
            b"THEME=2\r\n"
            b"\r\n"
            b"# end\r\n")
    c = _mk(base)
    ck(c.read_rung() == -1, "a file without LUTSTR: read_rung() == -1")
    ck(c.write_rung(3) == 0, "a file without LUTSTR: write_rung(3) succeeds (appends the key)")
    got = c.file()
    ck(got is not None and b"LUTSTR=3\n" in got, "the key was appended")
    base_others = [ln for ln in base.split(b"\n") if ln]
    ck(all(ln in got for ln in base_others), "every original line is still in the file, byte for byte")
    ck(got.startswith(base[:base.rindex(b"# end")]),
       "the file's original prefix (comments, LANG=zh, the four nav_store keys) is untouched")
    ck(c.read_rung() == 3, "read back 3")

    # replacing an existing key must remove the old line, not duplicate it
    c = _mk(base + b"LUTSTR=1\r\n")
    ck(c.read_rung() == 1, "existing LUTSTR=1 is read")
    ck(c.write_rung(0) == 0, "write_rung(0) succeeds")
    got = c.file()
    ck(got.count(b"LUTSTR=") == 1, "the old LUTSTR line was replaced, not duplicated", f"{got!r}")
    ck(b"LUTSTR=0\n" in got, "the substituted line is LUTSTR=0")
    ck(c.read_rung() == 0, "read back 0")

    # ---------------------------------------------------------------- 4: nav_store shares the file
    c = _mk(base + b"LUTSTR=2\r\n")
    c.call("nav_store_load")                     # void; the stats are the evidence
    ck(c.store_stat(0) >= 1, "nav_store_load() read the shared file (nav_store_stats[0] >= 1)")
    c.call("nav_store_set", [0, 5])             # LANG_IDX = 5
    r = c.call("nav_store_save")
    r = r - (1 << 32) if r & 0x80000000 else r
    ck(r == 0, "nav_store_save() succeeds with our key in the same file")
    got = c.file()
    ck(b"LUTSTR=2" in got, "nav_store's save PRESERVED our LUTSTR key (it keeps unknown keys)")
    ck(b"LANG_IDX=5" in got, "nav_store wrote its own LANG_IDX=5")
    ck(b"LANG=zh" in got, "the i18n key LANG=zh survived as well")
    ck(c.read_rung() == 2, "and our reader still reads 2")
    # now the other direction: our save must not hurt nav_store
    ck(c.write_rung(4) == 0, "write_rung(4) on the nav_store-written file succeeds")
    got = c.file()
    for key in (b"LANG=zh", b"LANG_IDX=5", b"MENU_STYLE=0", b"S9_GUIDE=1", b"ACCENT=2", b"THEME=2"):
        ck(key in got, f"after our save the file still holds {key.decode()}")
    ck(got.count(b"LUTSTR=") == 1, "still exactly one LUTSTR line")

    # ---------------------------------------------------------------- 5: case / spacing / CRLF
    for src, want, label in [(b"lutstr=1\n", 1, "lower case key"),
                             (b"LutStr = 3\r\n", 3, "mixed case with spaces and CRLF"),
                             (b"  LUTSTR=0\r\n", 0, "leading blanks"),
                             (b"X=1\nLUTSTR=4\nY=2\n", 4, "key on the middle line"),
                             (b"# LUTSTR=2\nLUTSTR=1\n", 1, "a commented key is not the key")]:
        c = _mk(src)
        v = c.read_rung()
        ck(v == want, f"parser: {label} -> {want}", f"got {v}")

    # a commented-out key must be left alone and a real one appended
    c = _mk(b"# LUTSTR=2\nA=1\n")
    ck(c.write_rung(3) == 0, "a file with only a COMMENTED LUTSTR accepts a write")
    got = c.file()
    ck(b"# LUTSTR=2\n" in got, "the comment line stayed verbatim")
    ck(b"LUTSTR=3\n" in got, "the real key was appended")
    ck(c.read_rung() == 3, "read back 3 (the comment is not read)")

    # no trailing newline
    c = _mk(b"A=1")
    ck(c.write_rung(1) == 0, "a file without a trailing newline accepts a write")
    ck(c.file() == b"A=1\nLUTSTR=1\n", "the key is appended on its own line", repr(c.file()))

    # ---------------------------------------------------------------- 6: fail-closed
    c = _mk(b"LUTSTR=2\nLANG=zh\n")
    ck(c.write_rung(5) == -1, "write_rung(5) is refused (out of range, not clamped)")
    ck(c.file() == b"LUTSTR=2\nLANG=zh\n", "a refused write changed nothing")
    ck(c.read_rung() == 2, "and the rung is still 2")

    big = b"A=1\n" * 200                       # 800 B
    c = _mk(big)
    ck(len(big) < 1024, "the 800 B fixture is inside the 1 KiB budget")
    ck(c.write_rung(1) == 0, "an 800 B file still accepts the append")
    ck(len(c.file()) < 1024, "the result is still inside the 1 KiB budget")
    ck(c.read_rung() == 1, "read back 1")

    huge = b"A=1\n" * 300                      # 1200 B
    c = _mk(huge)
    ck(len(huge) > 1024, "the 1200 B fixture is over the budget")
    ck(c.read_rung() == -1, "an oversized file reads as -1 (never 'partially parsed')")
    ck(c.write_rung(1) == -1, "an oversized file is REFUSED, not truncated")
    ck(c.file() == huge, "the oversized file was not touched")
    ck(c.writes() == 0, "no p_file_write was even attempted on the oversized file")

    # a file that just fits
    fit = b"A=1\n" * 204                       # 816 B
    pad = b"#" * (1024 - len(fit) - len("\nLUTSTR=1\n")) + b"\n"
    c = _mk(fit + pad)
    ck(len(fit + pad) <= 1024, "the fitting fixture is <= 1 KiB")
    ck(c.write_rung(1) == -1 or len(c.file()) <= 1024,
       "a write that would overflow the buffer is refused or fits (never exceeds)")

    for fault, label in ((1, "short write"), (2, "write that stores nothing (read-back mismatch)"),
                         (3, "read error")):
        c = _mk(b"LUTSTR=2\nA=1\n")
        c.set_fault(fault)
        r = c.write_rung(3)
        ck(r == -1, f"fail-closed: {label} makes write_rung fail (-1)", f"got {r}")
        before = c.file()
        ck(before is None or b"LUTSTR=2" in before,
           f"fail-closed: {label} did not replace LUTSTR in the card")
        if fault == 3:
            ck(c.read_rung() == -1, "fail-closed: read error makes read_rung fail (-1)")

    c = _mk(b"LUTSTR=9\nA=1\n")
    ck(c.read_rung() == -1, "LUTSTR=9 is out of range and reads as -1")
    ck(c.write_rung(2) == 0, "and a later valid write repairs it")
    ck(c.read_rung() == 2, "read back 2 after the repair")
    c = _mk(b"LUTSTR=-1\n")
    ck(c.read_rung() == -1, "LUTSTR=-1 reads as -1 (not a wrapped value)")
    c = _mk(b"LUTSTR=abc\n")
    ck(c.read_rung() == -1, "LUTSTR=abc reads as -1")
    c = _mk(b"LUTSTR=\n")
    ck(c.read_rung() == -1, "an empty LUTSTR value reads as -1")

    # ---------------------------------------------------------------- 7: counters
    c = _mk(b"LUTSTR=1\n")
    before = c.stat(0)
    c.read_rung()
    ck(c.stat(0) == before + 1, "lut_cfg_stats[0] counts one load per read_rung()")
    c = _mk(None)
    before = c.stat(1)
    c.read_rung()
    ck(c.stat(1) == before + 1, "lut_cfg_stats[1] counts a failed load")
    c = _mk(None)
    c.write_rung(3)
    ck(c.stat(2) == 1 and c.stat(3) == 0, "lut_cfg_stats[2/3] count a good save and no failure")
    c = _mk(b"LUTSTR=1\n")
    c.set_fault(1)
    before = c.stat(3)
    c.write_rung(2)
    ck(c.stat(3) == before + 1, "lut_cfg_stats[3] counts a failed save")

    print(f"\nSUMMARY passes={len(PASSES)} fails={len(FAILS)}")
    if FAILS:
        for what, detail in FAILS[:20]:
            print("  FAILED:", what, detail)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
